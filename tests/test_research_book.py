"""Research paper book: $3 paper copies with live's rules, kept apart from live and with no order path."""

import ast
import calendar
import sys
import unittest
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

    def test_source_sell_exits_at_the_us_bid(self):
        self.handle(row())
        self.handle(row(side="SELL", price=0.60, tx="0x9"))
        lot = self.db.query(ResearchPosition).one()
        self.assertEqual((lot.status, lot.exit_kind), ("CLOSED", "SOURCE_SELL"))
        self.assertAlmostEqual(lot.exit_price, 0.49)
        self.assertAlmostEqual(lot.pnl_usd, round(5.88 * 0.49 - us_fee(0.49, 5.88) - lot.stake_usd, 4))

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
