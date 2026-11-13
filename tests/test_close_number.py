import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.order import Fill, Position
from app.models.paper_trading import PaperAccount, PaperPosition
from app.services.close_number import assign_close_number
from app.services.position_closer import _mark_closed, reconcile_settled_live_positions


class FakeClient:
    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        return {"activities": [], "eof": True}


class CloseNumberTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()

    def tearDown(self):
        self.db.close()

    def _live(self, pid, qty=10.0):
        p = Position(
            id=pid,
            source_trader_wallet="0xabc",
            us_market_id=f"m-{pid}",
            outcome="Yes",
            side="BUY",
            quantity_held=qty,
            entry_price=0.4,
            current_price=0.4,
            entry_cost_usd=qty * 0.4,
            current_value_usd=qty * 0.4,
            status="OPEN",
            is_live=True,
            opened_at=datetime(2026, 11, 12, 20, 0, 0),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def _paper(self, pid):
        p = PaperPosition(
            id=pid,
            test_wallet="0xabc",
            market="Hawks vs. Wizards",
            outcome="Hawks",
            side="BUY",
            quantity=10,
            entry_price=0.4,
            current_price=0.4,
            entry_cost=4.0,
            current_value=4.0,
            unrealized_pnl=0.0,
            status="OPEN",
            opened_at=datetime(2026, 11, 12, 20, 0, 0),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_mark_closed_assigns_incrementing_numbers(self):
        a = self._live("a")
        b = self._live("b")
        now = datetime(2026, 11, 13, 1, 0, 0)
        _mark_closed(self.db, a, 0.5, "ref-a", now)
        _mark_closed(self.db, b, 0.6, "ref-b", now)
        self.db.commit()
        self.assertEqual(a.close_number, 1)
        self.assertEqual(b.close_number, 2)

    def test_live_and_paper_sequences_are_independent(self):
        live = self._live("live")
        paper = self._paper("paper")
        now = datetime(2026, 11, 13, 1, 0, 0)
        _mark_closed(self.db, live, 0.5, "ref", now)
        assign_close_number(self.db, paper)
        paper.status = "CLOSED"
        paper.closed_at = now
        self.db.commit()
        self.assertEqual(live.close_number, 1)
        self.assertEqual(paper.close_number, 1)

    def test_reconcile_dust_gets_close_number(self):
        zero = self._live("zero", qty=0.0)
        zero.entry_cost_usd = 0.0
        dust = self._live("dust", qty=1e-15)
        dust.entry_cost_usd = 0.0
        self.db.commit()
        reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(zero.status, "CLOSED")
        self.assertEqual(dust.status, "CLOSED")
        self.assertEqual(zero.close_number, 1)
        self.assertEqual(dust.close_number, 2)


if __name__ == "__main__":
    unittest.main()
