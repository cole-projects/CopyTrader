import asyncio
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.adapters.polymarket_us import PolymarketUSError
from app.database import Base
from app.models.order import Fill, Position
from app.routers.account_actions import close_all_positions
from app.routers.positions import close_position
from app.services.position_closer import (
    close_positions,
    exit_price_from_resolution,
    held_no_outcome,
    is_exit_trade,
    outcome_exit_price,
    reconcile_settled_live_positions,
)


def fill(shares, yes_price):
    return {"type": "EXECUTION_TYPE_FILL", "lastShares": str(shares), "lastPx": {"value": str(yes_price), "currency": "USD"}}


class FakeClient:
    def __init__(
        self,
        close_response=None,
        close_error=None,
        remaining=0.0,
        activities=None,
    ):
        self.close_response = close_response or {"id": "ex-1", "executions": []}
        self.close_error = close_error
        self.remaining = remaining
        self.closed = []
        self.activities = activities or []

    def close_position(self, slug):
        self.closed.append(slug)
        if self.close_error:
            raise self.close_error
        return self.close_response

    def get_positions(self, slug=None, cursor=None):
        if not self.remaining:
            return {"positions": {}}
        return {"positions": {slug: {"netPositionDecimal": str(self.remaining)}}}

    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        return {"activities": self.activities, "eof": True}


class PerMarketClient(FakeClient):
    """Account feed is empty; only asking for one market returns its history."""

    def __init__(self, by_slug):
        super().__init__()
        self.by_slug = by_slug
        self.slugs_asked = []

    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        if market_slug is None:
            return {"activities": [], "eof": True}
        self.slugs_asked.append(market_slug)
        rows = [
            a for a in self.by_slug.get(market_slug, [])
            if types is None or a.get("type") == types
        ]
        return {"activities": rows, "eof": True}


class ClosePositionTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__, Fill.__table__])
        self.db = sessionmaker(bind=engine)()

    def add(self, pid, live, outcome="Yes", qty=10.0, entry=0.40, slug="m1"):
        p = Position(
            id=pid,
            source_trader_wallet="0xabc",
            us_market_id=slug,
            outcome=outcome,
            side="BUY",
            quantity_held=qty,
            entry_price=entry,
            current_price=entry,
            entry_cost_usd=qty * entry,
            current_value_usd=qty * entry,
            status="OPEN",
            is_live=live,
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_paper_position_closes_without_calling_polymarket(self):
        p = self.add("paper", live=False)
        client = FakeClient()
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "closed")
        self.assertEqual(p.status, "CLOSED")
        self.assertEqual(client.closed, [])

    def test_live_position_closes_only_after_polymarket_sells_it(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-1", "executions": [fill(10, 0.45)]}, remaining=0)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(client.closed, ["m1"])
        self.assertEqual(results[0]["status"], "closed")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.45)
        from app.services.fees import net_exit_value

        self.assertAlmostEqual(p.pnl_usd, net_exit_value(10 * 0.45) - 4.0)

    def test_live_no_position_uses_complementary_price(self):
        p = self.add("live-no", live=True, outcome="No")
        client = FakeClient({"id": "ex-2", "executions": [fill(10, 0.30)]}, remaining=0)
        close_positions(self.db, [p], client=client)
        self.assertAlmostEqual(p.current_price, 0.70)

    def test_rejected_close_leaves_position_open(self):
        p = self.add("live", live=True)
        client = FakeClient(close_error=PolymarketUSError("market closed", 400))
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "failed")
        self.assertEqual(p.status, "OPEN")

    def test_unfilled_close_leaves_position_open(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-3", "executions": []}, remaining=10)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "failed")
        self.assertEqual(p.status, "OPEN")

    def test_partial_close_keeps_the_rest_open(self):
        p = self.add("live", live=True)
        client = FakeClient({"id": "ex-4", "executions": [fill(4, 0.45)]}, remaining=6)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "partial")
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.quantity_held, 6.0)

    def test_old_settlement_is_found_by_asking_for_that_market(self):
        # Regression (LAR -16.5): the settlement was older than the latest 50 account rows.
        p = self.add("lar", live=True, qty=10, entry=0.45, slug="old")
        p.current_price = 0.45  # never marked up
        self.db.commit()
        resolution = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "old",
                "beforePosition": {"netPositionDecimal": "10", "cashValue": {"value": "10", "currency": "USD"}},
                "afterPosition": {"netPositionDecimal": "0", "realized": {"value": "5.5", "currency": "USD"}},
            },
        }
        client = PerMarketClient({"old": [resolution]})
        results = reconcile_settled_live_positions(self.db, {}, client=client)
        self.assertEqual(results[0]["status"], "closed (settled)")
        self.assertAlmostEqual(p.current_price, 1.0)
        self.assertAlmostEqual(p.pnl_usd, 10 - 4.5)
        self.assertIn("old", client.slugs_asked)

    def test_losing_settlement_found_per_market_books_zero(self):
        # Regression (CIN -8.5): a loss was booked at the last mark instead of $0.
        p = self.add("cin", live=True, qty=10, entry=0.40, slug="lost")
        p.current_price = 0.31
        self.db.commit()
        resolution = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "lost",
                "beforePosition": {"netPositionDecimal": "10", "cashValue": {"value": "0", "currency": "USD"}},
                "afterPosition": {"netPositionDecimal": "0", "realized": {"value": "-4", "currency": "USD"}},
            },
        }
        reconcile_settled_live_positions(self.db, {}, client=PerMarketClient({"lost": [resolution]}))
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.0)
        self.assertAlmostEqual(p.pnl_usd, -4.0)

    def test_full_sell_with_lagging_position_read_closes_with_real_pnl(self):
        # Regression (Giants pos-2pt5 / pos-1pt5): all shares sold but the position read still
        # showed some, so the lot was zeroed (0 shares, $0 cost) and its loss vanished.
        p = self.add("nyg", live=True, qty=10, entry=0.40)
        client = FakeClient({"id": "ex-g", "executions": [fill(10, 0.10)]}, remaining=10)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(results[0]["status"], "closed")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.quantity_held, 10.0)
        self.assertLess(p.pnl_usd, -2.9)

    def test_partial_sell_keeps_the_sold_part_pnl(self):
        p = self.add("half", live=True, qty=10, entry=0.40)
        execution = fill(4, 0.60)
        execution["commissionNotionalCollected"] = {"value": "0.04", "currency": "USD"}
        client = FakeClient({"id": "ex-h", "executions": [execution]}, remaining=6)
        close_positions(self.db, [p], client=client)
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.quantity_held, 6.0)
        self.assertAlmostEqual(p.entry_cost_usd, 2.4)
        self.assertAlmostEqual(p.realized_pnl_usd, 4 * 0.60 - 0.04 - 1.6)
        # Selling the rest later adds both parts together.
        rest = fill(6, 0.50)
        rest["commissionNotionalCollected"] = {"value": "0.06", "currency": "USD"}
        client = FakeClient({"id": "ex-i", "executions": [rest]}, remaining=0)
        close_positions(self.db, [p], client=client)
        self.assertEqual(p.status, "CLOSED")
        expected = (4 * 0.60 - 0.04 - 1.6) + (6 * 0.50 - 0.06 - 2.4)
        self.assertAlmostEqual(p.pnl_usd, expected)
        self.assertAlmostEqual(p.exit_fee_usd, 0.10)

    def test_resolution_winner_closes_at_one(self):
        p = self.add("hawks", live=True, qty=10.63, entry=0.45, slug="spread")
        resolution = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "spread",
                "beforePosition": {
                    "netPositionDecimal": "10.6300",
                    "cashValue": {"value": "10.63", "currency": "USD"},
                },
                "afterPosition": {
                    "netPositionDecimal": "0.0000",
                    "cashValue": {"value": "0", "currency": "USD"},
                    "realized": {"value": "5.8465", "currency": "USD"},
                },
            },
        }
        client = FakeClient(activities=[resolution])
        results = reconcile_settled_live_positions(self.db, {}, client=client)
        self.assertEqual(results[0]["status"], "closed (settled)")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 1.0)
        self.assertEqual(client.closed, [])

    def test_still_held_us_position_stays_open(self):
        p = self.add("live", live=True, slug="m1")
        reconcile_settled_live_positions(
            self.db,
            {"m1": {"netPositionDecimal": "10"}},
            client=FakeClient(),
        )
        self.assertEqual(p.status, "OPEN")

    def test_zero_and_dust_qty_lots_close_when_us_book_empty(self):
        zero = self.add("zero", live=True, qty=0.0, entry=0.475, slug="was-2pt5")
        zero.entry_cost_usd = 0.0
        zero.current_value_usd = 0.0
        dust = self.add("dust", live=True, qty=1e-15, entry=0.50, slug="was-1pt5")
        dust.entry_cost_usd = 1e-15 * 0.50
        dust.current_value_usd = 0.0
        self.db.commit()
        results = reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(zero.status, "CLOSED")
        self.assertEqual(dust.status, "CLOSED")
        labels = {row["position_id"]: row["status"] for row in results}
        self.assertEqual(labels["zero"], "closed (dust)")
        self.assertEqual(labels["dust"], "closed (dust)")

    def test_dust_local_stays_open_when_us_still_holds(self):
        p = self.add("dust", live=True, qty=0.0, entry=0.50, slug="m1")
        p.entry_cost_usd = 0.0
        self.db.commit()
        reconcile_settled_live_positions(
            self.db,
            {"m1": {"netPositionDecimal": "4.2"}},
            client=FakeClient(),
        )
        self.assertEqual(p.status, "OPEN")

    def test_manual_close_clears_dust_without_selling(self):
        p = self.add("dust", live=True, qty=1e-15, entry=0.50, slug="m1")
        p.entry_cost_usd = 0.0
        self.db.commit()
        client = FakeClient(remaining=0.0)
        results = close_positions(self.db, [p], client=client)
        self.assertEqual(p.status, "CLOSED")
        self.assertEqual(results[0]["status"], "closed (dust)")
        self.assertEqual(client.closed, [])

    def test_paper_position_is_not_auto_settled(self):
        p = self.add("paper", live=False, slug="gone")
        reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(p.status, "OPEN")

    def test_missing_us_row_without_exchange_record_stays_open(self):
        # Regression (LAR -16.5 / CIN -6.5): closing at the last mark booked a win at the entry
        # price and losses above $0. With no settlement or sale on Polymarket, wait.
        p = self.add("live", live=True, slug="gone")
        p.current_price = 0.72
        self.db.commit()
        results = reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(results, [])
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.quantity_held, 10.0)

    def test_polymarket_sell_closes_at_trade_price(self):
        p = self.add("live", live=True, qty=10, entry=0.40, slug="m1")
        p.current_price = 0.99
        self.db.commit()
        sell = {
            "type": "ACTIVITY_TYPE_TRADE",
            "trade": {
                "marketSlug": "m1",
                "isAggressor": True,
                "price": {"value": "0.70", "currency": "USD"},
                "qtyDecimal": "10",
                "aggressor": {
                    "action": "ORDER_ACTION_SELL",
                    "intent": "ORDER_INTENT_SELL_LONG",
                    "side": "ORDER_SIDE_SELL",
                },
            },
        }
        client = FakeClient(activities=[sell])
        results = reconcile_settled_live_positions(self.db, {}, client=client)
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.70)
        self.assertEqual(results[0]["status"], "closed (sold on Polymarket)")
        self.assertEqual(client.closed, [])

    def test_live_close_uses_polymarket_commission(self):
        p = self.add("live-fee", live=True)
        execution = fill(10, 0.45)
        execution["commissionNotionalCollected"] = {"value": "0.0700", "currency": "USD"}
        client = FakeClient({"id": "ex-9", "executions": [execution]}, remaining=0)
        close_positions(self.db, [p], client=client)
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.pnl_usd, 10 * 0.45 - 0.07 - 4.0)

    def test_polymarket_sell_uses_real_sell_fee(self):
        p = self.add("live", live=True, qty=10, entry=0.40, slug="m1")
        sell = {
            "type": "ACTIVITY_TYPE_TRADE",
            "trade": {
                "marketSlug": "m1",
                "isAggressor": True,
                "price": {"value": "0.70", "currency": "USD"},
                "aggressor": {"action": "ORDER_ACTION_SELL", "intent": "ORDER_INTENT_SELL_LONG"},
                "aggressorExecution": {
                    "id": "exec-1",
                    "order": {
                        "marketSlug": "m1",
                        "action": "ORDER_ACTION_SELL",
                        "outcomeSide": "OUTCOME_SIDE_YES",
                    },
                    "lastShares": "10.0000",
                    "commissionNotionalCollected": {"value": "0.0500", "currency": "USD"},
                },
            },
        }
        reconcile_settled_live_positions(self.db, {}, client=FakeClient(activities=[sell]))
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 0.70)
        self.assertAlmostEqual(p.pnl_usd, 10 * 0.70 - 0.05 - 4.0)

    def test_paper_close_keeps_estimated_fee(self):
        p = self.add("paper-fee", live=False)
        close_positions(self.db, [p], paper_price=0.50, client=FakeClient())
        from app.services.fees import net_exit_value

        self.assertAlmostEqual(p.pnl_usd, net_exit_value(10 * 0.50) - 4.0)

    def test_partial_polymarket_sell_keeps_remainder_open(self):
        p = self.add("live", live=True, qty=10, entry=0.40, slug="m1")
        sell = {
            "type": "ACTIVITY_TYPE_TRADE",
            "trade": {
                "marketSlug": "m1",
                "isAggressor": True,
                "price": {"value": "0.60", "currency": "USD"},
                "aggressor": {
                    "action": "ORDER_ACTION_SELL",
                    "intent": "ORDER_INTENT_SELL_LONG",
                },
            },
        }
        reconcile_settled_live_positions(
            self.db,
            {"m1": {"netPositionDecimal": "6"}},
            client=FakeClient(activities=[sell]),
        )
        self.assertEqual(p.status, "OPEN")
        self.assertAlmostEqual(p.quantity_held, 6.0)
        self.assertAlmostEqual(p.entry_cost_usd, 2.4)

    def test_copy_buy_is_not_treated_as_a_sell(self):
        trade = {
            "isAggressor": True,
            "price": {"value": "0.45", "currency": "USD"},
            "aggressor": {
                "action": "ORDER_ACTION_BUY",
                "intent": "ORDER_INTENT_BUY_LONG",
                "side": "ORDER_SIDE_BUY",
            },
        }
        self.assertFalse(is_exit_trade(trade))
        self.assertAlmostEqual(outcome_exit_price(trade, "Yes"), 0.45)

    def test_resolution_maps_payout_to_one_or_zero(self):
        won = {
            "beforePosition": {
                "netPositionDecimal": "8.62",
                "cashValue": {"value": "8.62", "currency": "USD"},
            },
            "afterPosition": {"netPositionDecimal": "0"},
        }
        lost = {
            "beforePosition": {
                "netPositionDecimal": "9.25",
                "cashValue": {"value": "0", "currency": "USD"},
            },
            "afterPosition": {"netPositionDecimal": "0"},
        }
        self.assertEqual(exit_price_from_resolution(won, 8.62), 1.0)
        self.assertEqual(exit_price_from_resolution(lost, 9.25), 0.0)

    def test_plus_spread_on_a_neg_slug_is_the_no_side(self):
        slug = "asc-nba-hou-pho-2026-11-07-neg-7pt5"
        self.assertTrue(held_no_outcome("+7.50", slug))
        self.assertFalse(held_no_outcome("Rockets", "aec-nba-hou-pho-2026-11-07"))

    def test_hou_spread_short_resolution_is_a_win(self):
        wrapped = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "asc-nba-hou-pho-2026-11-07-neg-7pt5",
                "side": "POSITION_RESOLUTION_SIDE_SHORT",
                "beforePosition": {
                    "netPositionDecimal": "-4.3900",
                    "cashValue": {"value": "4.39", "currency": "USD"},
                    "cost": {"value": "2.4845", "currency": "USD"},
                    "realized": {"value": "0.0000", "currency": "USD"},
                },
                "afterPosition": {
                    "netPositionDecimal": "0.0000",
                    "cashValue": {"value": "0", "currency": "USD"},
                    "realized": {"value": "1.9755", "currency": "USD"},
                },
            },
        }
        self.assertEqual(exit_price_from_resolution(wrapped, 4.39), 1.0)
        self.assertEqual(
            exit_price_from_resolution(wrapped["positionResolution"], 4.39),
            1.0,
        )

    def test_short_resolution_with_empty_cash_waits_instead_of_booking_a_loss(self):
        early = {
            "side": "POSITION_RESOLUTION_SIDE_SHORT",
            "beforePosition": {
                "netPositionDecimal": "-4.3900",
                "cashValue": {"value": "0", "currency": "USD"},
                "realized": {"value": "0.0000", "currency": "USD"},
            },
            "afterPosition": {
                "netPositionDecimal": "0.0000",
                "cashValue": {"value": "0", "currency": "USD"},
                "realized": {"value": "0.0000", "currency": "USD"},
            },
        }
        self.assertIsNone(exit_price_from_resolution(early, 4.39))

    def test_short_resolution_uses_positive_realized_when_cash_is_still_zero(self):
        payload = {
            "side": "POSITION_RESOLUTION_SIDE_SHORT",
            "beforePosition": {
                "netPositionDecimal": "-4.3900",
                "cashValue": {"value": "0", "currency": "USD"},
            },
            "afterPosition": {
                "netPositionDecimal": "0.0000",
                "realized": {"value": "1.9755", "currency": "USD"},
            },
        }
        self.assertEqual(exit_price_from_resolution(payload, 4.39), 1.0)

    def test_plus_spread_short_does_not_close_at_the_yes_mark(self):
        p = self.add(
            "hou-spread",
            live=True,
            outcome="+7.50",
            qty=4.39,
            entry=0.5661,
            slug="asc-nba-hou-pho-2026-11-07-neg-7pt5",
        )
        p.current_price = 0.0
        p.entry_cost_usd = 2.485
        self.db.commit()
        results = reconcile_settled_live_positions(self.db, {}, client=FakeClient())
        self.assertEqual(p.status, "OPEN")
        self.assertEqual(results, [])

    def test_plus_spread_short_closes_at_one_from_polymarket_payout(self):
        p = self.add(
            "hou-spread",
            live=True,
            outcome="+7.50",
            qty=4.39,
            entry=0.5661,
            slug="asc-nba-hou-pho-2026-11-07-neg-7pt5",
        )
        p.current_price = 0.0
        p.entry_cost_usd = 2.485
        self.db.commit()
        resolution = {
            "type": "ACTIVITY_TYPE_POSITION_RESOLUTION",
            "positionResolution": {
                "marketSlug": "asc-nba-hou-pho-2026-11-07-neg-7pt5",
                "side": "POSITION_RESOLUTION_SIDE_SHORT",
                "beforePosition": {
                    "netPositionDecimal": "-4.3900",
                    "cashValue": {"value": "4.39", "currency": "USD"},
                    "cost": {"value": "2.4845", "currency": "USD"},
                },
                "afterPosition": {
                    "netPositionDecimal": "0.0000",
                    "realized": {"value": "1.9755", "currency": "USD"},
                },
            },
        }
        results = reconcile_settled_live_positions(
            self.db, {}, client=FakeClient(activities=[resolution])
        )
        self.assertEqual(results[0]["status"], "closed (settled)")
        self.assertEqual(p.status, "CLOSED")
        self.assertAlmostEqual(p.current_price, 1.0)
        # Polymarket charges nothing at settlement, so no exit fee comes off the payout.
        self.assertAlmostEqual(p.pnl_usd, 4.39 * 1.0 - 2.485)

    @patch("app.services.position_closer._client")
    def test_close_one_live_position_sells_only_that_market(self, mock_client):
        client = FakeClient({"id": "ex-1", "executions": [fill(10, 0.45)]}, remaining=0)
        mock_client.return_value = client
        self.add("keep", live=True, slug="m2")
        self.add("close-me", live=True, slug="m1")
        result = asyncio.run(close_position(position_id="close-me", current_price=None, db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(client.closed, ["m1"])
        self.assertEqual(self.db.query(Position).filter_by(id="close-me").one().status, "CLOSED")
        self.assertEqual(self.db.query(Position).filter_by(id="keep").one().status, "OPEN")

    def test_close_one_paper_row_does_not_touch_others(self):
        self.add("keep", live=False, slug="p2")
        self.add("close-me", live=False, slug="p1")
        result = asyncio.run(close_position(position_id="close-me", current_price=0.50, db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.db.query(Position).filter_by(id="close-me").one().status, "CLOSED")
        self.assertEqual(self.db.query(Position).filter_by(id="keep").one().status, "OPEN")

    def test_close_all_positions_with_nothing_open(self):
        result = asyncio.run(close_all_positions(db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["closed"], 0)
        self.assertEqual(result["message"], "No open positions to close")

    def test_close_all_positions_closes_every_paper_row(self):
        self.add("paper-1", live=False, slug="p1")
        self.add("paper-2", live=False, slug="p2")
        result = asyncio.run(close_all_positions(db=self.db))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["closed"], 2)
        self.assertEqual(result["total_attempted"], 2)
        self.assertEqual(self.db.query(Position).filter_by(status="OPEN").count(), 0)

    @patch("app.services.position_closer._client")
    def test_close_all_positions_sells_each_live_market_once(self, mock_client):
        client = FakeClient(
            {"id": "ex-1", "executions": [fill(10, 0.45)]}, remaining=0
        )
        mock_client.return_value = client
        self.add("live-a", live=True, slug="m1")
        self.add("live-b", live=True, slug="m1")
        self.add("live-c", live=True, slug="m2")
        result = asyncio.run(close_all_positions(db=self.db))
        self.assertEqual(sorted(client.closed), ["m1", "m2"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["closed"], 3)
        self.assertEqual(self.db.query(Position).filter_by(status="OPEN").count(), 0)

    @patch("app.services.position_closer._client")
    def test_close_all_positions_is_partial_when_a_live_sell_fails(self, mock_client):
        client = FakeClient(close_error=PolymarketUSError("market closed", 400))
        mock_client.return_value = client
        self.add("live", live=True, slug="m1")
        self.add("paper", live=False, slug="p1")
        result = asyncio.run(close_all_positions(db=self.db))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["closed"], 1)
        self.assertEqual(result["total_attempted"], 2)
        self.assertEqual(self.db.query(Position).filter_by(id="live").one().status, "OPEN")
        self.assertEqual(self.db.query(Position).filter_by(id="paper").one().status, "CLOSED")


if __name__ == "__main__":
    unittest.main()
