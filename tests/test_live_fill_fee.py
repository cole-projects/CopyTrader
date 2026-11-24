"""Regression: a live buy records Polymarket's commission in what it cost (Nov 22: 7 lots left it out)."""

import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.latency import LatencyRecord
from app.models.order import Fill, OrderRequest, Position
from app.models.signal import CopyOpportunity
from executor import LiveExecutor


def execution(eid, shares, yes_px, fee=None):
    row = {
        "id": eid,
        "type": "EXECUTION_TYPE_FILL",
        "lastShares": str(shares),
        "lastPx": {"value": str(yes_px), "currency": "USD"},
        "order": {"state": "ORDER_STATE_FILLED", "cumQuantity": "7"},
    }
    if fee is not None:
        row["commissionNotionalCollected"] = {"value": str(fee), "currency": "USD"}
    return row


class LiveFillFeeTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(
            engine,
            tables=[OrderRequest.__table__, Fill.__table__, Position.__table__,
                    CopyOpportunity.__table__, LatencyRecord.__table__],
        )
        self.db = sessionmaker(bind=engine)()
        self.order = OrderRequest(id="o1", us_market_id="aec-nba-a-b-2026-11-22", limit_price=0.43,
                                  submitted_at=datetime.utcnow(), status="PENDING")
        self.db.add(self.order)
        self.db.commit()

    def record(self, executions, outcome_key="yes"):
        return LiveExecutor(self.db)._record_fill(
            order=self.order, response={"id": "ex1", "executions": executions},
            source_trader_wallet="0xabc", international_market_id="0xcid", outcome="Yes",
            outcome_key=outcome_key, side="BUY", source_price=0.42, source_timestamp=None,
            detected_at=None, source_event_id=None, stake=3.0,
        )

    def test_commission_is_part_of_cost(self):
        result = self.record([execution("e1", 4, 0.42, fee=0.02), execution("e2", 3, 0.43, fee=0.01)])
        position = self.db.query(Position).one()
        shares_cost = 4 * 0.42 + 3 * 0.43
        self.assertAlmostEqual(position.entry_fee_usd, 0.03)
        self.assertAlmostEqual(position.entry_cost_usd, shares_cost + 0.03)
        self.assertAlmostEqual(result["entry_cost_usd"], shares_cost + 0.03)

    def test_same_execution_reported_twice_counts_once(self):
        self.record([execution("e1", 7, 0.42, fee=0.02), execution("e1", 0, 0.42, fee=0.02)])
        self.assertAlmostEqual(self.db.query(Position).one().entry_fee_usd, 0.02)

    def test_no_commission_reported_leaves_fee_unknown(self):
        self.record([execution("e1", 7, 0.42)])
        position = self.db.query(Position).one()
        self.assertIsNone(position.entry_fee_usd)
        self.assertAlmostEqual(position.entry_cost_usd, 7 * 0.42)


if __name__ == "__main__":
    unittest.main()
