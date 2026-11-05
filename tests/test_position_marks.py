import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.order import Position
from app.services.position_marks import (
    display_title,
    mark_from_portfolio,
    outcome_mark,
    portfolio_value,
    refresh_open_marks,
)


def money(value):
    return {"value": str(value), "currency": "USD"}


class PositionMarkTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__])
        self.db = sessionmaker(bind=engine)()

    def add(self, pid, slug, outcome="Yes", qty=10.0, entry=0.40):
        p = Position(
            id=pid,
            source_trader_wallet="0xabc",
            us_market_id=slug,
            outcome=outcome,
            side="BUY",
            quantity_held=qty,
            entry_price=entry,
            current_price=entry,
            entry_cost_usd=qty * entry,
            current_value_usd=qty * entry,
            status="OPEN",
            is_live=True,
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_yes_mark_uses_mid(self):
        self.assertAlmostEqual(outcome_mark("Yes", 0.68, 0.72), 0.70)

    def test_no_mark_uses_complement_of_yes_mid(self):
        self.assertAlmostEqual(outcome_mark("No", 0.20, 0.28), 0.76)

    def test_portfolio_cash_value_is_current_value(self):
        price, value, pnl = mark_from_portfolio(
            {
                "cashValue": money(8.5338),
                "cost": money(4.977),
                "netPositionDecimal": "8.6200",
            },
            8.62,
            entry_cost=4.8272,
        )
        self.assertAlmostEqual(price, 0.99)
        self.assertAlmostEqual(value, 8.5338)
        self.assertAlmostEqual(pnl, 8.5338 - 4.977)

    def test_negative_net_still_uses_cash_value(self):
        price, value, pnl = mark_from_portfolio(
            {
                "cashValue": money(5.18),
                "cost": money(4.785),
                "netPositionDecimal": "-9.2500",
            },
            9.25,
        )
        self.assertAlmostEqual(price, 0.56)
        self.assertAlmostEqual(value, 5.18)
        self.assertAlmostEqual(pnl, 5.18 - 4.785)

    def test_portfolio_value_is_cash_plus_marks(self):
        self.assertAlmostEqual(
            portfolio_value(
                50.53,
                {
                    "a": {"cashValue": money(8.44)},
                    "b": {"cashValue": money(9.69)},
                },
            ),
            68.66,
        )

    def test_title_uses_event_and_outcome(self):
        self.assertEqual(
            display_title(
                {"title": "ATL Hawks vs. WAS Wizards", "outcome": "Hawks"}
            ),
            "ATL Hawks vs. WAS Wizards · Hawks",
        )

    def test_refresh_writes_portfolio_mark(self):
        p = self.add(
            "hawks",
            "aec-nba-atl-was-2026-11-04",
            qty=8.62,
            entry=0.56,
        )
        marks = refresh_open_marks(
            self.db,
            us_positions={
                "aec-nba-atl-was-2026-11-04": {
                    "cashValue": money(8.5338),
                    "cost": money(4.977),
                    "netPositionDecimal": "8.6200",
                    "marketMetadata": {
                        "title": "ATL Hawks vs. WAS Wizards",
                        "outcome": "Hawks",
                    },
                }
            },
            markets={},
        )
        self.db.refresh(p)
        self.assertEqual(
            marks[p.id]["title"],
            "ATL Hawks vs. WAS Wizards · Hawks",
        )
        self.assertAlmostEqual(p.current_price, 0.99)
        self.assertAlmostEqual(p.current_value_usd, 8.5338)
        self.assertAlmostEqual(marks[p.id]["pnl"], 8.5338 - 4.977)

    def test_book_used_when_portfolio_has_no_row(self):
        p = self.add("still", "unknown-market", qty=10, entry=0.40)
        refresh_open_marks(
            self.db,
            us_positions={},
            markets={
                "unknown-market": {
                    "question": "Fallback market",
                    "bestBidQuote": money(0.69),
                    "bestAskQuote": money(0.71),
                }
            },
        )
        self.db.refresh(p)
        self.assertAlmostEqual(p.current_price, 0.70)
        self.assertAlmostEqual(p.current_value_usd, 7.0)

    def test_missing_book_leaves_entry_price(self):
        p = self.add("still", "unknown-market")
        refresh_open_marks(self.db, us_positions={}, markets={})
        self.db.refresh(p)
        self.assertAlmostEqual(p.current_price, 0.40)
        self.assertAlmostEqual(p.current_value_usd, 4.0)


if __name__ == "__main__":
    unittest.main()
