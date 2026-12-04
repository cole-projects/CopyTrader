"""Research paper book: $3 paper copies with live's rules, kept apart from live and with no order path."""

import ast
import calendar
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.audit import ResearchPosition, ResearchSignal, ResearchTrader
from app.models.order import Position
from app.models.settings import StrategySettings
from app.services import research_book
from app.services.research_book import ResearchBook, us_fee

W = "0xresearch"
LIMITS = {"stake": 3.0, "cap": 70.0, "tolerance": 2.0, "max_age": 120, "floor": 0.30}


class Matcher:
    def __init__(self, bid=0.49, ask=0.51):
        self.bid, self.ask = bid, ask

    def verify_and_map(self, cid, intl_title, intl_outcome, intl_slug=None):
        return SimpleNamespace(us_market_id="aec-nba-a-b-2026-11-30", outcome="Yes",
                               best_bid=self.bid, best_ask=self.ask)


class Http:
    def __init__(self, market):
        self.market = market

    def get(self, url, params=None):
        return SimpleNamespace(json=lambda: self.market)


def row(side="BUY", price=0.50, tx="0x1", ago=5, slug="nba-a-b-2026-11-30"):
    ts = calendar.timegm((datetime.utcnow() - timedelta(seconds=ago)).timetuple())
    return {"type": "TRADE", "side": side, "price": price, "size": 100, "outcome": "Lakers",
            "condition_id": "0xc", "slug": slug, "transaction_hash": tx, "timestamp": ts}


class ResearchBookTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[ResearchTrader.__table__, ResearchSignal.__table__,
                                                 ResearchPosition.__table__, Position.__table__])
        self.db = sessionmaker(bind=engine)()
        self.trader = ResearchTrader(wallet=W, nickname="t", active=True, watermark=1)
        self.db.add(self.trader)
        self.db.commit()
        self.book = object.__new__(ResearchBook)
        self.book.matcher = Matcher()
        self.book.http = Http({"game_start_time": "2026-11-30T00:00:00Z"})
        self.stats = {"signals": 0, "filled": 0, "closed": 0}

    def handle(self, r, limits=LIMITS):
        sid = research_book._signal_id(W, r)
        self.book._handle(self.db, self.trader, r, sid, limits, self.stats)
        self.db.commit()
        return self.db.get(ResearchSignal, sid)

    def test_buy_fills_at_the_us_ask_with_fee(self):
        signal = self.handle(row())
        self.assertEqual(signal.decision, "PAPER_FILLED")
        lot = self.db.query(ResearchPosition).one()
        self.assertAlmostEqual(lot.entry_price, 0.51)
        self.assertAlmostEqual(lot.shares, 5.88)
        self.assertAlmostEqual(lot.entry_fee, us_fee(0.51, 5.88))
        self.assertAlmostEqual(lot.stake_usd, 5.88 * 0.51 + lot.entry_fee, places=4)
        # Like live: $3 buys the shares and Polymarket's fee comes on top.
        self.assertLessEqual(lot.shares * lot.entry_price, 3.0)

    def test_repeat_buy_while_open_is_ignored(self):
        self.handle(row(tx="0x1"))
        again = self.handle(row(tx="0x2"))
        self.assertEqual((again.decision, again.reason_code), ("IGNORED_REPEAT", "POSITION_ALREADY_OPEN"))
        self.assertEqual(self.db.query(ResearchPosition).count(), 1)

    def test_live_rules_apply(self):
        self.assertEqual(self.handle(row(price=0.20, tx="0xa")).reason_code, "BELOW_MIN_PRICE")
        self.assertEqual(self.handle(row(ago=500, tx="0xb")).reason_code, "SIGNAL_EXPIRED")
        self.book.matcher = Matcher(ask=0.55)
        waiting = self.handle(row(price=0.50, tx="0xc"))
        self.assertEqual((waiting.decision, waiting.reason_code), ("WAITING", "PRICE_TOLERANCE"))
        self.assertEqual(self.handle(row(slug="nba-a-b-2026-11-30-total-220pt5", tx="0xd")).reason_code,
                         "UNSUPPORTED_MARKET_TYPE")

    def test_exposure_cap_per_trader(self):
        for i in range(30):
            self.db.add(ResearchPosition(id=f"x{i}", wallet=W, condition_id=f"0x{i}", outcome="o",
                                         stake_usd=3.0, status="OPEN"))
        self.db.commit()
        self.assertEqual(self.handle(row()).reason_code, "EXPOSURE_LIMIT")

    def test_source_sell_is_recorded_and_the_lot_is_held(self):
        self.handle(row())
        sell = self.handle(row(side="SELL", price=0.60, tx="0x9"))
        lot = self.db.query(ResearchPosition).one()
        self.assertEqual((sell.decision, sell.reason_code), ("EXIT_RECORDED", "HOLD_TO_SETTLEMENT"))
        self.assertEqual(lot.status, "OPEN")
        self.assertAlmostEqual(lot.source_sell_price, 0.60)
        self.assertAlmostEqual(lot.follow_exit_price, 0.49)
        self.assertAlmostEqual(lot.pnl_follow_sells_usd, round(5.88 * 0.49 - us_fee(0.49, 5.88) - lot.stake_usd, 4))
        again = self.handle(row(side="SELL", price=0.62, tx="0x10"))
        self.assertEqual(again.reason_code, "SOURCE_EXIT_ALREADY_RECORDED")
        self.assertAlmostEqual(lot.source_sell_price, 0.60)
        # Still held, so a rebuy is a repeat, not a second lot.
        self.assertEqual(self.handle(row(tx="0x11")).reason_code, "POSITION_ALREADY_OPEN")
        self.assertEqual(self.db.query(ResearchPosition).count(), 1)

    def test_settlement_keeps_follow_result_and_fills_it_when_he_held(self):
        self.handle(row(tx="0x1"))
        self.handle(row(side="SELL", price=0.60, tx="0x2"))
        lot = self.db.query(ResearchPosition).one()
        follow = lot.pnl_follow_sells_usd
        lot.game_start = datetime.utcnow() - timedelta(hours=5)
        self.db.commit()
        self.book.http = Http({"closed": True, "tokens": [{"outcome": "Lakers", "winner": False},
                                                          {"outcome": "Suns", "winner": True}]})
        self.book._settle(self.db, self.stats)
        self.assertEqual((lot.status, lot.exit_kind), ("CLOSED", "SETTLED"))
        self.assertAlmostEqual(lot.pnl_usd, round(-lot.stake_usd, 4))
        self.assertEqual(lot.pnl_follow_sells_usd, follow)

    def test_settlement_pays_one_or_zero(self):
        self.handle(row())
        lot = self.db.query(ResearchPosition).one()
        lot.game_start = datetime.utcnow() - timedelta(hours=5)
        self.db.commit()
        self.book.http = Http({"closed": True, "tokens": [{"outcome": "Lakers", "winner": True},
                                                          {"outcome": "Suns", "winner": False}]})
        self.book._settle(self.db, self.stats)
        self.assertEqual(lot.exit_kind, "SETTLED")
        self.assertAlmostEqual(lot.pnl_usd, round(5.88 - lot.stake_usd, 4))
        self.assertEqual(lot.pnl_follow_sells_usd, lot.pnl_usd)  # he never sold: same result

    def test_fee_is_the_published_api_rate(self):
        self.assertEqual(research_book.US_FEE_COEF, 0.0695)
        self.assertAlmostEqual(us_fee(0.4375, 6.52), 0.11, places=2)  # our real fill on 2026-11-26

    def test_burst_of_fills_opens_one_lot_without_autoflush(self):
        """Production sessions do not autoflush; a 50-fill burst used to open 50 lots."""
        db = sessionmaker(bind=self.db.get_bind(), autoflush=False)()
        trader = db.get(ResearchTrader, W)
        for i in range(50):
            r = row(tx=f"0xb{i}")
            sid = research_book._signal_id(W, r)
            if db.get(ResearchSignal, sid) is None:
                self.book._handle(db, trader, r, sid, LIMITS, self.stats)
        db.commit()
        self.assertEqual(db.query(ResearchPosition).count(), 1)
        self.assertEqual(db.query(ResearchSignal).filter_by(reason_code="POSITION_ALREADY_OPEN").count(), 49)

    def test_identical_fills_in_one_batch_do_not_break_the_poll(self):
        """Seen live on 2026-12-04: one transaction held several identical fills, the batch hit a
        duplicate key and the poll failed on every tick."""
        db = sessionmaker(bind=self.db.get_bind(), autoflush=False)()
        trader = db.get(ResearchTrader, W)
        same = row(tx="0xdup")
        for _ in range(3):
            sid = research_book._signal_id(W, same)
            if db.get(ResearchSignal, sid) is None:
                self.book._handle(db, trader, dict(same), sid, LIMITS, self.stats)
        db.commit()
        self.assertEqual(db.query(ResearchSignal).count(), 1)

    def test_fills_at_different_prices_in_one_transaction_are_separate_signals(self):
        a, b = row(tx="0xsplit", price=0.50), row(tx="0xsplit", price=0.51)
        self.assertNotEqual(research_book._signal_id(W, a), research_book._signal_id(W, b))

    def test_cap_sees_lots_added_in_the_same_batch(self):
        db = sessionmaker(bind=self.db.get_bind(), autoflush=False)()
        trader = db.get(ResearchTrader, W)
        limits = {**LIMITS, "cap": 7.0}
        for i in range(5):
            r = {**row(tx=f"0xc{i}"), "condition_id": f"0xm{i}"}
            self.book._handle(db, trader, r, research_book._signal_id(W, r), limits, self.stats)
        db.commit()
        self.assertEqual(db.query(ResearchPosition).count(), 2)
        self.assertEqual(db.query(ResearchSignal).filter_by(reason_code="EXPOSURE_LIMIT").count(), 3)

    def test_stream_and_poll_rows_share_one_signal_id(self):
        from app.services.trade_stream import to_row

        poll = {"type": "TRADE", "transaction_hash": "0xt", "condition_id": "0xc", "outcome": "Lakers",
                "side": "BUY", "price": 0.5, "size": 40.0, "timestamp": 1796376523, "slug": "nba-a-b-2026-11-30"}
        stream = to_row({"proxyWallet": "0xABC", "transactionHash": "0xt", "conditionId": "0xc",
                         "outcome": "Lakers", "side": "BUY", "price": 0.5000000001, "size": 40,
                         "timestamp": 1796376524, "slug": "nba-a-b-2026-11-30"})
        self.assertEqual(research_book._signal_id(W, poll), research_book._signal_id(W, stream))

    def test_stream_rows_are_handled_once_then_the_poll_copy_is_skipped(self):
        from app.services.trade_stream import to_row

        r = row(tx="0xs")
        payload = {"proxyWallet": W, "transactionHash": r["transaction_hash"], "conditionId": r["condition_id"],
                   "outcome": r["outcome"], "side": "BUY", "price": r["price"], "size": r["size"],
                   "timestamp": r["timestamp"] + 1, "slug": r["slug"]}
        stream_row = to_row(payload)
        with unittest.mock.patch.object(research_book, "_limits", return_value=LIMITS):
            stats = self.book.handle_rows([stream_row], db=self.db)
            self.book.handle_rows([stream_row], db=self.db)
        self.assertEqual((stats["signals"], stats["filled"]), (1, 1))
        self.assertEqual(self.db.query(ResearchSignal).count(), 1)
        signal = self.db.query(ResearchSignal).one()
        self.assertEqual(signal.detected_at, stream_row["detected_at"])
        # The poller's copy of the same trade maps to the same id, so _poll would skip it.
        self.assertIsNotNone(self.db.get(ResearchSignal, research_book._signal_id(W, r)))

    def test_stream_rows_for_other_wallets_or_sports_are_ignored(self):
        from app.services.trade_stream import to_row

        base = {"transactionHash": "0xq", "conditionId": "0xc", "outcome": "Lakers", "side": "BUY",
                "price": 0.5, "size": 10, "timestamp": int(datetime.utcnow().timestamp())}
        rows = [to_row({**base, "proxyWallet": "0xsomeoneelse", "slug": "nba-a-b-2026-11-30"}),
                to_row({**base, "proxyWallet": W, "slug": "epl-a-b-2026-11-30"})]
        with unittest.mock.patch.object(research_book, "_limits", return_value=LIMITS):
            stats = self.book.handle_rows(rows, db=self.db)
        self.assertEqual(stats["signals"], 0)

    def test_close_price_is_filled_once_the_game_starts(self):
        self.handle(row())
        lot = self.db.query(ResearchPosition).one()
        lot.game_start = datetime.utcnow() - timedelta(minutes=30)
        self.db.commit()
        with unittest.mock.patch("app.services.trader_report.fetch_close", return_value=("tok", lot.game_start, 0.56)):
            self.book._fill_closes(self.db)
        self.assertAlmostEqual(lot.close_price, 0.56)

    def test_seed_adds_listed_traders_and_switches_off_the_rest(self):
        self.db.add(ResearchTrader(wallet="0xf0318c32136c2db7fec88b84869aee6a1106c80c", nickname="BreakTheBank",
                                   active=True, is_benchmark=True))
        self.db.commit()
        research_book.seed_traders(self.db)
        active = {t.nickname for t in self.db.query(ResearchTrader).filter_by(active=True)}
        self.assertEqual(active, {"Siddhartha1", "ropetard", "NBAEZWIN", "betabot"})
        btb = self.db.get(ResearchTrader, "0xf0318c32136c2db7fec88b84869aee6a1106c80c")
        self.assertFalse(btb.active)
        self.assertFalse(self.db.get(ResearchTrader, W).active)  # unlisted: off, not deleted
        self.assertEqual(self.db.query(ResearchTrader).count(), 6)

    def test_never_touches_live_positions_or_order_code(self):
        self.handle(row())
        self.assertEqual(self.db.query(Position).count(), 0)
        source = (ROOT / "backend/app/services/research_book.py").read_text()
        imported = {
            (node.module or "") for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)
        } | {
            alias.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Import) for alias in node.names
        }
        for forbidden in ("executor", "app.adapters.polymarket_us", "app.services.position_closer"):
            self.assertNotIn(forbidden, imported)


if __name__ == "__main__":
    unittest.main()
