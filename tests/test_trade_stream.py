"""Real-time trade stream: payload mapping, wallet filter, watchdog, and the worker's pause gate."""

import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from app.services import trade_stream
from app.services.trade_stream import TradeStream, to_row

W = "0xf0318c32136c2db7fec88b84869aee6a1106c80c"


def frame(wallet=W, tx="0xt", **extra):
    payload = {"proxyWallet": wallet, "transactionHash": tx, "conditionId": "0xc", "outcome": "Lakers",
               "side": "buy", "price": 0.44, "size": 10, "timestamp": 1796376524, "slug": "nba-a-b-2026-12-04",
               **extra}
    return json.dumps({"connection_id": "x", "timestamp": 1, "topic": "activity", "type": "trades",
                       "payload": payload})


class TradeStreamTests(unittest.TestCase):
    def stream(self, wallets=(W,)):
        s = TradeStream(lambda: list(wallets))
        s.refresh_wallets(force=True)
        return s

    def test_payload_maps_to_the_data_api_shape(self):
        row = to_row(json.loads(frame(wallet=W.upper().replace("0X", "0x")))["payload"])
        self.assertEqual(row["proxy_wallet"], W)
        self.assertEqual((row["transaction_hash"], row["condition_id"], row["side"]), ("0xt", "0xc", "BUY"))
        self.assertEqual((row["price"], row["size"], row["timestamp"]), (0.44, 10.0, 1796376524))
        self.assertEqual(row["type"], "TRADE")
        self.assertIsNone(to_row({"proxyWallet": W}))  # incomplete payloads are dropped

    def test_only_watched_wallets_are_kept(self):
        s = self.stream()
        self.assertIsNotNone(s.handle_message(frame()))
        self.assertIsNone(s.handle_message(frame(wallet="0xother")))
        self.assertIsNone(s.handle_message(""))  # keep-alive frames
        self.assertIsNone(s.handle_message("not json"))
        self.assertEqual(len(s.drain()), 1)
        self.assertEqual(s.drain(), [])

    def test_wallet_list_refreshes(self):
        wallets = {W}
        s = TradeStream(lambda: wallets, refresh_seconds=0)
        s.refresh_wallets(force=True)
        wallets = {"0xnew"}
        s._wallets_fn = lambda: wallets
        s.refresh_wallets()
        self.assertIsNotNone(s.handle_message(frame(wallet="0xnew")))
        self.assertIsNone(s.handle_message(frame()))

    def test_wait_returns_as_soon_as_a_trade_arrives(self):
        s = self.stream()
        threading.Timer(0.05, lambda: s.handle_message(frame())).start()
        started = time.time()
        rows = s.wait(5)
        self.assertEqual(len(rows), 1)
        self.assertLess(time.time() - started, 2)

    def test_watchdog_flags_a_silent_stream(self):
        s = self.stream()
        s.silence_seconds = 30
        s.last_message_at = time.time()
        self.assertFalse(s.silent_too_long())
        self.assertTrue(s.silent_too_long(now=time.time() + 31))

    def test_silent_connection_is_reconnected(self):
        """The listener drops a connection that goes quiet and opens a new one."""
        opened = []

        class QuietSocket:
            def __enter__(self):
                opened.append(time.time())
                return self

            def __exit__(self, *a):
                return False

            def send(self, _):
                pass

            def recv(self, timeout=None):
                time.sleep(0.01)
                raise TimeoutError

        s = TradeStream(lambda: [W], silence_seconds=0.05)
        with mock.patch("websockets.sync.client.connect", lambda *a, **k: QuietSocket()), \
                mock.patch.object(trade_stream, "MAX_BACKOFF_SECONDS", 0.01):
            s.start()
            deadline = time.time() + 3
            while len(opened) < 2 and time.time() < deadline:
                time.sleep(0.02)
            s.stop()
        self.assertGreaterEqual(len(opened), 2)
        self.assertGreaterEqual(s.reconnects, 1)


class WorkerStreamGateTests(unittest.TestCase):
    """Stream trades go through the live pipeline only while live copying is on and not paused."""

    def run_gate(self, paused, live):
        import main as worker_main
        from app.config import ExecutionMode

        s = TradeStream(lambda: [W])
        s.refresh_wallets(force=True)
        s.handle_message(frame())
        db = mock.MagicMock()
        db.query.return_value.filter_by.return_value.first.return_value = mock.Mock(automation_paused=paused)
        monitor = mock.Mock()
        monitor.ingest_stream_rows.return_value = [{"side": "BUY"}]
        mode = ExecutionMode(paper_mode=not live, live_trading=live)
        with mock.patch.object(worker_main, "read_execution_mode", return_value=mode), \
                mock.patch.object(worker_main, "_live_wallets", return_value=[W]), \
                mock.patch.object(worker_main, "process_events") as process:
            worker_main._wait_for_stream(db, s, time.time() + 0.2, monitor, None, None, None, None)
        return process, monitor

    def test_live_on_processes_stream_trades(self):
        process, monitor = self.run_gate(paused=False, live=True)
        process.assert_called_once()
        monitor.ingest_stream_rows.assert_called_once()

    def test_paused_drops_stream_trades(self):
        process, monitor = self.run_gate(paused=True, live=True)
        process.assert_not_called()
        monitor.ingest_stream_rows.assert_not_called()

    def test_live_off_drops_stream_trades(self):
        process, _ = self.run_gate(paused=False, live=False)
        process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
