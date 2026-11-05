import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.paper_trading import PaperAccount, PaperPosition
from app.services.paper_marks import mark_paper_positions, quotes_from_market


class PaperMarkTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.db.add(PaperAccount(id="singleton", initial_balance=10000, current_balance=9800))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def add(self, pid, title, outcome="Yes", qty=71.43, entry=0.14, cid="0xabc"):
        p = PaperPosition(
            id=pid,
            test_wallet="0x1234567890abcdef1234567890abcdef12345678",
            market=title,
            condition_id=cid,
            outcome=outcome,
            side="BUY",
            quantity=qty,
            entry_price=entry,
            current_price=entry,
            entry_cost=qty * entry,
            current_value=qty * entry,
            unrealized_pnl=0.0,
            status="OPEN",
            opened_at=datetime(2026, 11, 4, 20, 0, 0),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_quotes_from_resolved_clob_market(self):
        quotes = quotes_from_market(
            {
                "closed": True,
                "question": "2026 Balance of Power: R Senate, D House",
                "tokens": [
                    {"token_id": "1", "outcome": "Yes", "price": 0, "winner": False},
                    {"token_id": "2", "outcome": "No", "price": 1, "winner": True},
                ],
            }
        )
        self.assertEqual(quotes["yes"]["price"], 0)
        self.assertTrue(quotes["yes"]["closed"])
        self.assertEqual(quotes["no"]["price"], 1)

    def test_resolved_yes_settles_at_zero(self):
        p = self.add("senate", "2026 Balance of Power: R Senate, D House")
        quotes = {
            "0xabc": {"yes": {"price": 0.0, "closed": True, "outcome": "Yes"}},
        }
        result = mark_paper_positions(self.db, quotes=quotes)
        self.db.refresh(p)
        self.assertEqual(result["settled"], 1)
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.0)
        self.assertAlmostEqual(p.unrealized_pnl, -(71.43 * 0.14))

    def test_live_quote_marks_unrealized(self):
        p = self.add("fed", "Will the Fed increase interest rates by 25 bps after the December 2026 meeting?", qty=12.82, entry=0.78, cid="0xfed")
        quotes = {
            "0xfed": {"yes": {"price": 0.775, "closed": False, "outcome": "Yes"}},
        }
        result = mark_paper_positions(self.db, quotes=quotes)
        self.db.refresh(p)
        self.assertEqual(result["settled"], 0)
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.current_price, 0.775)
        self.assertAlmostEqual(p.unrealized_pnl, 12.82 * 0.775 - 12.82 * 0.78)

    def test_missing_quote_falls_back(self):
        p = self.add("senate", "2026 Balance of Power: R Senate, D House")
        mark_paper_positions(
            self.db,
            quotes={},
            fallback={("0xabc", "Yes"): 0.40},
        )
        self.db.refresh(p)
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.current_price, 0.40)
