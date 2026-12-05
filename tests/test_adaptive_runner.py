"""The adaptive win-rate sync runs off the live loop, only while a book sizes with Kelly."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from app.models.settings import StrategySettings
import main as worker_main

FIXED = StrategySettings(sizing_mode="fixed", paper_sizing_mode="fixed", paper_automation_paused=False)
PAPER_KELLY = StrategySettings(sizing_mode="fixed", paper_sizing_mode="kelly", paper_automation_paused=False)


class AdaptiveRunnerTests(unittest.TestCase):
    def test_fixed_stake_never_syncs(self):
        sync = mock.MagicMock(return_value={})
        with mock.patch.object(worker_main, "sync_tracked_wallets", sync):
            r = worker_main.AdaptiveRunner(session_factory=mock.MagicMock, every=300)
            self.assertFalse(r.maybe_start(FIXED, now=1000))
        sync.assert_not_called()

    def test_kelly_syncs_in_the_background_at_most_every_interval(self):
        started = threading.Event()
        release = threading.Event()
        threads = []

        def slow_sync(db):
            threads.append(threading.current_thread().name)
            started.set()
            release.wait(2)
            return {}

        with mock.patch.object(worker_main, "sync_tracked_wallets", slow_sync):
            r = worker_main.AdaptiveRunner(session_factory=mock.MagicMock, every=300)
            t0 = time.monotonic()
            self.assertTrue(r.maybe_start(PAPER_KELLY, now=1000))
            self.assertLess(time.monotonic() - t0, 0.5)  # did not wait for the slow sync
            self.assertTrue(started.wait(2))
            self.assertFalse(r.maybe_start(PAPER_KELLY, now=2000))  # still running: no second thread
            release.set()
            r._thread.join(2)
            self.assertFalse(r.maybe_start(PAPER_KELLY, now=1100))  # under 5 minutes since the last start
            self.assertTrue(r.maybe_start(PAPER_KELLY, now=1400))
            r._thread.join(2)
        self.assertEqual(threads, ["adaptive-sync", "adaptive-sync"])

    def test_a_failed_sync_is_logged_not_raised(self):
        def boom(db):
            raise RuntimeError("network")

        with mock.patch.object(worker_main, "sync_tracked_wallets", boom):
            r = worker_main.AdaptiveRunner(session_factory=mock.MagicMock, every=300)
            with self.assertLogs(worker_main.logger, level="WARNING"):
                r.maybe_start(PAPER_KELLY, now=1000)
                r._thread.join(2)


if __name__ == "__main__":
    unittest.main()
