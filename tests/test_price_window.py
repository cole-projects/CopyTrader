import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.price_window import (
    buy_quote_from_match,
    price_too_expensive,
    signal_age_seconds,
    us_quote_from_market,
)


class PriceWindowTests(unittest.TestCase):
    def test_five_cents_allows_his_fill_or_better(self):
        self.assertFalse(price_too_expensive("BUY", 0.54, 0.54, 5))
        self.assertFalse(price_too_expensive("BUY", 0.54, 0.59, 5))
        self.assertTrue(price_too_expensive("BUY", 0.54, 0.60, 5))
        self.assertFalse(price_too_expensive("BUY", 0.54, 0.40, 5))

    def test_age_is_from_his_buy(self):
        bought = datetime(2026, 11, 5, 14, 0, 0)
        now = bought + timedelta(seconds=120)
        self.assertEqual(signal_age_seconds(bought, now=now), 120)
        self.assertGreater(signal_age_seconds(bought, now=now + timedelta(seconds=1)), 120)

    def test_us_quote_prefers_explicit_price(self):
        self.assertEqual(us_quote_from_market({"us_price": 0.56}), 0.56)
        self.assertEqual(us_quote_from_market({"bestAskQuote": {"price": 0.41}}), 0.41)
        self.assertIsNone(us_quote_from_market({}))

    def test_buy_quote_uses_yes_ask_and_no_as_one_minus_bid(self):
        market = {
            "bestBidQuote": {"value": "0.40"},
            "bestAskQuote": {"value": "0.42"},
        }
        self.assertEqual(buy_quote_from_match((market, "Yes")), 0.42)
        self.assertAlmostEqual(buy_quote_from_match((market, "No")), 0.60)
        self.assertIsNone(buy_quote_from_match(({"slug": "us"}, "Yes")))


if __name__ == "__main__":
    unittest.main()
