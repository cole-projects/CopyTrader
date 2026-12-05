"""Dashboard numbers come from the backend: sizing label, exposure, latency stages, corrected P&L."""

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
import app.models  # noqa: F401  (registers every table)
from app.models.audit import PnlReconciliation, ResearchPosition, ResearchTrader, SignalDecision
from app.models.latency import LatencyRecord
from app.models.order import Position
from app.models.settings import StrategySettings
from app.models.trader import TrackedTrader
from app.services import live_dashboard as ld

T = datetime(2026, 11, 20, 1, 0, 0)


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


class DashboardTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.db.add(StrategySettings(id="singleton", sizing_mode="fixed", fixed_stake_usd=3.0,
                                     max_open_exposure_usd=70, max_price_difference_cents=2.0,
                                     max_signal_age_seconds=120, min_entry_price_cents=30))
        self.db.add(TrackedTrader(wallet_address="0xf0318c32136c2db7fec88b84869aee6a1106c80c",
                                  nickname="BreakTheBank", is_active=True))
        self.db.commit()

    def lot(self, pid, slug, status, cost, pnl, value=None):
        self.db.add(Position(id=pid, source_trader_wallet="0xf0318c32136c2db7fec88b84869aee6a1106c80c",
                             us_market_id=slug, outcome="Yes", side="BUY", quantity_held=6, entry_price=0.5,
                             entry_cost_usd=cost, current_value_usd=value, pnl_usd=pnl, status=status,
                             is_live=True, opened_at=T, closed_at=None if status == "OPEN" else T + timedelta(hours=3)))
        self.db.commit()

    def test_sizing_label_follows_settings(self):
        strategy = self.db.query(StrategySettings).one()
        self.assertEqual(ld.sizing_label(strategy), "Fixed Stake — $3.00")
        strategy.sizing_mode, strategy.kelly_fraction = "kelly", 0.25
        self.assertEqual(ld.sizing_label(strategy), "Quarter-Kelly")

    def test_overview_exposure_counts_open_live_lots(self):
        self.lot("a", "aec-nba-a-b-2026-11-20", "OPEN", 3.1, 0, value=3.5)
        self.lot("b", "aec-nba-c-d-2026-11-20", "CLOSED", 3.1, -3.1)
        data = ld.live_overview(self.db)
        self.assertEqual(data["sizing_label"], "Fixed Stake — $3.00")
        self.assertAlmostEqual(data["exposure_usd"], 3.1)
        self.assertEqual(data["max_exposure_usd"], 70)
        self.assertEqual(data["trader"][0]["name"], "BreakTheBank")
        self.assertEqual(len(data["recent_executions"]), 2)

    def test_latency_stages(self):
        for i in range(20):
            src = datetime.utcnow() - timedelta(hours=1, seconds=i)
            self.db.add(LatencyRecord(id=f"l{i}", source_trade_timestamp=src,
                                      first_detected_at=src + timedelta(seconds=13),
                                      submitted_at=src + timedelta(seconds=13.3),
                                      first_fill_at=src + timedelta(seconds=13.5),
                                      source_price=0.5, actual_fill_price=0.51, is_live_fill="yes",
                                      created_at=src + timedelta(seconds=14)))
        self.db.commit()
        data = ld.execution_analytics(self.db, days=7)
        stages = {s["key"]: s["seconds"] for s in data["latency"]}
        self.assertAlmostEqual(stages["source_to_detected"]["median"], 13.0)
        self.assertAlmostEqual(stages["detected_to_filled"]["median"], 0.5)
        self.assertAlmostEqual(stages["source_to_filled"]["p99"], 13.5)
        self.assertAlmostEqual(data["slippage_cents"]["median"], 1.0)

    def test_skip_reasons_and_fill_rate(self):
        now = datetime.utcnow()
        for i, (decision, reason) in enumerate([("EXECUTED", None), ("FAILED", "NOT_FILLED_CANCELED"),
                                                ("SKIPPED", "PRICE_TOLERANCE"), ("SKIPPED", "EXPOSURE_LIMIT")]):
            self.db.add(SignalDecision(id=f"s{i}", side="BUY", sport="nba", decision=decision, reason_code=reason,
                                       source_timestamp=now - timedelta(minutes=i), created_at=now))
        self.db.commit()
        d = ld.execution_analytics(self.db)["decisions"]
        self.assertEqual(d["fill_rate_pct"], 50)
        self.assertEqual({r["reason"] for r in d["skip_reasons"]},
                         {"NOT_FILLED_CANCELED", "PRICE_TOLERANCE", "EXPOSURE_LIMIT"})

    def test_performance_uses_exchange_figures_and_keeps_recorded(self):
        self.lot("w", "asc-nfl-lar-ari-2026-11-15-neg-16pt5", "CLOSED", 4.1, -0.1)
        self.db.add(PnlReconciliation(position_id="w", status="CORRECTED", issues="WIN_AT_ENTRY_PRICE",
                                      exchange_cost=4.0, entry_fee=0.1, exit_fee=0, exchange_pnl=5.9,
                                      difference=6.0, checked_at=datetime.utcnow()))
        self.db.commit()
        data = ld.performance(self.db)
        self.assertAlmostEqual(data["recorded"]["all"]["pnl"], -0.1)
        self.assertAlmostEqual(data["corrected"]["all"]["pnl"], 5.9)
        self.assertEqual(data["corrections"][0]["issues"], ["WIN_AT_ENTRY_PRICE"])

    def test_comparison_is_labelled_paper(self):
        self.db.add(ResearchTrader(wallet="0xq", nickname="qinlaoban", is_benchmark=False, started_at=T))
        for i in range(12):
            self.db.add(ResearchPosition(id=f"r{i}", wallet="0xq", condition_id=f"c{i}", outcome="o", sport="nba",
                                         market_type="moneyline", stake_usd=3.0, entry_price=0.5, source_price=0.5,
                                         pnl_usd=2.9 if i % 2 else -3.0, status="CLOSED",
                                         closed_at=T + timedelta(hours=i)))
        self.db.commit()
        data = ld.trader_comparison(self.db)
        self.assertIn("PAPER", data["label"])
        row = data["traders"][0]
        self.assertEqual(row["closed"]["bets"], 12)
        self.assertIsNotNone(row["roi_90_low"])
        self.assertFalse(row["enough_data"])

    def test_comparison_counts_duplicate_lots_once_and_measures_edge(self):
        self.db.add(ResearchTrader(wallet="0xr", nickname="ropetard", is_benchmark=False, started_at=T, active=True))
        from app.models.audit import ResearchSignal
        for i in range(6):  # one burst: six lots on the same market and side
            self.db.add(ResearchPosition(id=f"rp|d{i}", wallet="0xr", condition_id="c-dup", outcome="Lakers",
                                         sport="nba", market_type="spread", stake_usd=3.0, shares=6.0,
                                         entry_price=0.50, entry_fee=0.10, source_price=0.5, close_price=0.53,
                                         pnl_usd=2.9, pnl_follow_sells_usd=0.5, status="CLOSED",
                                         opened_at=T + timedelta(seconds=i), closed_at=T + timedelta(hours=3)))
            self.db.add(ResearchSignal(id=f"d{i}", wallet="0xr", slug="nba-a-b-2026-11-20-spread-home-3pt5",
                                       side="BUY", source_timestamp=T, detected_at=T + timedelta(seconds=2)))
        self.db.commit()
        row = ld.trader_comparison(self.db)["traders"][0]
        self.assertEqual(row["closed"]["bets"], 1)
        self.assertEqual(row["duplicate_lots_ignored"], 5)
        self.assertAlmostEqual(row["edge"]["before_fee_cents"], 3.0)
        self.assertAlmostEqual(row["edge"]["after_fee_cents"], round(3.0 - 100 * 0.10 / 6, 2))
        self.assertEqual(row["follow_sells"], {"bets": 1, "pnl": 0.5, "hold_pnl": 2.9})

    def test_inactive_traders_are_archived_not_compared(self):
        self.db.add(ResearchTrader(wallet="0xb", nickname="BreakTheBank", is_benchmark=True, started_at=T, active=False))
        self.db.add(ResearchTrader(wallet="0xgone", nickname="nobets", started_at=T, active=False))
        self.db.add(ResearchPosition(id="rp|b1", wallet="0xb", condition_id="c1", outcome="o", stake_usd=3.0,
                                     pnl_usd=-3.0, status="CLOSED", opened_at=T, closed_at=T))
        self.db.commit()
        data = ld.trader_comparison(self.db)
        self.assertEqual(data["traders"], [])
        self.assertEqual([t["name"] for t in data["archived"]], ["BreakTheBank"])
        self.assertEqual(data["archived"][0]["closed"]["pnl"], -3.0)


if __name__ == "__main__":
    unittest.main()
