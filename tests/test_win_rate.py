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
from app.models.order import Position
from app.models.paper_trading import PaperAccount, PaperPosition
from app.models.settings import StrategySettings
from app.routers.paper_trading import get_paper_portfolio_summary
from app.routers.positions import portfolio_summary
from app.services.win_rate import closed_win_stats


# These tests use November 2026 dates; pin the scoreboard to the BreakTheBank-era start they were
# written for. The window itself is tested in test_clear_history.py.
from unittest import mock as _mock  # noqa: E402
from zoneinfo import ZoneInfo as _ZoneInfo  # noqa: E402

_pin = _mock.patch("app.services.clear_history.SCOREBOARD_START",
                   datetime(2026, 11, 8, 16, 10, tzinfo=_ZoneInfo("America/New_York")))


def setUpModule():
    _pin.start()


def tearDownModule():
    _pin.stop()


class ClosedWinStatsTests(unittest.TestCase):
    def test_empty_is_none(self):
        stats = closed_win_stats([])
        self.assertEqual(stats["winning_trades"], 0)
        self.assertIsNone(stats["win_rate_pct"])

    def test_counts_strict_wins(self):
        stats = closed_win_stats([1.0, -0.5, 0.0, 2.0])
        self.assertEqual(stats["winning_trades"], 2)
        self.assertAlmostEqual(stats["win_rate_pct"], 50.0)


class LiveWinRateTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()

    def tearDown(self):
        self.db.close()

    def add(self, pid, status="CLOSED", pnl=1.0):
        now = datetime(2026, 11, 9, 18, 0, 0)
        p = Position(
            id=pid,
            source_trader_wallet="0xabc",
            us_market_id=f"aec-{pid}",
            outcome="Yes",
            side="BUY",
            quantity_held=10,
            entry_price=0.4,
            current_price=0.5,
            entry_cost_usd=4.0,
            current_value_usd=5.0,
            pnl_usd=pnl,
            status=status,
            is_live=True,
            opened_at=now,
            closed_at=now if status == "CLOSED" else None,
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_summary_win_rate_uses_closed_lots(self):
        self.add("win-a", pnl=2.0)
        self.add("win-b", pnl=0.4)
        self.add("loss", pnl=-1.0)
        self.add("open", status="OPEN", pnl=None)
        with patch("app.routers.positions.refresh_open_marks", return_value={}):
            summary = asyncio.run(portfolio_summary(self.db))["summary"]
        self.assertEqual(summary["closed_positions"], 3)
        self.assertEqual(summary["winning_trades"], 2)
        self.assertAlmostEqual(summary["win_rate_pct"], 66.7)


class PaperWinRateTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.db.add(PaperAccount(id="singleton", current_balance=10000, initial_balance=10000))
        self.db.add(StrategySettings(id="singleton", paper_automation_paused=True))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def add(self, pid, status="CLOSED", pnl=1.0):
        now = datetime(2026, 11, 9, 18, 0, 0)
        p = PaperPosition(
            id=pid,
            test_wallet="0xabc",
            market="Hawks vs. Wizards",
            outcome="Hawks",
            side="BUY",
            quantity=10,
            entry_price=0.4,
            current_price=0.5,
            entry_cost=4.0,
            current_value=5.0,
            unrealized_pnl=pnl,
            status=status,
            opened_at=now,
            closed_at=now if status == "CLOSED" else None,
        )
        self.db.add(p)
        self.db.commit()

    def test_paper_summary_win_rate_uses_closed_lots(self):
        self.add("win", pnl=1.0)
        self.add("loss", pnl=-0.2)
        self.add("open", status="OPEN", pnl=0.5)
        with patch("app.routers.paper_trading.copy_new_paper_trades"), patch(
            "app.routers.paper_trading.mark_paper_positions"
        ):
            summary = asyncio.run(get_paper_portfolio_summary(self.db))
        self.assertEqual(summary["closed_positions"], 2)
        self.assertEqual(summary["winning_trades"], 1)
        self.assertAlmostEqual(summary["win_rate_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()
