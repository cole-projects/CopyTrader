import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.clear_history import in_scoreboard, in_window, previous_windows, scoreboard_start_utc


class ScoreboardWindowTests(unittest.TestCase):
    def test_window_starts_when_ropetard_went_live(self):
        # 5:38 PM Eastern on Dec 4, 2026 = 22:38 UTC.
        self.assertEqual(scoreboard_start_utc(), datetime(2026, 12, 4, 22, 38))

    def test_new_trades_count_and_earlier_trades_do_not(self):
        self.assertTrue(in_scoreboard(datetime(2026, 12, 4, 22, 38)))
        self.assertTrue(in_scoreboard(datetime(2026, 12, 5, 1, 0)))
        self.assertFalse(in_scoreboard(datetime(2026, 12, 4, 22, 37)))
        self.assertFalse(in_scoreboard(datetime(2026, 11, 20)))
        self.assertFalse(in_scoreboard(None))

    def test_breakthebank_keeps_his_own_window(self):
        (name, start, end), = previous_windows()
        self.assertEqual(name, "BreakTheBank")
        self.assertEqual(start, datetime(2026, 11, 8, 21, 10))  # the Jets close
        self.assertEqual(end, scoreboard_start_utc())
        self.assertTrue(in_window(datetime(2026, 11, 20), start, end))
        self.assertFalse(in_window(datetime(2026, 11, 8, 21, 9), start, end))
        self.assertFalse(in_window(datetime(2026, 12, 4, 22, 38), start, end))  # belongs to ropetard


if __name__ == "__main__":
    unittest.main()
