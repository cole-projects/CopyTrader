"""Latency Lab: time from the source trader's trade to your live fill, split by stage."""
import asyncio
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
from app.models.latency import LatencyRecord
from app.routers.latency import latency_stats


def _fill(db, rid, his_trade, seen_s, order_s, fill_s, his=0.50, ours=0.52, live="yes"):
    seen = his_trade + timedelta(seconds=seen_s)
    sent = seen + timedelta(seconds=order_s)
    filled = sent + timedelta(seconds=fill_s)
    db.add(LatencyRecord(
        id=rid, us_market_id=f"aec-nba-{rid}", outcome="Lakers", source_trade_timestamp=his_trade,
        first_detected_at=seen, submitted_at=sent, first_fill_at=filled, fully_filled_at=filled,
        status="FILLED", source_price=his, actual_fill_price=ours, is_live_fill=live, created_at=seen,
    ))


class CopyTimeTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        new = datetime(2026, 12, 5, 2, 0)  # after ropetard went live
        _fill(self.db, "a", new, 1.0, 0.25, 0.25)                      # 1.5 s
        _fill(self.db, "b", new + timedelta(minutes=5), 2.0, 0.5, 0.5)  # 3.0 s
        _fill(self.db, "paper", new, 9.0, 1.0, 1.0, live="no")           # not live: ignored
        _fill(self.db, "btb", datetime(2026, 11, 20), 12.0, 0.5, 0.5)    # BreakTheBank era: 13 s
        self.db.commit()
        self.out = asyncio.run(latency_stats(db=self.db))["copy_times"]

    def test_his_trade_to_your_fill(self):
        total = self.out["his_trade_to_fill"]
        self.assertEqual(total["sample_count"], 2)
        self.assertEqual(total["median_ms"], 2250.0)

    def test_stages_add_up(self):
        stages = {s["key"]: s["median_ms"] for s in self.out["stages"]}
        self.assertEqual(stages, {"seen": 1500.0, "order": 375.0, "fill": 375.0})

    def test_recent_newest_first_with_price_gap(self):
        first = self.out["recent"][0]
        self.assertEqual(first["id"], "b")
        self.assertEqual(first["total_ms"], 3000)
        self.assertEqual(first["cents_worse"], 2.0)
        self.assertEqual([r["id"] for r in self.out["recent"]], ["b", "a"])

    def test_previous_trader_kept_for_comparison(self):
        (btb,) = self.out["previous"]
        self.assertEqual((btb["name"], btb["sample_count"], btb["median_ms"]), ("BreakTheBank", 1, 13000.0))


if __name__ == "__main__":
    unittest.main()
