import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from sports import parse_international_game, pick_market, same_game, us_outcome

START = "2026-11-03T01:00:00Z"


def side(name, long, line=None):
    return {
        "description": line or name,
        "long": long,
        "team": {"safeName": name.split()[-1], "name": name},
    }


def moneyline(start=START):
    return {
        "slug": "aec-nba-no-mem-2026-11-02",
        "sportsMarketType": "basketball_team_full_game_winner",
        "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_MONEYLINE",
        "gameStartTime": start,
        "marketSides": [side("New Orleans Pelicans", True), side("Memphis Grizzlies", False)],
    }


def spread(sign, points):
    tag = "pos" if sign == "+" else "neg"
    other = "-" if sign == "+" else "+"
    return {
        "slug": f"asc-nba-no-mem-2026-11-02-{tag}-{points}".replace(".", "pt"),
        "sportsMarketType": "basketball_team_full_game_spread",
        "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_SPREAD",
        "gameStartTime": START,
        "marketSides": [
            side("New Orleans Pelicans", True, f"{sign}{points:.2f}"),
            side("Memphis Grizzlies", False, f"{other}{points:.2f}"),
        ],
    }


def us_event(start=START):
    return {
        "slug": "nba-no-mem-2026-11-02",
        "markets": [moneyline(start), spread("+", 5.5), spread("-", 5.5), spread("+", 7.5)],
    }


INTL_MONEYLINE = {
    "slug": "nba-nop-mem-2026-11-02",
    "question": "Pelicans vs. Grizzlies",
    "outcomes": '["Pelicans", "Grizzlies"]',
    "sportsMarketType": "moneyline",
    "gameStartTime": "2026-11-03 01:00:00+00",
}

INTL_SPREAD = {
    "slug": "nba-nop-mem-2026-11-02-spread-home-5pt5",
    "question": "Spread: Grizzlies (-5.5)",
    "outcomes": '["Grizzlies", "Pelicans"]',
    "sportsMarketType": "spreads",
    "line": -5.5,
    "gameStartTime": "2026-11-03 01:00:00+00",
}


class SportsMatcherTests(unittest.TestCase):
    def test_moneyline_maps_each_team_to_its_side(self):
        bet = parse_international_game(INTL_MONEYLINE)
        market = pick_market(bet, us_event())
        self.assertEqual(market["slug"], "aec-nba-no-mem-2026-11-02")
        self.assertEqual(us_outcome(market, "Pelicans"), "Yes")
        self.assertEqual(us_outcome(market, "Grizzlies"), "No")

    def test_spread_picks_the_same_line_and_side(self):
        bet = parse_international_game(INTL_SPREAD)
        market = pick_market(bet, us_event())
        # Grizzlies -5.5 is the other side of "Pelicans +5.5"
        self.assertEqual(market["slug"], "asc-nba-no-mem-2026-11-02-pos-5pt5")
        self.assertEqual(us_outcome(market, "Grizzlies"), "No")
        self.assertEqual(us_outcome(market, "Pelicans"), "Yes")

    def test_spread_favorite_on_long_side(self):
        intl = dict(INTL_SPREAD, question="Spread: Pelicans (-5.5)", outcomes='["Pelicans", "Grizzlies"]')
        market = pick_market(parse_international_game(intl), us_event())
        self.assertEqual(market["slug"], "asc-nba-no-mem-2026-11-02-neg-5pt5")
        self.assertEqual(us_outcome(market, "Pelicans"), "Yes")

    def test_spread_line_not_on_us_is_not_copied(self):
        intl = dict(INTL_SPREAD, line=-6.5, question="Spread: Grizzlies (-6.5)")
        self.assertIsNone(pick_market(parse_international_game(intl), us_event()))

    def test_different_start_time_is_a_different_game(self):
        bet = parse_international_game(INTL_MONEYLINE)
        self.assertIsNone(same_game(bet, us_event(start="2026-11-14T01:00:00Z")))

    def test_other_leagues_and_bet_types_are_skipped(self):
        self.assertIsNone(parse_international_game(dict(INTL_MONEYLINE, slug="cbb-duke-unc-2026-11-02")))
        self.assertIsNone(parse_international_game(dict(INTL_MONEYLINE, sportsMarketType="totals")))

    def test_event_from_another_league_does_not_match(self):
        bet = parse_international_game(INTL_MONEYLINE)
        self.assertIsNone(same_game(bet, dict(us_event(), slug="wnba-no-mem-2026-11-02")))

    def test_us_slug_date_can_differ_when_kickoff_matches(self):
        bet = parse_international_game(INTL_MONEYLINE)
        event = dict(us_event(), slug="nba-no-mem-2026-11-01")
        self.assertEqual(same_game(bet, event)["slug"], "aec-nba-no-mem-2026-11-02")

    def test_unknown_team_is_not_mapped(self):
        self.assertIsNone(us_outcome(moneyline(), "Lakers"))


if __name__ == "__main__":
    unittest.main()
