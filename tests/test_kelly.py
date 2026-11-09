import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.adaptive import AdaptiveSportModel
from app.models.order import Position
from app.models.settings import StrategySettings
from app.services.adaptive import BREAK_THE_BANK, ensure_seeded, seed_wallet_rates
from app.services.kelly import (
    copy_stake,
    full_kelly_fraction,
    game_key,
    kelly_stake_usd,
    same_game_already_open,
)

NBA = "aec-nba-atl-was-2026-11-04"
NFL = "asc-nfl-chi-sea-2026-11-03"
OTHER = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


class KellyMathTests(unittest.TestCase):
    def test_forty_cents_at_seventy_percent(self):
        self.assertAlmostEqual(full_kelly_fraction(0.70, 0.40), 0.50)
        self.assertAlmostEqual(kelly_stake_usd(0.70, 0.40, 0.25, 15), 1.875)

    def test_sixty_cents_at_seventy_five_percent(self):
        self.assertAlmostEqual(full_kelly_fraction(0.75, 0.60), 0.375)
        self.assertAlmostEqual(kelly_stake_usd(0.75, 0.60, 0.25, 15), 1.40625)

    def test_no_edge_is_zero(self):
        self.assertEqual(full_kelly_fraction(0.46, 0.46), 0.0)
        self.assertEqual(kelly_stake_usd(0.40, 0.50, 0.25, 15), 0.0)

    def test_us_and_intl_slugs_are_the_same_game(self):
        self.assertEqual(
            game_key("aec-nba-atl-was-2026-11-04"),
            game_key("nba-was-atl-2026-11-04"),
        )
        self.assertEqual(
            game_key("asc-nfl-chi-sea-2026-11-03-neg-3pt5"),
            game_key("nfl-chi-sea-2026-11-03"),
        )

    def test_fixed_mode_keeps_the_flat_stake(self):
        settings = StrategySettings(sizing_mode="fixed", fixed_stake_usd=3.0)
        stake, reason = copy_stake(settings, 0.40)
        self.assertEqual(stake, 3.0)
        self.assertIsNone(reason)


class KellyCopyStakeTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(
            engine,
            tables=[AdaptiveSportModel.__table__, StrategySettings.__table__],
        )
        self.db = sessionmaker(bind=engine)()
        ensure_seeded(self.db)

    def _seed_other(self, nba=70, nfl=70):
        seed_wallet_rates(self.db, OTHER, nba, nfl)

    def _settings(self, **kwargs):
        values = dict(
            sizing_mode="kelly",
            kelly_probability_source="manual",
            kelly_fraction=0.25,
            kelly_bankroll_usd=15,
            max_price_difference_cents=3.0,
        )
        values.update(kwargs)
        return StrategySettings(**values)

    def test_kelly_mode_skips_when_seeded_rate_is_below_the_fill(self):
        self._seed_other(35, 50)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
        )
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "KELLY_NO_EDGE")

    def test_nba_uses_that_wallets_nba_seed_not_fifty_four(self):
        self._seed_other(70, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.40, 0.25, 15))

    def test_nfl_uses_that_wallets_nfl_seed(self):
        self._seed_other(40, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NFL,
            db=self.db,
            source_wallet=OTHER,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.40, 0.25, 15))

    def test_break_the_bank_nba_uses_historical_seed(self):
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=BREAK_THE_BANK,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.421, 0.40, 0.25, 15))

    def test_non_sports_skips_instead_of_using_fifty_four(self):
        self._seed_other(70, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id="will-fed-hike-2026",
            db=self.db,
            source_wallet=OTHER,
        )
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "KELLY_NO_RATE")

    def test_missing_market_skips_instead_of_using_fifty_four(self):
        stake, reason = copy_stake(self._settings(), 0.40, db=self.db)
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "KELLY_NO_RATE")

    def test_unseeded_wallet_skips_instead_of_using_fifty_four(self):
        unknown = "0xcccccccccccccccccccccccccccccccccccccccc"
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=unknown,
        )
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "KELLY_NO_RATE")

    def test_kelly_sizes_off_the_ask_when_inside_the_cent_window(self):
        self._seed_other(70, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.42,
            max_price_diff_cents=3.0,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.42, 0.25, 15))

    def test_kelly_allows_ask_equal_to_the_cent_window(self):
        self._seed_other(70, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.43,
            max_price_diff_cents=3.0,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.43, 0.25, 15))

    def test_kelly_skips_when_the_ask_exceeds_the_cent_window(self):
        self._seed_other(70, 70)
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.44,
        )
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "PRICE_TOLERANCE")

    def test_paper_kelly_uses_the_paper_bankroll(self):
        self._seed_other(70, 70)
        settings = self._settings(
            kelly_bankroll_usd=15,
            paper_sizing_mode="kelly",
            paper_kelly_fraction=0.25,
            paper_kelly_bankroll_usd=400,
            paper_kelly_probability_source="manual",
        )
        stake, reason = copy_stake(
            settings,
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.40,
            live=False,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.40, 0.25, 400))
        live_stake, live_reason = copy_stake(
            settings,
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.40,
            live=True,
        )
        self.assertIsNone(live_reason)
        self.assertAlmostEqual(live_stake, kelly_stake_usd(0.70, 0.40, 0.25, 15))

    def test_backtest_kelly_uses_the_backtest_bankroll(self):
        self._seed_other(70, 70)
        settings = self._settings(
            kelly_bankroll_usd=15,
            paper_kelly_bankroll_usd=400,
            paper_sizing_mode="kelly",
            backtest_sizing_mode="kelly",
            backtest_kelly_fraction=0.25,
            backtest_kelly_bankroll_usd=200,
            backtest_kelly_probability_source="manual",
        )
        stake, reason = copy_stake(
            settings,
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.42,
            book="backtest",
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.42, 0.25, 200))
        live_stake, _ = copy_stake(
            settings, 0.40, market_id=NBA, db=self.db, source_wallet=OTHER, us_ask=0.42
        )
        paper_stake, _ = copy_stake(
            settings,
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=OTHER,
            us_ask=0.42,
            live=False,
        )
        self.assertAlmostEqual(live_stake, kelly_stake_usd(0.70, 0.42, 0.25, 15))
        self.assertAlmostEqual(paper_stake, kelly_stake_usd(0.70, 0.42, 0.25, 400))

    def test_kelly_skips_when_the_ask_wipes_the_edge(self):
        stake, reason = copy_stake(
            self._settings(),
            0.40,
            market_id=NBA,
            db=self.db,
            source_wallet=BREAK_THE_BANK,
            us_ask=0.43,
            max_price_diff_cents=3.0,
        )
        self.assertEqual(stake, 0.0)
        self.assertEqual(reason, "KELLY_NO_EDGE")


class SameGameTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__])
        self.db = sessionmaker(bind=engine)()

    def test_spread_on_the_same_game_counts_as_open(self):
        self.db.add(
            Position(
                id="ml",
                source_trader_wallet="0xabc",
                us_market_id="aec-nba-atl-was-2026-11-04",
                outcome="Hawks",
                side="BUY",
                quantity_held=5,
                entry_price=0.4,
                entry_cost_usd=3,
                status="OPEN",
                is_live=True,
                opened_at=datetime.utcnow(),
            )
        )
        self.db.commit()
        self.assertTrue(
            same_game_already_open(self.db, "aec-nba-atl-was-2026-11-04-neg-3pt5")
        )
        self.assertFalse(same_game_already_open(self.db, "aec-nba-mia-bos-2026-11-04"))


if __name__ == "__main__":
    unittest.main()
