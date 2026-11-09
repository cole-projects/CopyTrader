import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.adaptive import AdaptiveSportModel  # noqa: F401
from app.models.paper_trading import PaperAccount
from app.models.settings import StrategySettings
from app.services.adaptive import seed_wallet_rates
from app.services.fees import net_exit_value
from app.services.kelly import kelly_stake_usd
from app.services.paper_backtest import clear_paper_source, run_paper_backtest, set_paper_source
from app.services.wallet_activity import (
    fetch_wallet_trades,
    is_copyable_sports_trade,
    is_sports_trade,
    last_fetch_stats,
    normalize_wallet,
    parse_trade_activity,
    select_closed_unique_events,
    settle_resolved_opens,
)


class WalletParseTests(unittest.TestCase):
    def test_normalize_wallet(self):
        self.assertEqual(
            normalize_wallet(" 0x1234567890abcdef1234567890abcdef12345678 "),
            "0x1234567890abcdef1234567890abcdef12345678",
        )
        self.assertIsNone(normalize_wallet("test-trader-001"))

    def test_parse_trade_activity(self):
        parsed = parse_trade_activity(
            {
                "type": "TRADE",
                "side": "BUY",
                "size": 10,
                "price": 0.4,
                "timestamp": 1762320000,
                "title": "Hawks vs Wizards",
                "outcome": "Yes",
                "conditionId": "0xabc",
                "transactionHash": "0xtx",
            },
            "0x1234567890abcdef1234567890abcdef12345678",
        )
        self.assertEqual(parsed["title"], "Hawks vs Wizards")
        self.assertEqual(parsed["side"], "BUY")
        self.assertEqual(parsed["price"], 0.4)

    def test_sports_filter_matches_live_nba_nfl(self):
        self.assertTrue(is_sports_trade({"slug": "nba-nop-mem-2026-11-02", "event_slug": ""}))
        self.assertTrue(is_sports_trade({"slug": "aec-nba-atl-was-2026-11-04", "event_slug": ""}))
        self.assertTrue(is_sports_trade({"slug": "spread", "event_slug": "nfl-kc-buf-2026-11-02"}))
        self.assertFalse(is_sports_trade({"slug": "2026-balance-of-power-r-senate-d-house-444", "event_slug": ""}))
        self.assertFalse(is_sports_trade({"slug": "will-the-fed-increase-interest-rates", "event_slug": ""}))

    def test_copyable_sports_is_nba_nfl_moneyline_or_spread(self):
        self.assertTrue(is_copyable_sports_trade({"slug": "nba-nop-mem-2026-11-02"}))
        self.assertTrue(is_copyable_sports_trade({"slug": "nba-mil-bos-2026-11-04-spread-home-11pt5"}))
        self.assertTrue(is_copyable_sports_trade({"slug": "nfl-chi-sea-2026-11-03"}))
        self.assertTrue(is_copyable_sports_trade({"slug": "aec-nba-atl-was-2026-11-04"}))
        self.assertTrue(is_copyable_sports_trade({"slug": "aec-nba-mil-bos-2026-11-04-spread-home-11pt5"}))
        self.assertTrue(is_copyable_sports_trade({"slug": "asc-nfl-chi-sea-2026-11-03"}))
        self.assertFalse(is_copyable_sports_trade({"slug": "nba-mia-lal-2026-11-02-total-237pt5"}))
        self.assertFalse(is_copyable_sports_trade({"slug": "aec-nba-mia-lal-2026-11-02-total-237pt5"}))
        self.assertFalse(is_copyable_sports_trade({"slug": "will-san-antonio-spurs-win-the-2027-nba-finals"}))
        self.assertFalse(is_copyable_sports_trade({"slug": "will-the-fed-increase-interest-rates"}))

    def test_parse_redeem_is_a_sell(self):
        parsed = parse_trade_activity(
            {
                "type": "REDEEM",
                "size": 100,
                "usdc_size": 0,
                "timestamp": 1762320000,
                "title": "2026 Balance of Power: R Senate, D House",
                "outcome": "Yes",
                "condition_id": "0xabc",
            },
            "0x1234567890abcdef1234567890abcdef12345678",
        )
        self.assertEqual(parsed["side"], "SELL")
        self.assertEqual(parsed["price"], 0.0)
        winner = parse_trade_activity(
            {
                "type": "REDEEM",
                "size": 50,
                "usdc_size": 50,
                "timestamp": 1762320000,
                "title": "House",
                "outcome": "Yes",
                "condition_id": "0xdef",
            },
            "0x1234567890abcdef1234567890abcdef12345678",
        )
        self.assertAlmostEqual(winner["price"], 1.0)

    def test_select_closed_skips_live_and_sell_only(self):
        wallet = "0x1234567890abcdef1234567890abcdef12345678"

        def event(title, cid, side, hour, qty=10, price=0.4, outcome="Yes"):
            return {
                "source_trader_wallet": wallet,
                "international_market_id": cid,
                "outcome": outcome,
                "side": side,
                "quantity": qty,
                "price": price,
                "source_timestamp": datetime(2026, 11, 4, hour, 0, 0),
                "transaction_hash": f"{cid}-{side}-{hour}",
                "slug": cid,
                "title": title,
            }

        events = [
            event("Old", "0xold", "BUY", 1),
            event("Senate", "0xsen", "BUY", 2, qty=20),
            event("Senate", "0xsen", "BUY", 3, qty=30),
            event("Senate", "0xsen", "SELL", 4, qty=50),
            event("Fed", "0xfed", "BUY", 5),
            event("SpaceX", "0xspx", "SELL", 6),
            event("Hawks", "0xhwk", "BUY", 7),
            event("Hawks", "0xhwk", "SELL", 8),
        ]
        selected = select_closed_unique_events(events, limit=50)
        titles = [(row["title"], row["side"]) for row in selected]
        self.assertEqual(
            titles,
            [
                ("Senate", "BUY"),
                ("Senate", "SELL"),
                ("Hawks", "BUY"),
                ("Hawks", "SELL"),
            ],
        )

    def test_resolved_hold_is_treated_as_closed(self):
        wallet = "0x1234567890abcdef1234567890abcdef12345678"
        buy = {
            "source_trader_wallet": wallet,
            "international_market_id": "0xgame",
            "outcome": "Hawks",
            "side": "BUY",
            "quantity": 10,
            "price": 0.54,
            "source_timestamp": datetime(2026, 11, 4, 23, 0, 0),
            "transaction_hash": "buy",
            "slug": "nba-atl-was-2026-11-04",
            "title": "Hawks vs. Wizards",
        }
        quotes = {"0xgame": {"hawks": {"price": 1.0, "closed": True, "outcome": "Hawks"}}}
        with patch("app.services.paper_marks.fetch_quotes", return_value=quotes):
            settled = settle_resolved_opens([buy])
        selected = select_closed_unique_events(settled, limit=50)
        self.assertEqual(len(selected), 2)
        self.assertEqual(selected[0]["side"], "BUY")
        self.assertEqual(selected[1]["side"], "SELL")
        self.assertAlmostEqual(selected[1]["price"], 1.0)

    def test_unresolved_hold_is_not_closed(self):
        buy = {
            "source_trader_wallet": "0x1234567890abcdef1234567890abcdef12345678",
            "international_market_id": "0xlive",
            "outcome": "Jazz",
            "side": "BUY",
            "quantity": 10,
            "price": 0.36,
            "source_timestamp": datetime(2026, 11, 5, 0, 32, 0),
            "transaction_hash": "buy",
            "slug": "nba-uta-nop-2026-11-04",
            "title": "Jazz vs. Pelicans",
        }
        quotes = {"0xlive": {"jazz": {"price": 0.41, "closed": False, "outcome": "Jazz"}}}
        with patch("app.services.paper_marks.fetch_quotes", return_value=quotes):
            settled = settle_resolved_opens([buy])
        self.assertEqual(len(select_closed_unique_events(settled, limit=50)), 0)


class PaperBacktestTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.db.add(
            StrategySettings(
                id="singleton",
                sizing_mode="fixed",
                fixed_stake_usd=5.0,
                max_open_exposure_usd=50.0,
                max_price_difference_cents=5.0,
                max_signal_age_seconds=120,
                paper_fixed_stake_usd=5.0,
                paper_max_open_exposure_usd=50.0,
                backtest_sizing_mode="fixed",
                backtest_fixed_stake_usd=5.0,
                backtest_max_open_exposure_usd=50.0,
                backtest_max_price_difference_cents=5.0,
                backtest_max_signal_age_seconds=120,
            )
        )
        self.db.add(PaperAccount(id="singleton", initial_balance=10000, current_balance=10000))
        self.db.commit()
        self.wallet = "0x1234567890abcdef1234567890abcdef12345678"
        self.match_patch = patch(
            "app.services.paper_backtest.match_us_market",
            return_value=({"slug": "us", "bestAskQuote": {"price": 0.5}}, "Yes"),
        )
        self.px_patch = patch(
            "app.services.paper_backtest.fill_price_in_window",
            side_effect=lambda event, *args, **kwargs: event["price"],
        )
        self.match_patch.start()
        self.px_patch.start()

    def tearDown(self):
        self.match_patch.stop()
        self.px_patch.stop()
        self.db.close()

    def test_clear_paper_source_removes_wallet(self):
        set_paper_source(self.db, self.wallet)
        account = clear_paper_source(self.db)
        self.assertIsNone(account.test_wallet)

    def test_rejects_bad_wallet(self):
        with self.assertRaises(ValueError):
            run_paper_backtest(self.db, "not-a-wallet")

    def test_backtest_does_not_change_monitored_wallet(self):
        self.db.query(PaperAccount).filter_by(id="singleton").one().test_wallet = (
            "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        )
        self.db.commit()
        trades = [
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 20,
                "price": 0.5,
                "source_timestamp": datetime(2026, 11, 4, 20, 0, 0),
                "transaction_hash": "1",
                "slug": "aec-nba-atl-was-2026-11-04",
                "title": "Hawks vs Wizards",
            },
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "SELL",
                "quantity": 20,
                "price": 1.0,
                "source_timestamp": datetime(2026, 11, 5, 1, 0, 0),
                "transaction_hash": "2",
                "slug": "aec-nba-atl-was-2026-11-04",
                "title": "Hawks vs Wizards",
            },
        ]
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            run_paper_backtest(self.db, self.wallet)
        account = self.db.query(PaperAccount).filter_by(id="singleton").one()
        self.assertEqual(account.test_wallet, "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        self.assertEqual(account.total_trades, 0)

    def test_buy_then_sell_records_spent_and_pnl(self):
        trades = [
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 20,
                "price": 0.5,
                "source_timestamp": datetime(2026, 11, 4, 20, 0, 0),
                "transaction_hash": "1",
                "slug": "aec-nba-atl-was-2026-11-04",
                "title": "Hawks vs Wizards",
            },
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "SELL",
                "quantity": 20,
                "price": 1.0,
                "source_timestamp": datetime(2026, 11, 5, 1, 0, 0),
                "transaction_hash": "2",
                "slug": "aec-nba-atl-was-2026-11-04",
                "title": "Hawks vs Wizards",
            },
        ]
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)

        self.assertEqual(result["copied"], 1)
        self.assertEqual(result["closed"], 1)
        self.assertEqual(result["unique_trades"], 1)
        self.assertEqual(result["open_positions"], 0)
        self.assertTrue(result["sports_only"])
        self.assertEqual(result["stake_usd"], 5.0)
        self.assertEqual(result["max_exposure_usd"], 50.0)
        self.assertTrue(result["using_backtest_rules"])
        self.assertFalse(result["using_live_rules"])
        self.assertAlmostEqual(result["trade_log"][0]["spent"], 5.0)
        row = result["trade_log"][0]
        self.assertEqual(row["status"], "closed")
        self.assertAlmostEqual(row["pnl"], net_exit_value(10.0) - 5.0)
        self.assertEqual(row["title"], "Hawks vs Wizards")

    def test_scale_ins_count_as_one_unique_trade(self):
        trades = [
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 20,
                "price": 0.10,
                "source_timestamp": datetime(2026, 11, 4, 20, 0, 0),
                "transaction_hash": "1",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 30,
                "price": 0.20,
                "source_timestamp": datetime(2026, 11, 4, 21, 0, 0),
                "transaction_hash": "2",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "SELL",
                "quantity": 20,
                "price": 0.40,
                "source_timestamp": datetime(2026, 11, 4, 22, 0, 0),
                "transaction_hash": "3",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
        ]
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)

        self.assertEqual(result["copied"], 1)
        self.assertEqual(result["closed"], 1)
        self.assertEqual(result["unique_trades"], 1)
        self.assertEqual(result["skip_reasons"].get("already_open"), 1)
        # $5 @ 0.10 sold at 0.40 → qty 50, gross $20, then 2% taker fee
        self.assertAlmostEqual(result["realized_pnl"], net_exit_value(20.0) - 5.0)
        self.assertEqual(len(result["trade_log"]), 1)
        self.assertAlmostEqual(result["trade_log"][0]["pnl"], net_exit_value(20.0) - 5.0)

    def test_open_positions_are_left_out_of_backtest(self):
        trades = [
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 20,
                "price": 0.10,
                "source_timestamp": datetime(2026, 11, 4, 20, 0, 0),
                "transaction_hash": "1",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
        ]
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)

        self.assertEqual(result["unique_trades"], 0)
        self.assertEqual(result["closed"], 0)
        self.assertEqual(result["open_positions"], 0)
        self.assertEqual(result["skip_reasons"].get("still_open"), 1)
        self.assertEqual(result["empty_reason"], "no_closed_sports")

    def test_redeem_close_is_included(self):
        trades = [
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "BUY",
                "quantity": 20,
                "price": 0.10,
                "source_timestamp": datetime(2026, 11, 4, 20, 0, 0),
                "transaction_hash": "1",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
            {
                "source_trader_wallet": self.wallet,
                "international_market_id": "0xabc",
                "outcome": "Yes",
                "side": "SELL",
                "quantity": 20,
                "price": 0.0,
                "source_timestamp": datetime(2026, 11, 5, 1, 0, 0),
                "transaction_hash": "2",
                "slug": "senate",
                "title": "2026 Balance of Power: R Senate, D House",
            },
        ]
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)

        self.assertEqual(result["closed"], 1)
        self.assertEqual(result["open_positions"], 0)
        self.assertAlmostEqual(result["realized_pnl"], -5.0)
        self.assertAlmostEqual(result["trade_log"][0]["pnl"], -5.0)
        self.assertAlmostEqual(result["trade_log"][0]["exit_price"], 0.0)

    def _closed_game(self, i, buy_at, sell_at):
        cid = f"0x{i:040x}"
        buy = {
            "source_trader_wallet": self.wallet,
            "international_market_id": cid,
            "outcome": "Yes",
            "side": "BUY",
            "quantity": 10,
            "price": 0.5,
            "source_timestamp": buy_at,
            "transaction_hash": f"b{i}",
            "slug": f"nba-game-{i}",
            "title": f"Game {i}",
        }
        sell = {
            **buy,
            "side": "SELL",
            "price": 1.0,
            "source_timestamp": sell_at,
            "transaction_hash": f"s{i}",
        }
        return buy, sell

    def test_exposure_skips_overlapping_opens(self):
        settings = self.db.query(StrategySettings).one()
        settings.fixed_stake_usd = 5.0
        settings.max_open_exposure_usd = 10.0
        settings.paper_fixed_stake_usd = 5.0
        settings.paper_max_open_exposure_usd = 10.0
        settings.backtest_fixed_stake_usd = 5.0
        settings.backtest_max_open_exposure_usd = 10.0
        self.db.commit()
        trades = []
        for i in range(8):
            buy, sell = self._closed_game(
                i, datetime(2026, 10, 1, i, 0, 0), datetime(2026, 10, 2, i, 0, 0)
            )
            trades.extend([buy, sell])
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)
        # $5 stake / $10 cap → 2 open at a time. All 8 buys land before any sell.
        self.assertEqual(result["candidates"], 8)
        self.assertEqual(result["copied"], 2)
        self.assertEqual(result["closed"], 2)
        self.assertEqual(result["unique_trades"], 2)
        self.assertEqual(result["skip_reasons"].get("max_exposure"), 6)

    def test_exposure_allows_sequential_trades(self):
        settings = self.db.query(StrategySettings).one()
        settings.fixed_stake_usd = 5.0
        settings.max_open_exposure_usd = 10.0
        settings.paper_fixed_stake_usd = 5.0
        settings.paper_max_open_exposure_usd = 10.0
        settings.backtest_fixed_stake_usd = 5.0
        settings.backtest_max_open_exposure_usd = 10.0
        self.db.commit()
        trades = []
        for i in range(8):
            buy, sell = self._closed_game(
                i,
                datetime(2026, 10, 1, i, 0, 0),
                datetime(2026, 10, 1, i, 30, 0),
            )
            trades.extend([buy, sell])
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)
        self.assertEqual(result["candidates"], 8)
        self.assertEqual(result["copied"], 8)
        self.assertEqual(result["closed"], 8)
        self.assertNotIn("max_exposure", result["skip_reasons"] or {})

    def test_backtest_skips_when_us_market_missing(self):
        self.match_patch.stop()
        with patch("app.services.paper_backtest.match_us_market", return_value=None), patch(
            "app.services.paper_backtest.us_market_exists", return_value=False
        ):
            trades = list(self._closed_game(0, datetime(2026, 10, 1, 0, 0, 0), datetime(2026, 10, 1, 2, 0, 0)))
            with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
                result = run_paper_backtest(self.db, self.wallet)
        self.assertEqual(result["copied"], 0)
        self.assertEqual(result["skip_reasons"].get("no_market_match"), 1)
        self.match_patch.start()

    def test_backtest_skips_price_timeout(self):
        self.px_patch.stop()
        with patch("app.services.paper_backtest.fill_price_in_window", return_value=None):
            trades = list(self._closed_game(0, datetime(2026, 10, 1, 0, 0, 0), datetime(2026, 10, 1, 2, 0, 0)))
            with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
                result = run_paper_backtest(self.db, self.wallet)
        self.assertEqual(result["copied"], 0)
        self.assertEqual(result["skip_reasons"].get("price_timeout"), 1)
        self.px_patch.start()

    def test_backtest_uses_backtest_stake_not_live_or_paper(self):
        settings = self.db.query(StrategySettings).one()
        settings.fixed_stake_usd = 7.0
        settings.max_open_exposure_usd = 50.0
        settings.paper_fixed_stake_usd = 99.0
        settings.backtest_fixed_stake_usd = 4.0
        settings.backtest_max_open_exposure_usd = 40.0
        self.db.commit()
        trades = list(self._closed_game(0, datetime(2026, 10, 1, 0, 0, 0), datetime(2026, 10, 1, 2, 0, 0)))
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades):
            result = run_paper_backtest(self.db, self.wallet)
        self.assertEqual(result["stake_usd"], 4.0)
        self.assertEqual(result["max_exposure_usd"], 40.0)
        self.assertTrue(result["using_backtest_rules"])
        self.assertFalse(result["using_live_rules"])
        self.assertAlmostEqual(result["trade_log"][0]["spent"], 4.0)

    def test_backtest_kelly_sizes_off_the_window_ask_from_the_backtest_book(self):
        settings = self.db.query(StrategySettings).one()
        settings.sizing_mode = "kelly"
        settings.kelly_bankroll_usd = 15
        settings.kelly_fraction = 0.25
        settings.paper_sizing_mode = "kelly"
        settings.paper_kelly_bankroll_usd = 400
        settings.paper_kelly_fraction = 0.25
        settings.backtest_sizing_mode = "kelly"
        settings.backtest_kelly_bankroll_usd = 200
        settings.backtest_kelly_fraction = 0.25
        settings.backtest_kelly_probability_source = "manual"
        settings.backtest_kelly_one_bet_per_game = True
        settings.backtest_max_open_exposure_usd = 1000
        self.db.commit()
        seed_wallet_rates(self.db, self.wallet, 70, 70)
        self.px_patch.stop()
        trades = list(self._closed_game(0, datetime(2026, 10, 1, 0, 0, 0), datetime(2026, 10, 1, 2, 0, 0)))
        trades[0]["price"] = 0.40
        trades[0]["slug"] = "nba-atl-was-2026-11-04"
        with patch("app.services.paper_backtest.fetch_wallet_trades", return_value=trades), patch(
            "app.services.paper_backtest.fill_price_in_window", return_value=0.42
        ):
            result = run_paper_backtest(self.db, self.wallet)
        expected = kelly_stake_usd(0.70, 0.42, 0.25, 200)
        self.assertEqual(result["copied"], 1)
        self.assertAlmostEqual(result["trade_log"][0]["spent"], expected)
        self.assertAlmostEqual(result["stake_usd"], expected)
        self.assertEqual(result["sizing_mode"], "kelly")
        self.assertNotAlmostEqual(result["stake_usd"], kelly_stake_usd(0.70, 0.42, 0.25, 15))
        self.assertNotAlmostEqual(result["stake_usd"], kelly_stake_usd(0.70, 0.42, 0.25, 400))
        self.px_patch.start()


