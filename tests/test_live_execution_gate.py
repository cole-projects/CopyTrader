import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "worker"))

from app.config import read_execution_mode
from executor import LiveExecutor
from matcher import choose_exact_slug, exact_identity_slugs, is_tradable
from pricing import build_live_order


class LiveGateTests(unittest.TestCase):
    def test_current_env_does_not_arm_live_orders(self):
        mode = read_execution_mode()
        self.assertFalse(mode.allows_live_orders)

    def test_live_executor_returns_before_any_order_while_disarmed(self):
        result = LiveExecutor(db=None).execute_signal(
            source_trader_wallet="0xabc",
            international_market_id="condition",
            outcome="Yes",
            us_market_id="some-market",
            side="BUY",
            source_price=0.4,
        )
        self.assertIsNone(result)

    def test_similar_title_is_not_a_match(self):
        markets = [
            {
                "slug": "other-year",
                "question": "Will SpaceX have the highest IPO Market Cap 2027?",
            }
        ]
        slugs = exact_identity_slugs(
            markets,
            "Will SpaceX have the highest IPO Market Cap 2026?",
        )
        self.assertEqual(slugs, [])

    def test_exact_title_must_be_unique(self):
        title = "Will SpaceX have the highest IPO Market Cap 2026?"
        markets = [
            {"slug": "spacex-a", "question": title},
            {"slug": "spacex-b", "question": title},
            {"slug": "nearby", "title": "Will SpaceX IPO first?"},
        ]
        self.assertIsNone(choose_exact_slug(exact_identity_slugs(markets, title)))

    def test_one_exact_question_is_accepted(self):
        title = "Will SpaceX have the highest IPO Market Cap 2026?"
        markets = [
            {"slug": "spacex-us", "question": title},
            {"slug": "hockey", "question": "Who will win the hockey game?"},
        ]
        self.assertEqual(choose_exact_slug(exact_identity_slugs(markets, title)), "spacex-us")

    def test_closed_market_is_not_tradable(self):
        self.assertFalse(is_tradable({"question": "Same", "active": True, "closed": True, "status": "MARKET_STATUS_OPEN"}))

    def test_yes_buy_limit_stays_inside_two_cents(self):
        order = build_live_order(
            market_slug="spacex-us",
            outcome="yes",
            side="BUY",
            source_price=0.40,
            tolerance=0.02,
            tick=0.01,
            stake_usd=3,
            minimum_qty=0.01,
        )
        self.assertEqual(order["intent"], "ORDER_INTENT_BUY_LONG")
        self.assertEqual(order["price"]["value"], "0.4200")
        self.assertEqual(order["tif"], "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL")
        self.assertLessEqual(order["quantity"] * 0.42, 3.001)

    def test_no_buy_uses_the_complementary_yes_price(self):
        order = build_live_order(
            market_slug="spacex-us",
            outcome="no",
            side="BUY",
            source_price=0.40,
            tolerance=0.02,
            tick=0.01,
            stake_usd=3,
            minimum_qty=0.01,
        )
        self.assertEqual(order["intent"], "ORDER_INTENT_BUY_SHORT")
        self.assertEqual(order["price"]["value"], "0.5800")
        self.assertNotIn("secret", order)


if __name__ == "__main__":
    unittest.main()
