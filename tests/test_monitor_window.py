"""Regression: late-indexed and burst trades from the source wallet are not dropped."""

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.signal import SourceTradeEvent
from app.models.trader import TraderCursor
import monitor as monitor_module
from monitor import SourceTradeMonitor

WALLET = "0xsource"


def trade(ts, tx, side="BUY"):
    return {"type": "TRADE", "timestamp": ts, "transaction_hash": tx, "condition_id": "0xc",
            "outcome": "Lakers", "side": side, "size": 10, "price": 0.5, "slug": "nba-a-b", "title": "A vs B"}


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeHttp:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params or {}))
        return FakeResponse(self.pages.pop(0) if self.pages else {"data": []})


class MonitorWindowTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[SourceTradeEvent.__table__, TraderCursor.__table__])
        self.db = sessionmaker(bind=engine)()
        self.monitor = SourceTradeMonitor(self.db)
        self.t0 = 1_795_000_000

    def run_poll(self, pages):
        self.monitor.client = FakeHttp(pages)
        return self.monitor.monitor_wallet(WALLET)

    def start(self):
        self.assertEqual(self.run_poll([{"data": [trade(self.t0, "0xold")]}]), [])

    def test_late_indexed_older_trade_is_still_reported(self):
        self.start()
        first = self.run_poll([{"data": [trade(self.t0 + 30, "0xnew")]}])
        self.assertEqual([e["transaction_hash"] for e in first], ["0xnew"])
        # A trade made 10s before 0xnew only shows up on the next poll; it used to be skipped.
        late = self.run_poll([{"data": [trade(self.t0 + 30, "0xnew"), trade(self.t0 + 20, "0xlate")]}])
        self.assertEqual([e["transaction_hash"] for e in late], ["0xlate"])
        self.assertIn("start", self.monitor.client.calls[0])

    def test_same_trade_is_never_reported_twice(self):
        self.start()
        self.run_poll([{"data": [trade(self.t0 + 5, "0xa")]}])
        again = self.run_poll([{"data": [trade(self.t0 + 5, "0xa")]}])
        self.assertEqual(again, [])

    def test_burst_larger_than_one_page_is_paged(self):
        self.start()
        page1 = {"data": [trade(self.t0 + 50 - i, f"0x{i}") for i in range(3)],
                 "pagination": {"has_more": True, "next_cursor": "c2"}}
        page2 = {"data": [trade(self.t0 + 40, "0xdeep")], "pagination": {"has_more": False}}
        events = self.run_poll([page1, page2])
        self.assertEqual(len(events), 4)
        self.assertEqual(self.monitor.client.calls[1].get("cursor"), "c2")
        # Reported oldest first, the order he traded in.
        stamps = [e["source_timestamp"] for e in events]
        self.assertEqual(stamps, sorted(stamps))

    def test_trades_older_than_the_lookback_are_ignored(self):
        self.start()
        self.run_poll([{"data": [trade(self.t0 + 1000, "0xlatest")]}])
        stale = self.run_poll([{"data": [trade(self.t0 + 1000 - monitor_module.LOOKBACK_SECONDS - 5, "0xstale")]}])
        self.assertEqual(stale, [])

    def test_stream_trade_then_poll_copy_is_acted_on_once(self):
        from app.services.trade_stream import to_row

        self.start()
        stream_row = to_row({"proxyWallet": WALLET, "transactionHash": "0xnew", "conditionId": "0xc",
                             "outcome": "Lakers", "side": "BUY", "price": 0.5, "size": 10,
                             "timestamp": self.t0 + 11, "slug": "nba-a-b"})
        events = self.monitor.ingest_stream_rows([stream_row], WALLET)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["detected_at"], stream_row["detected_at"])
        self.assertEqual(self.monitor.ingest_stream_rows([stream_row], WALLET), [])
        # The poller sees the same trade a few seconds later (timestamp off by one): ignored.
        self.assertEqual(self.run_poll([{"data": [trade(self.t0 + 10, "0xnew")]}]), [])


if __name__ == "__main__":
    unittest.main()