class FillWindowTests(unittest.TestCase):
    def event(self, price=0.54, hour=0):
        return {
            "international_market_id": "0xabc",
            "outcome": "Hawks",
            "price": price,
            "source_timestamp": datetime(2026, 11, 4, 20, hour, 0),
        }

    def test_takes_open_print_within_five_cents(self):
        from app.services.paper_backtest import fill_price_in_window

        start = int(datetime(2026, 11, 4, 20, 0, 0, tzinfo=__import__("datetime").timezone.utc).timestamp())
        history = [{"t": start - 5, "p": 0.56}, {"t": start + 10, "p": 0.70}]
        with patch("app.services.paper_backtest.match_us_market", return_value=None), patch(
            "app.services.paper_backtest._token_for_outcome", return_value="tok"
        ), patch("app.services.paper_backtest._price_history", return_value=history):
            self.assertAlmostEqual(fill_price_in_window(self.event(), 5, 120), 0.56)

    def test_waits_then_fills_when_price_comes_back(self):
        from app.services.paper_backtest import fill_price_in_window

        start = int(datetime(2026, 11, 4, 20, 0, 0, tzinfo=__import__("datetime").timezone.utc).timestamp())
        history = [{"t": start, "p": 0.70}, {"t": start + 40, "p": 0.57}]
        with patch("app.services.paper_backtest.match_us_market", return_value=None), patch(
            "app.services.paper_backtest._token_for_outcome", return_value="tok"
        ), patch("app.services.paper_backtest._price_history", return_value=history):
            self.assertAlmostEqual(fill_price_in_window(self.event(), 5, 120), 0.57)

    def test_timeouts_if_never_within_five_cents(self):
        from app.services.paper_backtest import fill_price_in_window

        start = int(datetime(2026, 11, 4, 20, 0, 0, tzinfo=__import__("datetime").timezone.utc).timestamp())
        history = [{"t": start, "p": 0.80}, {"t": start + 90, "p": 0.75}]
        with patch("app.services.paper_backtest.match_us_market", return_value=None), patch(
            "app.services.paper_backtest._token_for_outcome", return_value="tok"
        ), patch("app.services.paper_backtest._price_history", return_value=history):
            self.assertIsNone(fill_price_in_window(self.event(), 5, 120))

    def test_uses_us_token_not_international_condition_id(self):
        from app.services.paper_backtest import _us_token_for_outcome, fill_price_in_window

        us_market = {
            "slug": "aec-nba-atl-was-2026-11-04",
            "tokens": [{"outcome": "Yes", "token_id": "us-yes-token"}],
            "bestAskQuote": {"price": 0.56},
        }
        self.assertEqual(_us_token_for_outcome(us_market, "Yes"), "us-yes-token")
        start = int(datetime(2026, 11, 4, 20, 0, 0, tzinfo=__import__("datetime").timezone.utc).timestamp())
        history = [{"t": start - 5, "p": 0.55}]
        with patch("app.services.paper_backtest._price_history", return_value=history) as history_fn:
            price = fill_price_in_window(
                self.event(),
                5,
                120,
                us_match=(us_market, "Yes"),
            )
        self.assertAlmostEqual(price, 0.55)
        history_fn.assert_called()
        self.assertEqual(history_fn.call_args[0][0], "us-yes-token")


