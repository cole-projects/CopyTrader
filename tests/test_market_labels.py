import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.market_labels import from_sports_slug


class MarketLabelTests(unittest.TestCase):
    def test_nba_spreads_from_closed_rows(self):
        self.assertEqual(
            from_sports_slug("asc-nba-uta-no-2026-11-04-pos-2pt5"),
            "Jazz +2.5 vs Pelicans",
        )
        self.assertEqual(
            from_sports_slug("asc-nba-uta-no-2026-11-04-pos-4pt5"),
            "Jazz +4.5 vs Pelicans",
        )
        self.assertEqual(
            from_sports_slug("asc-nba-mil-bos-2026-11-04-pos-11pt5"),
            "Bucks +11.5 vs Celtics",
        )
        self.assertEqual(
            from_sports_slug("asc-nba-atl-was-2026-11-04-neg-3pt5"),
            "Hawks -3.5 vs Wizards",
        )

    def test_nba_moneyline(self):
        self.assertEqual(
            from_sports_slug("aec-nba-atl-was-2026-11-04"),
            "Hawks vs Wizards",
        )

    def test_unknown_slug_stays_none(self):
        self.assertIsNone(from_sports_slug("will-trump-win-2028"))
        self.assertIsNone(from_sports_slug(None))


if __name__ == "__main__":
    unittest.main()
