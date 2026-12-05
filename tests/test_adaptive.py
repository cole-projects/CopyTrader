import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.adaptive import AdaptiveFill, AdaptiveObservation, AdaptiveSportModel
from app.models.paper_trading import PaperAccount
from app.models.settings import StrategySettings
from app.models.trader import TrackedTrader
from app.services.adaptive import (
    BREAK_THE_BANK,
    USER_PRIOR_GAMES,
    apply_observation,
    current_probability,
    ensure_seeded,
    record_fill,
    seed_wallet_rates,
    sport_from_slug,
    sync_adaptive_model,
    _wallets_to_sync,
)
from app.services.kelly import copy_stake, kelly_stake_usd
from app.services.wallet_activity import is_copyable_sports_trade, is_sports_trade


def _buy(
    slug="nba-atl-was-2026-11-04",
    outcome="Hawks",
    price=0.41,
    when=None,
    tx="tx1",
    cid="0xgame",
    wallet=BREAK_THE_BANK,
):
    return {
        "source_trader_wallet": wallet,
        "international_market_id": cid,
        "outcome": outcome,
        "side": "BUY",
        "quantity": 10,
        "price": price,
        "source_timestamp": when or datetime(2026, 11, 4, 20, 0, 0),
        "transaction_hash": tx,
        "slug": slug,
        "title": slug,
    }


class AdaptiveModelTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        ensure_seeded(self.db)

    def tearDown(self):
        self.db.close()

    def test_seeds_break_the_bank_historical_rates(self):
        self.assertAlmostEqual(current_probability(self.db, "nba"), 0.421)
        self.assertAlmostEqual(current_probability(self.db, "nfl"), 0.534)

    def test_bayesian_update_after_one_nba_win(self):
        p = apply_observation(self.db, "nba", 1.0)
        # α=114.091+1, β=156.909, n=272
        self.assertAlmostEqual(p, 115.091 / 272.0, places=6)

    def test_bayesian_update_after_one_nfl_loss(self):
        p = apply_observation(self.db, "nfl", 0.0)
        self.assertAlmostEqual(p, 151.122 / 284.0, places=6)

    def test_same_game_fills_inside_window_are_one_observation(self):
        t0 = datetime(2026, 11, 4, 20, 0, 0)
        record_fill(self.db, _buy(tx="ml", cid="0xml", when=t0), window_seconds=600)
        record_fill(
            self.db,
            _buy(
                slug="nba-atl-was-2026-11-04-neg-3pt5",
                outcome="Hawks",
                tx="spread",
                cid="0xspread",
                when=t0 + timedelta(minutes=8),
            ),
            window_seconds=600,
        )
        observations = self.db.query(AdaptiveObservation).all()
        self.assertEqual(len(observations), 1)
        fills = self.db.query(AdaptiveFill).all()
        self.assertEqual(len(fills), 2)
        self.assertEqual({row.observation_id for row in fills}, {observations[0].id})

        quotes = {
            "0xml": {"hawks": {"price": 1.0, "closed": True, "outcome": "Hawks"}},
            "0xspread": {"hawks": {"price": 1.0, "closed": True, "outcome": "Hawks"}},
        }
        sync_adaptive_model(self.db, activities=[], quotes=quotes)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 115.091 / 272.0, places=5)
        self.assertTrue(self.db.query(AdaptiveObservation).one().applied)

    def test_fills_outside_window_are_two_observations(self):
        t0 = datetime(2026, 11, 4, 20, 0, 0)
        record_fill(self.db, _buy(tx="a", when=t0), window_seconds=600)
        record_fill(
            self.db,
            _buy(tx="b", cid="0xother", when=t0 + timedelta(minutes=11)),
            window_seconds=600,
        )
        self.assertEqual(self.db.query(AdaptiveObservation).count(), 2)

    def test_records_non_copyable_nba_totals(self):
        event = _buy(slug="nba-atl-was-2026-11-04-total-o225", outcome="Over", tx="tot")
        self.assertTrue(is_sports_trade(event))
        self.assertFalse(is_copyable_sports_trade(event))
        fill = record_fill(self.db, event)
        self.assertIsNotNone(fill)
        self.assertEqual(fill.sport, "nba")
        self.assertAlmostEqual(fill.estimated_probability, 0.421)

    def test_redeem_at_one_settles_open_fill(self):
        record_fill(self.db, _buy(tx="open", cid="0xhold"))
        redeem = _buy(tx="redeem", cid="0xhold")
        redeem["side"] = "SELL"
        redeem["price"] = 1.0
        redeem["source_timestamp"] = datetime(2026, 11, 5, 3, 0, 0)
        sync_adaptive_model(self.db, activities=[redeem], quotes={})
        fill = self.db.query(AdaptiveFill).filter_by(transaction_hash="open").one()
        self.assertEqual(fill.settled_result, 1.0)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 115.091 / 272.0, places=5)

    def test_mid_price_sell_does_not_settle(self):
        record_fill(self.db, _buy(tx="open", cid="0xhold"))
        sell = _buy(tx="fade", cid="0xhold")
        sell["side"] = "SELL"
        sell["price"] = 0.55
        sync_adaptive_model(self.db, activities=[sell], quotes={})
        fill = self.db.query(AdaptiveFill).one()
        self.assertIsNone(fill.settled_result)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 0.421)

    def test_snapshots_probability_at_fill_time(self):
        apply_observation(self.db, "nba", 1.0)
        fill = record_fill(self.db, _buy(tx="later"))
        self.assertAlmostEqual(fill.estimated_probability, 115.091 / 272.0, places=5)

    def test_kelly_reads_adaptive_nba_rate(self):
        settings = StrategySettings(
            sizing_mode="kelly",
            kelly_probability_source="manual",
            kelly_fraction=0.25,
            kelly_bankroll_usd=15,
        )
        without_model, without_reason = copy_stake(settings, 0.40)
        self.assertEqual(without_model, 0.0)
        self.assertEqual(without_reason, "KELLY_NO_RATE")
        stake, reason = copy_stake(
            settings,
            0.40,
            market_id="aec-nba-atl-was-2026-11-04",
            db=self.db,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.421, 0.40, 0.25, 15))

    def test_kelly_formula_unchanged(self):
        self.assertAlmostEqual(kelly_stake_usd(0.70, 0.40, 0.25, 15), 1.875)

    def test_sport_from_us_and_intl_slugs(self):
        self.assertEqual(sport_from_slug("aec-nba-atl-was-2026-11-04"), "nba")
        self.assertEqual(sport_from_slug("asc-nfl-chi-sea-2026-11-03-neg-3pt5"), "nfl")
        self.assertEqual(sport_from_slug("nba-atl-was-2026-11-04-total-o225"), "nba")

    def test_invalid_wallet_does_not_seed_break_the_bank(self):
        with self.assertRaises(ValueError):
            seed_wallet_rates(self.db, "not-a-wallet", 55, 48)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 0.421)

    def test_typed_rates_seed_a_new_wallet_without_changing_btb(self):
        other = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        seed_wallet_rates(self.db, other, 55, 48)
        self.assertAlmostEqual(current_probability(self.db, "nba", other), 0.55)
        self.assertAlmostEqual(current_probability(self.db, "nfl", other), 0.48)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 0.421)
        row = (
            self.db.query(AdaptiveSportModel)
            .filter_by(source_wallet=other, sport="nba")
            .one()
        )
        self.assertEqual(row.prior_games, USER_PRIOR_GAMES)

    def test_reseed_does_not_reset_break_the_bank(self):
        apply_observation(self.db, "nba", 1.0)
        seed_wallet_rates(self.db, BREAK_THE_BANK, 99, 99)
        self.assertAlmostEqual(current_probability(self.db, "nba"), 115.091 / 272.0, places=5)

    def test_kelly_reads_that_wallet_rate(self):
        other = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        seed_wallet_rates(self.db, other, 70, 70)
        settings = StrategySettings(
            sizing_mode="kelly",
            kelly_probability_source="manual",
            kelly_fraction=0.25,
            kelly_bankroll_usd=15,
        )
        stake, reason = copy_stake(
            settings,
            0.40,
            market_id="aec-nba-atl-was-2026-11-04",
            db=self.db,
            source_wallet=other,
        )
        self.assertIsNone(reason)
        self.assertAlmostEqual(stake, kelly_stake_usd(0.70, 0.40, 0.25, 15))

    def test_heartbeat_includes_live_and_paper_wallets(self):
        other = "0xcccccccccccccccccccccccccccccccccccccccc"
        seed_wallet_rates(self.db, other, 50, 50)
        self.db.add(TrackedTrader(wallet_address=other, is_active=True))
        self.db.add(PaperAccount(id="singleton", test_wallet=other))
        self.db.commit()
        wallets = _wallets_to_sync(self.db)
        self.assertEqual(set(wallets), {other})  # BreakTheBank is no longer synced by default

    def test_breakthebank_synced_only_when_copied(self):
        self.db.add(PaperAccount(id="singleton", test_wallet=BREAK_THE_BANK))
        self.db.commit()
        self.assertEqual(_wallets_to_sync(self.db), [BREAK_THE_BANK])

    def test_kelly_in_use(self):
        from app.services.adaptive import kelly_in_use
        self.assertFalse(kelly_in_use(None))
        self.assertFalse(kelly_in_use(StrategySettings(sizing_mode="fixed", paper_sizing_mode="fixed")))
        self.assertTrue(kelly_in_use(StrategySettings(sizing_mode="kelly", paper_sizing_mode="fixed")))
        self.assertTrue(kelly_in_use(StrategySettings(sizing_mode="fixed", paper_sizing_mode="kelly",
                                                      paper_automation_paused=False)))
        self.assertFalse(kelly_in_use(StrategySettings(sizing_mode="fixed", paper_sizing_mode="kelly",
                                                       paper_automation_paused=True)))


if __name__ == "__main__":
    unittest.main()