class UsClobFallbackTests(unittest.TestCase):
    def _response(self, status, history=None):
        class _Resp:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        return _Resp(status, {"history": history or []})

    def test_us_404_fails_without_international_fallback(self):
        from app.services.paper_backtest import UsClobUnavailable, _CLOB, _US_CLOB, _price_history

        called = []

        def fake_get(url, **kwargs):
            called.append(url)
            return self._response(404)

        with patch("app.services.paper_backtest.httpx.get", side_effect=fake_get):
            with self.assertLogs("app.services.paper_backtest", level="ERROR") as logs:
                with self.assertRaises(UsClobUnavailable) as ctx:
                    _price_history("tok", 1, 2, allow_international_clob_fallback=False)
        self.assertEqual(len(called), 1)
        self.assertIn(_US_CLOB, called[0])
        self.assertNotIn(_CLOB, called[0])
        message = str(ctx.exception)
        self.assertIn(_US_CLOB, message)
        self.assertIn(_CLOB, message)
        logged = "\n".join(logs.output)
        self.assertIn(_US_CLOB, logged)
        self.assertIn(_CLOB, logged)

    def test_flag_allows_international_fallback_with_loud_log(self):
        from app.services.paper_backtest import _CLOB, _US_CLOB, _price_history

        called = []
        intl_row = {"t": 10, "p": 0.55}

        def fake_get(url, **kwargs):
            called.append(url)
            if _US_CLOB in url:
                return self._response(404)
            return self._response(200, [intl_row])

        with patch("app.services.paper_backtest.httpx.get", side_effect=fake_get):
            with self.assertLogs("app.services.paper_backtest", level="WARNING") as logs:
                history = _price_history("tok", 1, 2, allow_international_clob_fallback=True)
        self.assertEqual(history, [intl_row])
        self.assertTrue(any(_US_CLOB in url for url in called))
        self.assertTrue(any(_CLOB in url for url in called))
        logged = "\n".join(logs.output)
        self.assertIn(_US_CLOB, logged)
        self.assertIn(_CLOB, logged)
        self.assertIn("allow_international_clob_fallback", logged)


