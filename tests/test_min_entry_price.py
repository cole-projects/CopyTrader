"""Skip-bets-under-X¢ floor: separate per book, 0 = off, applies to buys only."""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.adaptive import AdaptiveSportModel  # noqa: F401
from app.models.paper_trading import PaperAccount, PaperPosition
from app.models.settings import StrategySettings
from app.services.paper_backtest import run_paper_backtest
from app.services.paper_copy import copy_new_paper_trades
from risk import RiskEngine

WALLET = "0x1234567890abcdef1234567890abcdef12345678"


def _db(**settings):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    base = dict(
        id="singleton",
        sizing_mode="fixed", fixed_stake_usd=3.0, max_open_exposure_usd=70.0,
        max_price_difference_cents=2.0, max_signal_age_seconds=120,
        paper_sizing_mode="fixed", paper_fixed_stake_usd=3.0, paper_max_open_exposure_usd=200.0,
        paper_max_price_difference_cents=2.0, paper_max_signal_age_seconds=180,
        paper_automation_paused=False,
        backtest_sizing_mode="fixed", backtest_fixed_stake_usd=5.0, backtest_max_open_exposure_usd=50.0,
        backtest_max_price_difference_cents=5.0, backtest_max_signal_age_seconds=120,
    )
    base.update(settings)
    db.add(StrategySettings(**base))
    db.add(PaperAccount(id="singleton", test_wallet=WALLET, initial_balance=1000, current_balance=1000))
    db.commit()
    return db


class FloorHelperTests(unittest.TestCase):
    def test_off_by_default(self):
        s = StrategySettings(id="x")
        self.assertEqual(s.min_entry_price(live=True), 0.0)
        self.assertFalse(s.below_min_entry_price(0.05, live=True))

    def test_each_book_has_its_own_floor(self):
        s = StrategySettings(id="x", min_entry_price_cents=30, paper_min_entry_price_cents=0,
                             backtest_min_entry_price_cents=20)
        self.assertTrue(s.below_min_entry_price(0.29, live=True))
        self.assertFalse(s.below_min_entry_price(0.30, live=True))
        self.assertFalse(s.below_min_entry_price(0.10, live=False))
        self.assertTrue(s.below_min_entry_price(0.19, book="backtest"))
        self.assertFalse(s.below_min_entry_price(0.25, book="backtest"))


class LiveRiskFloorTests(unittest.TestCase):
    def _eval(self, db, price, side="BUY"):
        return RiskEngine(db).evaluate(
            source_trader_wallet=WALLET, international_market_id="0xgame", outcome="Hawks",
            source_price=price, source_timestamp=datetime.utcnow(), us_market_id="us-hawks",
            current_us_price=price, side=side, for_live=True,
        )

    def test_live_skips_buy_under_floor(self):
        db = _db(min_entry_price_cents=30)
        result = self._eval(db, 0.22)
        self.assertFalse(result.eligible)
        self.assertEqual(result.reason_code, "BELOW_MIN_PRICE")

    def test_live_allows_buy_at_or_above_floor(self):
        db = _db(min_entry_price_cents=30)
        self.assertTrue(self._eval(db, 0.30).eligible)
        self.assertTrue(self._eval(db, 0.55).eligible)

    def test_live_floor_off_copies_longshots(self):
        db = _db(min_entry_price_cents=0)
        self.assertTrue(self._eval(db, 0.12).eligible)

    def test_live_floor_never_blocks_sells(self):
        db = _db(min_entry_price_cents=30)
        self.assertNotEqual(self._eval(db, 0.05, side="SELL").reason_code, "BELOW_MIN_PRICE")

    def test_paper_floor_does_not_leak_into_live(self):
        db = _db(min_entry_price_cents=0, paper_min_entry_price_cents=30)
        self.assertTrue(self._eval(db, 0.20).eligible)


class PaperCopyFloorTests(unittest.TestCase):
    def _event(self, price, cid="0xgame"):
        return {
            "source_trader_wallet": WALLET, "international_market_id": cid, "outcome": "Hawks",
            "side": "BUY", "quantity": 10, "price": price, "source_timestamp": datetime.utcnow(),
            "transaction_hash": f"{cid}-buy", "slug": "nba-atl-was-2026-11-04", "title": "Hawks vs. Wizards",
        }

    def _run(self, db, events):
        return copy_new_paper_trades(
            db, events=events, match=lambda e: ({"slug": "us", "us_price": e["price"]}, "Yes"), force=True
        )

    def test_paper_skips_under_its_floor(self):
        db = _db(paper_min_entry_price_cents=30)
        result = self._run(db, [self._event(0.18)])
        self.assertEqual(result["copied"], 0)
        self.assertEqual(db.query(PaperPosition).count(), 0)

    def test_paper_copies_above_its_floor(self):
        db = _db(paper_min_entry_price_cents=30)
        self.assertEqual(self._run(db, [self._event(0.45)])["copied"], 1)

    def test_live_floor_does_not_leak_into_paper(self):
        db = _db(min_entry_price_cents=30, paper_min_entry_price_cents=0)
        self.assertEqual(self._run(db, [self._event(0.18)])["copied"], 1)


class BacktestFloorTests(unittest.TestCase):
    def setUp(self):
        self.patches = [
            patch("app.services.paper_backtest.match_us_market",
                  return_value=({"slug": "us", "bestAskQuote": {"price": 0.5}}, "Yes")),
            patch("app.services.paper_backtest.fill_price_in_window",
                  side_effect=lambda event, *a, **k: event["price"]),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _trades(self, prices):
        out = []
        for i, price in enumerate(prices):
            buy = {
                "source_trader_wallet": WALLET, "international_market_id": f"0x{i:040x}", "outcome": "Yes",
                "side": "BUY", "quantity": 10, "price": price,
                "source_timestamp": datetime(2026, 10, 1, i, 0, 0), "transaction_hash": f"b{i}",
                "slug": f"nba-game-{i}", "title": f"Game {i}",
            }
            out += [buy, {**buy, "side": "SELL", "price": 1.0,
                          "source_timestamp": datetime(2026, 10, 1, i, 30, 0), "transaction_hash": f"s{i}"}]
        return out

    def test_backtest_skips_under_backtest_floor(self):
        db = _db(backtest_min_entry_price_cents=30, min_entry_price_cents=0)
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=self._trades([0.15, 0.25, 0.45])):
            result = run_paper_backtest(db, WALLET)
        self.assertEqual(result["copied"], 1)
        self.assertEqual(result["skip_reasons"].get("below_min_price"), 2)
        self.assertNotIn("no_open_position", result["skip_reasons"])
        self.assertEqual(result["min_entry_price_cents"], 30)


if __name__ == "__main__":
    unittest.main()
