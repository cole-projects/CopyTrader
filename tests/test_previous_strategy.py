"""The scoreboard reset at ropetard's go-live: new figures start at zero, BreakTheBank's are kept."""
import asyncio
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
import app.models  # noqa: F401  (registers every table)
from app.models.order import Position
from app.models.paper_trading import PaperAccount, PaperPosition
from app.models.settings import StrategySettings
from app.routers.paper_trading import get_paper_portfolio_summary, get_paper_previous
from app.routers.positions import portfolio_summary, previous_strategies_summary


class PreviousStrategyTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.marks = patch("app.routers.positions.refresh_open_marks", lambda db: None)
        self.marks.start()

    def tearDown(self):
        self.marks.stop()
        self.db.close()

    def add(self, pid, opened, pnl, status="CLOSED"):
        self.db.add(Position(
            id=pid, source_trader_wallet="0xabc", us_market_id=f"aec-{pid}", outcome="Yes", side="BUY",
            quantity_held=10, entry_price=0.4, current_price=0.5, entry_cost_usd=4.0, current_value_usd=5.0,
            pnl_usd=pnl, status=status, is_live=True, opened_at=opened,
            closed_at=opened if status == "CLOSED" else None,
        ))
        self.db.commit()

    def test_reset_splits_breakthebank_from_the_new_trader(self):
        self.add("before-start", datetime(2026, 11, 1), -9.0)  # before Nov 8: in neither window
        self.add("btb-win", datetime(2026, 11, 20), 2.0)
        self.add("btb-loss", datetime(2026, 11, 21), -4.0)
        self.add("new", datetime(2026, 12, 5, 1, 0), 1.5)

        now = asyncio.run(portfolio_summary(db=self.db))["summary"]
        self.assertEqual(now["closed_positions"], 1)
        self.assertEqual(now["total_trades_executed"], 1)
        self.assertAlmostEqual(now["realized_pnl"], 1.5)
        self.assertEqual(now["win_rate_pct"], 100.0)

        (btb,) = asyncio.run(previous_strategies_summary(db=self.db))["strategies"]
        self.assertEqual(btb["name"], "BreakTheBank")
        self.assertEqual(btb["trades"], 2)
        self.assertEqual(btb["winning_trades"], 1)
        self.assertAlmostEqual(btb["realized_pnl"], -2.0)
        self.assertEqual(btb["win_rate_pct"], 50.0)

    def test_paper_reset_keeps_breakthebank_paper_results(self):
        self.db.add(StrategySettings(id="singleton", paper_automation_paused=True))
        self.db.add(PaperAccount(id="singleton", test_wallet="0x2c866881290c2197960f06448d3a236d9f20d939",
                                 initial_balance=10000, current_balance=9990))
        for pid, when, pnl in [("p-btb-win", datetime(2026, 11, 20), 3.0), ("p-btb-loss", datetime(2026, 11, 22), -5.0),
                               ("p-new", datetime(2026, 12, 5, 2, 0), 1.0)]:
            self.db.add(PaperPosition(id=pid, test_wallet="0xabc", market=f"aec-{pid}", outcome="Yes", quantity=10,
                                      entry_price=0.4, entry_cost=4.0, unrealized_pnl=pnl, status="CLOSED",
                                      opened_at=when, closed_at=when))
        self.db.commit()
        with patch("app.routers.paper_trading.copy_new_paper_trades", lambda db: {}), \
                patch("app.routers.paper_trading.mark_paper_positions", lambda db: None):
            now = asyncio.run(get_paper_portfolio_summary(db=self.db))
        self.assertEqual(now["closed_positions"], 1)
        self.assertAlmostEqual(now["realized_pnl"], 1.0)
        (btb,) = asyncio.run(get_paper_previous(db=self.db))["strategies"]
        self.assertEqual((btb["name"], btb["trades"], btb["winning_trades"]), ("BreakTheBank", 2, 1))
        self.assertAlmostEqual(btb["realized_pnl"], -2.0)


if __name__ == "__main__":
    unittest.main()
