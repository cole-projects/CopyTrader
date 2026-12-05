"""Exchange reconciliation rebuilds P&L from Polymarket and never edits positions."""

import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.audit import PnlReconciliation
from app.models.order import Fill, Position
from app.services.pnl_reconcile import reconcile_live_pnl


def money(v):
    return {"value": str(v), "currency": "USD"}


def buy(slug, shares, yes_px, fee, eid="e1", intent="ORDER_INTENT_BUY_LONG"):
    return {"type": "ACTIVITY_TYPE_TRADE", "trade": {"isAggressor": True, "aggressorExecution": {
        "id": eid, "lastShares": str(shares), "lastPx": money(yes_px), "commissionNotionalCollected": money(fee),
        "order": {"marketSlug": slug, "action": "ORDER_ACTION_BUY", "intent": intent}},
        "passiveExecution": {"id": eid + "p", "lastShares": str(shares), "lastPx": money(yes_px),
                             "commissionNotionalCollected": money(-0.01),
                             "order": {"marketSlug": slug, "action": "ORDER_ACTION_SELL"}}}}


def settle(slug, qty, cash):
    return {"type": "ACTIVITY_TYPE_POSITION_RESOLUTION", "positionResolution": {
        "marketSlug": slug, "beforePosition": {"netPositionDecimal": str(qty), "cashValue": money(cash)},
        "afterPosition": {"netPositionDecimal": "0"}}}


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


class Client:
    def __init__(self, by_slug):
        self.by_slug = by_slug

    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        return {"activities": [a for a in self.by_slug.get(market_slug, []) if a["type"] == types], "eof": True}


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__, Fill.__table__, PnlReconciliation.__table__])
        self.db = sessionmaker(bind=engine)()

    def lot(self, pid, slug, qty, entry, cost, exit_price, pnl):
        p = Position(id=pid, source_trader_wallet="0xw", us_market_id=slug, outcome="Yes", side="BUY",
                     quantity_held=qty, entry_price=entry, entry_cost_usd=cost, current_price=exit_price,
                     pnl_usd=pnl, status="CLOSED", is_live=True, opened_at=datetime(2026, 11, 20),
                     closed_at=datetime(2026, 11, 21))
        self.db.add(p)
        self.db.commit()
        return p

    def test_win_recorded_at_entry_is_corrected_without_touching_the_position(self):
        p = self.lot("lar", "m-lar", 10, 0.40, 4.10, 0.40, -0.10)  # the bug: closed at entry
        client = Client({"m-lar": [buy("m-lar", 10, 0.40, 0.10), settle("m-lar", 10, 10)]})
        result = reconcile_live_pnl(self.db, client=client)
        row = result["rows"][0]
        self.assertEqual(row["status"], "CORRECTED")
        self.assertIn("WIN_AT_ENTRY_PRICE", row["issues"])
        self.assertAlmostEqual(row["exchange_pnl"], 10 - 4.0 - 0.10)  # counterparty rebate ignored
        self.assertAlmostEqual(row["entry_fee"], 0.10)
        self.db.refresh(p)
        self.assertEqual((p.status, p.pnl_usd, p.current_price), ("CLOSED", -0.10, 0.40))
        self.assertEqual(self.db.query(Fill).count(), 0)
        saved = self.db.get(PnlReconciliation, "lar")
        self.assertAlmostEqual(saved.difference, 6.0)

    def test_zero_share_lot_gets_its_real_loss(self):
        self.lot("nyg", "m-nyg", 0, 0.45, 0.0, 0.0, 0.0)
        client = Client({"m-nyg": [buy("m-nyg", 8, 0.45, 0.13), settle("m-nyg", 8, 0)]})
        row = reconcile_live_pnl(self.db, client=client)["rows"][0]
        self.assertIn("ZERO_SHARES", row["issues"])
        self.assertAlmostEqual(row["exchange_pnl"], -(8 * 0.45 + 0.13))

    def test_correct_lot_matches(self):
        self.lot("ok", "m-ok", 10, 0.60, 6.08, 0.0, -6.08)
        client = Client({"m-ok": [buy("m-ok", 10, 0.60, 0.08), settle("m-ok", 10, 0)]})
        result = reconcile_live_pnl(self.db, client=client)
        self.assertEqual(result["matched"], 1)
        self.assertAlmostEqual(result["difference"], 0.0)

    def test_no_side_uses_the_complement_price(self):
        self.lot("short", "m-no", 10, 0.30, 3.05, 1.0, 6.95)
        client = Client({"m-no": [buy("m-no", 10, 0.70, 0.05, intent="ORDER_INTENT_BUY_SHORT"), settle("m-no", 10, 10)]})
        row = reconcile_live_pnl(self.db, client=client)["rows"][0]
        self.assertAlmostEqual(row["exchange_cost"], 3.0)
        self.assertEqual(row["status"], "MATCHED")


if __name__ == "__main__":
    unittest.main()
