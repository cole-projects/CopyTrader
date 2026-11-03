import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.market import MarketMapping
from matcher import MarketMatcher

US_MARKET = {
    "slug": "cbpac-usfed-hike2-2026-12-31-hike",
    "question": "Another Fed Rate Hike in 2026?",
    "active": True,
    "closed": False,
    "status": "MARKET_STATUS_OPEN",
    "orderPriceMinTickSize": 0.01,
}


class MatcherReviewTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[MarketMapping.__table__])
        self.db = sessionmaker(bind=engine)()
        self.matcher = MarketMatcher(self.db)

    def test_same_title_is_saved_for_review_but_not_copied(self):
        with mock.patch.object(self.matcher, "_fetch_slug", return_value=None), \
             mock.patch.object(self.matcher, "_search_exact", return_value=[US_MARKET]):
            result = self.matcher.verify_and_map(
                "0xcond", "Another Fed rate hike in 2026?", "Yes", "another-fed-rate-hike-in-2026"
            )
        self.assertIsNone(result)
        saved = self.db.query(MarketMapping).filter_by(international_market_id="0xcond").one()
        self.assertFalse(saved.is_verified)
        self.assertEqual(saved.us_market_id, US_MARKET["slug"])

    def test_approved_mapping_is_copied(self):
        self.db.add(
            MarketMapping(
                international_market_id="0xcond",
                us_market_id=US_MARKET["slug"],
                event_name=US_MARKET["question"],
                outcome="Yes",
                is_verified=True,
            )
        )
        self.db.commit()
        with mock.patch.object(self.matcher, "_fetch_slug", return_value=US_MARKET):
            result = self.matcher.verify_and_map("0xcond", "Another Fed rate hike in 2026?", "Yes")
        self.assertIsNotNone(result)
        self.assertEqual(result.us_market_id, US_MARKET["slug"])

    def test_nba_game_maps_the_named_team_to_yes_or_no(self):
        us = {
            **US_MARKET,
            "slug": "aec-nba-no-mem-2026-11-02",
            "question": "Who will win NO Pelicans vs MEM Grizzlies?",
            "marketSides": [
                {"long": True, "team": {"safeName": "Pelicans", "name": "New Orleans Pelicans"}},
                {"long": False, "team": {"safeName": "Grizzlies", "name": "Memphis Grizzlies"}},
            ],
        }
        with mock.patch.object(self.matcher.sports, "match", return_value=(us, "No")), \
             mock.patch.object(self.matcher, "_fetch_slug", return_value=us):
            result = self.matcher.verify_and_map(
                "0xgame", "Pelicans vs. Grizzlies", "Grizzlies", "nba-nop-mem-2026-11-02"
            )
        self.assertIsNotNone(result)
        self.assertEqual(result.us_market_id, us["slug"])
        self.assertEqual(result.outcome, "No")

    def test_sports_miss_does_not_fall_through_to_title_matching(self):
        with mock.patch.object(self.matcher.sports, "match", return_value=None), \
             mock.patch.object(self.matcher, "_search_exact") as search:
            result = self.matcher.verify_and_map(
                "0xgame", "Pelicans vs. Grizzlies", "Grizzlies", "nba-nop-mem-2026-11-02"
            )
        self.assertIsNone(result)
        search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
