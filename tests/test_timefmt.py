import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.timefmt import iso_utc


class IsoUtcTests(unittest.TestCase):
    def test_naive_datetime_is_utc(self):
        self.assertEqual(iso_utc(datetime(2026, 11, 5, 7, 14, 0)), "2026-11-05T07:14:00Z")

    def test_aware_datetime_converts_to_utc(self):
        eastern = timezone(timedelta(hours=-5))
        value = datetime(2026, 11, 5, 2, 14, 0, tzinfo=eastern)
        self.assertEqual(iso_utc(value), "2026-11-05T07:14:00Z")

    def test_none(self):
        self.assertIsNone(iso_utc(None))


if __name__ == "__main__":
    unittest.main()
