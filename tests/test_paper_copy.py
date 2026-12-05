import sys
import unittest
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.paper_trading import PaperAccount, PaperOrder, PaperPosition
from app.models.settings import StrategySettings
from app.services.adaptive import seed_wallet_rates
from app.services.fees import net_exit_value
from app.services.kelly import kelly_stake_usd
from app.services.paper_copy import copy_new_paper_trades


class PaperCopyTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.wallet = "0x1234567890abcdef1234567890abcdef12345678"
        self.db.add(
            StrategySettings(
                id="singleton",
                paper_fixed_stake_usd=5.0,
                paper_max_open_exposure_usd=25.0,
                paper_sizing_mode="fixed",
                paper_automation_paused=False,
            )
        )
        self.db.add(
            PaperAccount(
                id="singleton",
                test_wallet=self.wallet,
                initial_balance=1000,
                current_balance=1000,
            )
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def ok_match(self):
        def _match(event):
            return {"slug": "us", "us_price": event["price"]}, "Yes"
        return _match

    def event(self, side="BUY", title="Hawks vs. Wizards", outcome="Hawks", cid="0xgame", slug="nba-atl-was-2026-11-04", price=0.54):
        return {
            "source_trader_wallet": self.wallet,
            "international_market_id": cid,
            "outcome": outcome,
            "side": side,
            "quantity": 10,
            "price": price,
            "source_timestamp": datetime.utcnow(),
            "transaction_hash": f"{cid}-{side}",
            "slug": slug,
            "title": title,
        }

    def test_copy_limits_keep_paper_and_live_stakes_apart(self):
        strategy = self.db.query(StrategySettings).one()
        strategy.fixed_stake_usd = 3.0
        strategy.max_open_exposure_usd = 15.0
        strategy.paper_fixed_stake_usd = 10.0
        strategy.paper_max_open_exposure_usd = 25.0
        strategy.backtest_fixed_stake_usd = 8.0
        strategy.backtest_max_open_exposure_usd = 80.0
        live_stake, live_exp, _, _ = strategy.copy_limits(live=True)
        paper_stake, paper_exp, _, _ = strategy.copy_limits(live=False)
        backtest_stake, backtest_exp, _, _ = strategy.copy_limits(book="backtest")
        self.assertEqual(live_stake, 3.0)
        self.assertEqual(live_exp, 15.0)
        self.assertEqual(paper_stake, 10.0)
        self.assertEqual(paper_exp, 25.0)
        self.assertEqual(backtest_stake, 8.0)
        self.assertEqual(backtest_exp, 80.0)

    def test_paused_does_not_copy(self):
        self.db.query(StrategySettings).one().paper_automation_paused = True
        self.db.commit()
        result = copy_new_paper_trades(self.db, events=[self.event()], match=lambda e: ({}, "Yes"), force=True)
        self.assertEqual(result["reason"], "paused")
        self.assertEqual(self.db.query(PaperPosition).count(), 0)

    def test_copyable_sports_buy_uses_simulated_cash(self):
        result = copy_new_paper_trades(
            self.db,
            events=[self.event()],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["copied"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertEqual(pos.status, "OPEN")
        self.assertEqual(pos.outcome, "Hawks")
        self.assertAlmostEqual(pos.entry_cost, 5.0)
        account = self.db.query(PaperAccount).one()
        self.assertAlmostEqual(account.current_balance, 995.0)
        self.assertEqual(account.total_trades, 1)

    def test_scale_in_does_not_open_second_lot(self):
        copy_new_paper_trades(
            self.db,
            events=[self.event(), self.event()],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(self.db.query(PaperPosition).filter_by(status="OPEN").count(), 1)

    def test_politics_is_not_copied(self):
        event = self.event(title="Fed hike", outcome="Yes", cid="0xfed", slug="will-the-fed-increase")
        result = copy_new_paper_trades(
            self.db,
            events=[event],
            match=lambda e: ({"slug": "us"}, "Yes"),
            force=True,
        )
        self.assertEqual(result["copied"], 0)
        self.assertEqual(self.db.query(PaperPosition).count(), 0)

    def test_paper_stake_is_used_even_if_live_is_armed(self):
        live = self.db.query(StrategySettings).one()
        live.fixed_stake_usd = 3.0
        live.max_open_exposure_usd = 15.0
        live.paper_fixed_stake_usd = 10.0
        live.paper_max_open_exposure_usd = 1000.0
        self.db.commit()
        result = copy_new_paper_trades(
            self.db,
            events=[self.event()],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["copied"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertAlmostEqual(pos.entry_cost, 10.0)
        account = self.db.query(PaperAccount).one()
        self.assertAlmostEqual(account.current_balance, 990.0)

    def test_sell_closes_simulated_lot(self):
        copy_new_paper_trades(
            self.db,
            events=[self.event(side="BUY")],
            match=self.ok_match(),
            force=True,
        )
        result = copy_new_paper_trades(
            self.db,
            events=[self.event(side="SELL", price=1.0)],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["closed"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertEqual(pos.status, "CLOSED")
        account = self.db.query(PaperAccount).one()
        gross = (pos.quantity or 0) * 1.0
        expected_exit = net_exit_value(gross)
        expected_pnl = expected_exit - (pos.entry_cost or 0)
        self.assertAlmostEqual(pos.current_value, expected_exit)
        self.assertAlmostEqual(account.realized_pnl, expected_pnl)
        self.assertAlmostEqual(account.current_balance, 1000 - (pos.entry_cost or 0) + expected_exit)

    def test_sell_is_held_when_paper_copy_sells_is_off(self):
        settings = self.db.query(StrategySettings).one()
        settings.paper_copy_source_exits = False
        self.db.commit()
        copy_new_paper_trades(self.db, events=[self.event(side="BUY")], match=self.ok_match(), force=True)
        result = copy_new_paper_trades(
            self.db, events=[self.event(side="SELL", price=1.0)], match=self.ok_match(), force=True
        )
        self.assertEqual(result["closed"], 0)
        self.assertEqual(self.db.query(PaperPosition).one().status, "OPEN")

    def test_paper_copy_sells_defaults_on(self):
        self.assertTrue(self.db.query(StrategySettings).one().paper_copy_source_exits)

    def test_waits_for_us_price_to_return_within_tolerance(self):
        settings = self.db.query(StrategySettings).one()
        settings.paper_max_price_difference_cents = 5.0
        settings.paper_max_signal_age_seconds = 120
        self.db.commit()
        quotes = {"us_price": 0.70}
        first = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.54)],
            match=lambda e: (quotes, "Yes"),
            force=True,
        )
        self.assertEqual(first["copied"], 0)
        self.assertEqual(self.db.query(PaperPosition).count(), 0)
        waiting = self.db.query(PaperOrder).filter_by(status="WAITING_FOR_PRICE").one()
        self.assertAlmostEqual(waiting.limit_price, 0.54)

        quotes["us_price"] = 0.56
        second = copy_new_paper_trades(self.db, events=[], match=lambda e: (quotes, "Yes"), force=True)
        self.assertEqual(second["copied"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertAlmostEqual(pos.entry_price, 0.56)
        self.assertEqual(
            self.db.query(PaperOrder).filter_by(status="WAITING_FOR_PRICE").count(), 0
        )

    def test_price_wait_expires_after_max_age(self):
        settings = self.db.query(StrategySettings).one()
        settings.paper_max_price_difference_cents = 5.0
        settings.paper_max_signal_age_seconds = 120
        self.db.commit()
        event = self.event(price=0.54)
        event["source_timestamp"] = datetime.utcnow()
        copy_new_paper_trades(
            self.db,
            events=[event],
            match=lambda e: ({"us_price": 0.80}, "Yes"),
            force=True,
        )
        waiting = self.db.query(PaperOrder).filter_by(status="WAITING_FOR_PRICE").one()
        waiting.submitted_at = datetime.utcnow().replace(year=2020)
        self.db.commit()
        result = copy_new_paper_trades(
            self.db,
            events=[],
            match=lambda e: ({"us_price": 0.54}, "Yes"),
            force=True,
        )
        self.assertEqual(result["copied"], 0)
        self.assertEqual(self.db.query(PaperOrder).filter_by(status="EXPIRED").count(), 1)
        self.assertEqual(self.db.query(PaperPosition).count(), 0)

    def test_missing_us_quote_waits_instead_of_filling_at_source(self):
        result = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.54)],
            match=lambda e: ({"slug": "us"}, "Yes"),
            force=True,
        )
        self.assertEqual(result["copied"], 0)
        self.assertEqual(self.db.query(PaperPosition).count(), 0)
        self.assertEqual(self.db.query(PaperOrder).filter_by(status="WAITING_FOR_PRICE").count(), 1)

    def _enable_paper_kelly(self, bankroll=200.0, nba=70, nfl=70):
        settings = self.db.query(StrategySettings).one()
        settings.paper_sizing_mode = "kelly"
        settings.paper_kelly_fraction = 0.25
        settings.paper_kelly_bankroll_usd = bankroll
        settings.paper_kelly_probability_source = "manual"
        settings.paper_kelly_one_bet_per_game = True
        settings.paper_max_open_exposure_usd = 1000.0
        settings.kelly_bankroll_usd = 15.0
        settings.sizing_mode = "kelly"
        self.db.commit()
        seed_wallet_rates(self.db, self.wallet, nba, nfl)

    def test_paper_kelly_sizes_from_the_paper_bankroll(self):
        self._enable_paper_kelly()
        result = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.40)],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["copied"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertAlmostEqual(pos.entry_cost, kelly_stake_usd(0.70, 0.40, 0.25, 200))
        self.assertNotAlmostEqual(pos.entry_cost, kelly_stake_usd(0.70, 0.40, 0.25, 15))

    def test_paper_kelly_skips_when_the_rate_is_below_the_ask(self):
        self._enable_paper_kelly(nba=30, nfl=30)
        result = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.40)],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["copied"], 0)
        self.assertEqual(self.db.query(PaperPosition).count(), 0)

    def test_paper_kelly_takes_one_bet_per_game(self):
        self._enable_paper_kelly()
        spread = self.event(
            cid="0xspread",
            outcome="Hawks -3.5",
            slug="nba-atl-was-2026-11-04-spread",
            price=0.40,
        )
        result = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.40), spread],
            match=self.ok_match(),
            force=True,
        )
        self.assertEqual(result["copied"], 1)
        self.assertEqual(self.db.query(PaperPosition).filter_by(status="OPEN").count(), 1)

    def test_paper_kelly_sizes_off_the_ask_after_the_price_returns(self):
        self._enable_paper_kelly()
        settings = self.db.query(StrategySettings).one()
        settings.paper_max_price_difference_cents = 5.0
        self.db.commit()
        quotes = {"us_price": 0.70}
        first = copy_new_paper_trades(
            self.db,
            events=[self.event(price=0.40)],
            match=lambda e: (quotes, "Yes"),
            force=True,
        )
        self.assertEqual(first["copied"], 0)
        quotes["us_price"] = 0.42
        second = copy_new_paper_trades(self.db, events=[], match=lambda e: (quotes, "Yes"), force=True)
        self.assertEqual(second["copied"], 1)
        pos = self.db.query(PaperPosition).one()
        self.assertAlmostEqual(pos.entry_price, 0.42)
        self.assertAlmostEqual(pos.entry_cost, kelly_stake_usd(0.70, 0.42, 0.25, 200))


if __name__ == "__main__":
    unittest.main()
