import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.clear_history import in_scoreboard, scoreboard_start_utc


class ScoreboardWindowTests(unittest.TestCase):
    def test_window_starts_at_the_jets_close(self):
        self.assertEqual(scoreboard_start_utc(), datetime(2026, 11, 8, 21, 10))

    def test_jets_trade_counts_and_earlier_trades_do_not(self):
        self.assertTrue(in_scoreboard(datetime(2026, 11, 8, 21, 10)))
        self.assertTrue(in_scoreboard(datetime(2026, 11, 8, 21, 11)))
        self.assertFalse(in_scoreboard(datetime(2026, 11, 8, 21, 9)))
        self.assertFalse(in_scoreboard(None))


if __name__ == "__main__":
    unittest.main()
