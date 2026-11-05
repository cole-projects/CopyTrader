import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.adapters.polymarket_us import PolymarketUSError
from app.database import Base
from app.models.order import Fill, Position
from app.services.position_closer import (
    close_positions,
    exit_price_from_resolution,
    reconcile_settled_live_positions,
)


def fill(shares, yes_price):
    return {"type": "EXECUTION_TYPE_FILL", "lastShares": str(shares), "lastPx": {"value": str(yes_price), "currency": "USD"}}


class FakeClient:
    def __init__(
        self,
        close_response=None,
        close_error=None,
        remaining=0.0,
        activities=None,
    ):
        self.close_response = close_response or {"id": "ex-1", "executions": []}
        self.close_error = close_error
        self.remaining = remaining
        self.closed = []
        self.activities = activities or []

    def close_position(self, slug):
        self.closed.append(slug)
        if self.close_error:
            raise self.close_error
        return self.close_response

    def get_positions(self, slug=None, cursor=None):
        if not self.remaining:
            return {"positions": {}}
        return {"positions": {slug: {"netPositionDecimal": str(self.remaining)}}}

    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        return {"activities": self.activities, "eof": True}


class ClosePositionTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__, Fill.__table__])
        self.db = sessionmaker(bind=engine)()

    def add(self, pid, live, outcome="Yes", qty=10.0, entry=0.40, slug="m1"):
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
            is_live=live,
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_paper_position_closes_without_calling_polymarket(self):
        p = self.add("paper", live=False)
        client = FakeClient()
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "closed")
        self.assertEqual(p.status, "CLOSED")
        self.assertEqual(client.closed, [])

    def test_live_position_closes_only_after_polymarket_sells_it(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-1", "executions": [fill(10, 0.45)]}, remaining=0)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(client.closed, ["m1"])
        self.assertEqual(results[0]["status"], "closed")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.45)
        self.assertAlmostEqual(p.pnl_usd, 0.5)

    def test_live_no_position_uses_complementary_price(self):
        p = self.add("live-no", live=True, outcome="No")
        client = FakeClient({"id": "ex-2", "executions": [fill(10, 0.30)]}, remaining=0)
        close_positions(self.db, [p], client=client)
        self.assertAlmostEqual(p.current_price, 0.70)

    def test_rejected_close_leaves_position_open(self):
        p = self.add("live", live=True)
        client = FakeClient(close_error=PolymarketUSError("market closed", 400))
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "failed")
        self.assertEqual(p.status, "OPEN")

    def test_unfilled_close_leaves_position_open(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-3", "executions": []}, remaining=10)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "failed")
        self.assertEqual(p.status, "OPEN")

    def test_partial_close_keeps_the_rest_open(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-4", "executions": [fill(4, 0.45)]}, remaining=6)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "partial")
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.quantity_held, 6.0)

    def test_resolution_winner_closes_at_one(self):
        p = self.add("hawks", live=True, qty=10.63, entry=0.45, slug="spread")
        resolution = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "spread",
                "beforePosition": {
                    "netPositionDecimal": "10.6300",
                    "cashValue": {"value": "10.63", "currency": "USD"},
                },
                "afterPosition": {
                    "netPositionDecimal": "0.0000",
                    "cashValue": {"value": "0", "currency": "USD"},
                    "realized": {"value": "5.8465", "currency": "USD"},
                },
            },
        }
        client = FakeClient(activities=[resolution])
        results = reconcile_settled_live_positions(self.db, {}, client=client)
        self.assertEqual(results[0]["status"], "closed (settled)")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 1.0)
        self.assertEqual(client.closed, [])

    def test_still_held_us_position_stays_open(self):
        p = self.add("live", live=True, slug="m1")
        reconcile_settled_live_positions(
            self.db,
            {"m1": {"netPositionDecimal": "10"}},
            client=FakeClient(),
        )
        self.assertEqual(p.status, "OPEN")

    def test_paper_position_is_not_auto_settled(self):
        p = self.add("paper", live=False, slug="gone")
        reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(p.status, "OPEN")

    def test_missing_us_row_with_last_mark_near_one_settles_win(self):
        p = self.add("live", live=True, slug="gone")
        p.current_price = 0.99
        self.db.commit()
        reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 1.0)

    def test_resolution_maps_payout_to_one_or_zero(self):
        won = {
            "beforePosition": {
                "netPositionDecimal": "8.62",
                "cashValue": {"value": "8.62", "currency": "USD"},
            },
            "afterPosition": {"netPositionDecimal": "0"},
        }
        lost = {
            "beforePosition": {
                "netPositionDecimal": "9.25",
                "cashValue": {"value": "0", "currency": "USD"},
            },
            "afterPosition": {"netPositionDecimal": "0"},
        }
        self.assertEqual(exit_price_from_resolution(won, 8.62), 1.0)
        self.assertEqual(exit_price_from_resolution(lost, 9.25), 0.0)


if __name__ == "__main__":
    unittest.main()