class FetchClosedUniqueTests(unittest.TestCase):
    def _trade(self, n, side, ts, closed_game=True):
        cid = f"0x{n:040x}"
        return {
            "type": "TRADE",
            "side": side,
            "size": 10,
            "price": 0.4 if side == "BUY" else (1.0 if closed_game else 0.5),
            "timestamp": ts,
            "title": f"Game {n}",
            "outcome": "Hawks",
            "condition_id": cid,
            "slug": f"nba-atl-was-2026-11-{n:02d}",
            "transaction_hash": f"{cid}-{side}",
        }

    def test_fetch_keeps_paging_until_fifty_closed(self):
        open_page = {
            "data": [self._trade(i, "BUY", 1_700_000_000 + i) for i in range(40)],
            "pagination": {"has_more": True, "next_cursor": "page2"},
        }
        closed_page = {
            "data": [],
            "pagination": {"has_more": False, "next_cursor": None},
        }
        for i in range(40, 90):
            closed_page["data"].append(self._trade(i, "BUY", 1_700_000_100 + i))
            closed_page["data"].append(self._trade(i, "SELL", 1_700_000_200 + i))

        pages = [open_page, closed_page]

        def fake_get(url, params=None, headers=None, timeout=None):
            class Resp:
                def raise_for_status(self):
                    return None

                def json(self):
                    if params and params.get("cursor") == "page2":
                        return pages[1]
                    return pages[0]

            return Resp()

        quotes = {
            f"0x{i:040x}": {"hawks": {"price": 0.5, "closed": False, "outcome": "Hawks"}}
            for i in range(40)
        }
        with patch("httpx.get", side_effect=fake_get), patch(
            "app.services.paper_marks.fetch_quotes", return_value=quotes
        ):
            selected = fetch_wallet_trades(
                "0x1234567890abcdef1234567890abcdef12345678", limit=50
            )
        unique = len({(row["international_market_id"], row["outcome"]) for row in selected if row["side"] == "BUY"})
        self.assertEqual(unique, 50)
        self.assertGreaterEqual(last_fetch_stats["pages"], 2)


if __name__ == "__main__":
    unittest.main()
