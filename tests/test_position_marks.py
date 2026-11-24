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

from app.database import Base
from app.models.order import Fill, Position
from app.routers.positions import _open_positions_payload, portfolio_summary
from app.services.position_marks import (
    MANUAL_WALLET,
    adopt_exchange_positions,
    display_title,
    load_us_portfolio,
    mark_from_portfolio,
    outcome_mark,
    portfolio_value,
    refresh_open_marks,
    reported_account_value,
    sync_exchange_holdings,
)


def money(value):
    return {"value": str(value), "currency": "USD"}


class FakeBook:
    def __init__(self, pages=None, by_slug=None, error=None, activities=None):
        self.pages = list(pages or [])
        self.by_slug = by_slug or {}
        self.error = error
        self.activities = activities or []
        self.list_calls = 0
        self.slug_calls = []

    def get_positions(self, market_slug=None, cursor=None, slug=None):
        if self.error:
            raise self.error
        key = market_slug or slug
        if key:
            self.slug_calls.append(key)
            return {"positions": self.by_slug.get(key, {}), "eof": True}
        self.list_calls += 1
        if self.pages:
            return self.pages.pop(0)
        return {"positions": {}, "eof": True}

    def get_activities(self, types=None, market_slug=None, cursor=None, limit=50):
        return {"activities": self.activities, "eof": True}


class PositionMarkTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine, tables=[Position.__table__, Fill.__table__])
        self.db = sessionmaker(bind=engine)()

    def add(self, pid, slug, outcome="Yes", qty=10.0, entry=0.40):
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
            is_live=True,
            opened_at=datetime.utcnow(),
        )
        self.db.add(p)
        self.db.commit()
        return p

    def test_yes_mark_uses_mid(self):
        self.assertAlmostEqual(outcome_mark("Yes", 0.68, 0.72), 0.70)

    def test_no_mark_uses_complement_of_yes_mid(self):
        self.assertAlmostEqual(outcome_mark("No", 0.20, 0.28), 0.76)

    def test_portfolio_cash_value_is_current_value(self):
        price, value, pnl = mark_from_portfolio(
            {
                "cashValue": money(8.5338),
                "cost": money(4.977),
                "netPositionDecimal": "8.6200",
            },
            8.62,
            entry_cost=4.8272,
        )
        self.assertAlmostEqual(price, 0.99)
        self.assertAlmostEqual(value, 8.5338)
        self.assertAlmostEqual(pnl, 8.5338 - 4.8272)

    def test_buy_pnl_uses_spent_not_exchange_cost(self):
        """A BUY cannot lose more than Spent just because Polymarket's cost is higher."""
        qty = 2.47
        entry = 0.48
        spent = qty * entry
        price, value, pnl = mark_from_portfolio(
            {
                "cashValue": money(qty * 0.005),
                "cost": money(1.22),
                "netPositionDecimal": "2.4700",
            },
            qty,
            entry_cost=spent,
        )
        self.assertAlmostEqual(price, 0.005)
        self.assertAlmostEqual(value, qty * 0.005)
        self.assertAlmostEqual(pnl, value - spent)
        self.assertGreaterEqual(pnl, -spent - 1e-9)
        self.assertAlmostEqual(round(pnl, 2), -1.17)

    def test_negative_net_still_uses_cash_value(self):
        price, value, pnl = mark_from_portfolio(
            {
                "cashValue": money(5.18),
                "cost": money(4.785),
                "netPositionDecimal": "-9.2500",
            },
            9.25,
        )
        self.assertAlmostEqual(price, 0.56)
        self.assertAlmostEqual(value, 5.18)
        self.assertAlmostEqual(pnl, 5.18 - 4.785)

    def test_portfolio_value_is_cash_plus_marks(self):
        self.assertAlmostEqual(
            portfolio_value(
                50.53,
                {
                    "a": {"cashValue": money(8.44)},
                    "b": {"cashValue": money(9.69)},
                },
            ),
            68.66,
        )

    def test_reported_portfolio_is_available_plus_position_value(self):
        total, available = reported_account_value(74.22, 2.83)
        self.assertAlmostEqual(total, 77.05)
        self.assertAlmostEqual(available, 74.22)

    def test_zero_notional_does_not_hide_position_value(self):
        total, available = reported_account_value(74.22, 2.83, 0)
        self.assertAlmostEqual(total, 77.05)
        self.assertAlmostEqual(available, 74.22)

    def test_reported_balance_uses_notional_when_marks_are_missing(self):
        total, available = reported_account_value(74.22, None, 2.83)
        self.assertAlmostEqual(total, 77.05)
        self.assertAlmostEqual(available, 74.22)

    def test_manual_polymarket_trade_is_added(self):
        added = adopt_exchange_positions(
            self.db,
            {
                "aec-nba-den-ind-2026-11-07": {
                    "netPositionDecimal": "13.0000",
                    "cost": money(3.51),
                    "cashValue": money(3.40),
                    "marketMetadata": {
                        "title": "Nuggets vs. Pacers",
                        "outcome": "Pacers",
                    },
                    "updateTime": "2026-11-07T23:00:00Z",
                }
            },
        )
        self.assertEqual(added, 1)
        row = self.db.query(Position).filter_by(status="OPEN").one()
        self.assertEqual(row.source_trader_wallet, MANUAL_WALLET)
        self.assertEqual(row.us_market_id, "aec-nba-den-ind-2026-11-07")
        self.assertEqual(row.outcome, "Pacers")
        self.assertTrue(row.is_live)
        self.assertAlmostEqual(row.quantity_held, 13.0)
        self.assertAlmostEqual(row.entry_cost_usd, 3.51)
        fill = self.db.query(Fill).one()
        self.assertEqual(fill.us_market_id, "aec-nba-den-ind-2026-11-07")
        self.assertAlmostEqual(fill.quantity, 13.0)
        self.assertAlmostEqual(fill.fill_amount_usd, 3.51)

    def test_manual_trade_is_not_duplicated(self):
        holdings = {
            "m1": {
                "netPositionDecimal": "10",
                "cost": money(4),
                "marketMetadata": {"outcome": "Yes"},
            }
        }
        adopt_exchange_positions(self.db, holdings)
        adopt_exchange_positions(self.db, holdings)
        self.assertEqual(self.db.query(Position).filter_by(status="OPEN").count(), 1)

    def test_copied_lot_grows_to_the_polymarket_holding(self):
        row = self.add("copy", "m1", qty=5, entry=0.40)
        adopt_exchange_positions(
            self.db,
            {
                "m1": {
                    "netPositionDecimal": "18",
                    "cost": money(8.1),
                    "marketMetadata": {"outcome": "Yes"},
                }
            },
        )
        self.db.refresh(row)
        self.assertAlmostEqual(row.quantity_held, 18.0)
        self.assertAlmostEqual(row.entry_cost_usd, 8.1)
        self.assertEqual(self.db.query(Position).filter_by(status="OPEN").count(), 1)
        fill = self.db.query(Fill).one()
        self.assertAlmostEqual(fill.quantity, 13.0)

    def test_manual_trade_counts_in_pnl_and_open_list(self):
        adopt_exchange_positions(
            self.db,
            {
                "aec-nba-den-ind-2026-11-07": {
                    "netPositionDecimal": "13.0000",
                    "cost": money(3.51),
                    "cashValue": money(3.40),
                    "marketMetadata": {
                        "title": "Nuggets vs. Pacers",
                        "outcome": "Pacers",
                    },
                }
            },
        )
        self.db.commit()
        row = self.db.query(Position).filter_by(status="OPEN").one()
        with patch("app.routers.positions.refresh_open_marks", return_value={}), patch(
            "app.routers.positions.labels_for_slugs", return_value={}
        ):
            summary = asyncio.run(portfolio_summary(self.db))
            open_list = _open_positions_payload(self.db)
        stats = summary["summary"]
        self.assertEqual(stats["total_trades_executed"], 1)
        self.assertEqual(stats["open_positions"], 1)
        self.assertAlmostEqual(stats["total_pnl"], 3.40 - 3.51)
        self.assertEqual(open_list["count"], 1)
        self.assertEqual(open_list["positions"][0]["id"], row.id)
        self.assertEqual(open_list["positions"][0]["trader_wallet"], MANUAL_WALLET)
        self.assertAlmostEqual(open_list["positions"][0]["unrealized_pnl"], 3.40 - 3.51)

    def test_title_uses_event_and_outcome(self):
        self.assertEqual(
            display_title(
                {"title": "ATL Hawks vs. WAS Wizards", "outcome": "Hawks"}
            ),
            "ATL Hawks vs. WAS Wizards · Hawks",
        )

    def test_refresh_writes_portfolio_mark(self):
        p = self.add(
            "hawks",
            "aec-nba-atl-was-2026-11-04",
            qty=8.62,
            entry=0.56,
        )
        marks = refresh_open_marks(
            self.db,
            us_positions={
                "aec-nba-atl-was-2026-11-04": {
                    "cashValue": money(8.5338),
                    "cost": money(4.977),
                    "netPositionDecimal": "8.6200",
                    "marketMetadata": {
                        "title": "ATL Hawks vs. WAS Wizards",
                        "outcome": "Hawks",
                    },
                }
            },
            markets={},
        )
        self.db.refresh(p)
        self.assertEqual(
            marks[p.id]["title"],
            "ATL Hawks vs. WAS Wizards · Hawks",
        )
        self.assertAlmostEqual(p.current_price, 0.99)
        self.assertAlmostEqual(p.current_value_usd, 8.5338)
        # Live lots take Polymarket's own cost (fee included) as Spent.
        self.assertAlmostEqual(p.entry_cost_usd, 4.977)
        self.assertAlmostEqual(marks[p.id]["pnl"], 8.5338 - 4.977)

    def test_refresh_live_spent_matches_polymarket_cost_with_fee(self):
        """Hornets lot from 2026-11-17: 10.89 @ 28c is $3.05 before the fee; Polymarket says $3.259."""
        p = self.add("hornets", "aec-nba-cha-lal-2026-11-17", qty=10.89, entry=0.28)
        refresh_open_marks(
            self.db,
            us_positions={
                "aec-nba-cha-lal-2026-11-17": {
                    "cashValue": money(8.3853),
                    "cost": money(3.2590),
                    "netPositionDecimal": "10.8900",
                }
            },
            markets={},
        )
        self.db.refresh(p)
        self.assertAlmostEqual(p.entry_cost_usd, 3.259)
        self.assertAlmostEqual(p.entry_price, 0.28)  # entry % still matches Polymarket's "Entry 28%"

    def test_refresh_live_cost_split_across_local_lots(self):
        a = self.add("lot-a", "split-market", qty=3.0, entry=0.50)
        b = self.add("lot-b", "split-market", qty=1.0, entry=0.50)
        refresh_open_marks(
            self.db,
            us_positions={
                "split-market": {
                    "cashValue": money(2.4),
                    "cost": money(2.10),
                    "netPositionDecimal": "4.0000",
                }
            },
            markets={},
        )
        self.db.refresh(a)
        self.db.refresh(b)
        self.assertAlmostEqual(a.entry_cost_usd, 1.575)
        self.assertAlmostEqual(b.entry_cost_usd, 0.525)

    def test_refresh_paper_position_keeps_local_spent(self):
        p = self.add("paper", "paper-market", qty=10.0, entry=0.40)
        p.is_live = False
        self.db.commit()
        refresh_open_marks(
            self.db,
            us_positions={
                "paper-market": {
                    "cashValue": money(5.0),
                    "cost": money(4.30),
                    "netPositionDecimal": "10.0000",
                }
            },
            markets={},
        )
        self.db.refresh(p)
        self.assertAlmostEqual(p.entry_cost_usd, 4.0)

    def test_refresh_losing_live_buy_includes_entry_fee(self):
        p = self.add("lost", "almost-zero", qty=2.47, entry=0.48)
        marks = refresh_open_marks(
            self.db,
            us_positions={
                "almost-zero": {
                    "cashValue": money(0.01235),
                    "cost": money(1.22),
                    "netPositionDecimal": "2.4700",
                }
            },
            markets={},
        )
        self.db.refresh(p)
        self.assertAlmostEqual(p.current_price, 0.005)
        # Real loss is what Polymarket charged (1.22, fee included), not shares x price (1.1856).
        self.assertAlmostEqual(p.entry_cost_usd, 1.22)
        self.assertAlmostEqual(marks[p.id]["pnl"], 0.01235 - 1.22)

    def test_book_used_when_portfolio_has_no_row(self):
        p = self.add("still", "unknown-market", qty=10, entry=0.40)
        refresh_open_marks(
            self.db,
            us_positions={},
            markets={
                "unknown-market": {
                    "question": "Fallback market",
                    "bestBidQuote": money(0.69),
                    "bestAskQuote": money(0.71),
                }
            },
        )
        self.db.refresh(p)
        self.assertAlmostEqual(p.current_price, 0.70)
        self.assertAlmostEqual(p.current_value_usd, 7.0)

    def test_missing_book_leaves_entry_price(self):
        p = self.add("still", "unknown-market")
        refresh_open_marks(self.db, us_positions={}, markets={})
        self.db.refresh(p)
        self.assertAlmostEqual(p.current_price, 0.40)
        self.assertAlmostEqual(p.current_value_usd, 4.0)

    def test_empty_page_without_eof_is_incomplete(self):
        snapshot = load_us_portfolio(FakeBook(pages=[{"positions": {}}]))
        self.assertIsNotNone(snapshot)
        self.assertFalse(snapshot.complete)
        self.assertEqual(snapshot.rows, {})

    def test_eof_empty_book_is_complete(self):
        snapshot = load_us_portfolio(FakeBook(pages=[{"positions": {}, "eof": True}]))
        self.assertTrue(snapshot.complete)
        self.assertEqual(snapshot.rows, {})

    def test_truncated_book_is_incomplete(self):
        pages = [
            {"positions": {f"m{i}": {"netPositionDecimal": "1"}}, "nextCursor": "x"}
            for i in range(5)
        ]
        snapshot = load_us_portfolio(FakeBook(pages=pages))
        self.assertFalse(snapshot.complete)
        self.assertIn("m0", snapshot.rows)

    def test_failed_fetch_skips_adopt_and_close(self):
        p = self.add("copy", "m1")
        result = sync_exchange_holdings(
            self.db, client=FakeBook(error=RuntimeError("down"))
        )
        self.assertEqual(result["status"], "fetch_failed")
        self.assertEqual(result["adopted"], 0)
        self.db.refresh(p)
        self.assertEqual(p.status, "OPEN")
        self.assertEqual(self.db.query(Fill).count(), 0)

    def test_incomplete_empty_snapshot_does_not_wipe_open_lots(self):
        p = self.add("copy", "m1")
        result = sync_exchange_holdings(
            self.db, client=FakeBook(pages=[{"positions": {}}])
        )
        self.assertEqual(result["status"], "incomplete")
        self.db.refresh(p)
        self.assertEqual(p.status, "OPEN")

    def test_worker_sync_adopts_manual_fill(self):
        holding = {
            "aec-nba-den-ind-2026-11-07": {
                "netPositionDecimal": "13.0000",
                "cost": money(3.51),
                "cashValue": money(3.40),
                "marketMetadata": {"title": "Nuggets vs. Pacers", "outcome": "Pacers"},
            }
        }
        result = sync_exchange_holdings(
            self.db,
            client=FakeBook(pages=[{"positions": holding, "eof": True}]),
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["adopted"], 1)
        row = self.db.query(Position).filter_by(status="OPEN").one()
        self.assertEqual(row.source_trader_wallet, MANUAL_WALLET)
        self.assertEqual(self.db.query(Fill).count(), 1)

    def test_incomplete_snapshot_still_adopts_visible_manuals(self):
        holding = {
            "manual-1": {
                "netPositionDecimal": "5",
                "cost": money(2),
                "marketMetadata": {"outcome": "Yes"},
            }
        }
        copied = self.add("copy", "other-market")
        result = sync_exchange_holdings(
            self.db,
            client=FakeBook(
                pages=[{"positions": holding, "nextCursor": "more"}] * 5
            ),
        )
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["adopted"], 1)
        self.db.refresh(copied)
        self.assertEqual(copied.status, "OPEN")
        self.assertEqual(
            self.db.query(Position).filter_by(source_trader_wallet=MANUAL_WALLET).count(),
            1,
        )

    def test_empty_complete_book_rechecks_before_closing(self):
        p = self.add("copy", "m1", qty=10)
        result = sync_exchange_holdings(
            self.db,
            client=FakeBook(
                pages=[{"positions": {}, "eof": True}],
                by_slug={"m1": {"m1": {"netPositionDecimal": "10"}}},
            ),
        )
        self.assertEqual(result["status"], "ok")
        self.db.refresh(p)
        self.assertEqual(p.status, "OPEN")

    def test_empty_complete_book_waits_for_a_polymarket_record_before_closing(self):
        # Gone from the book but no settlement or sale on record: never close at the last mark.
        p = self.add("copy", "m1", qty=10)
        p.current_price = 0.50
        self.db.commit()
        result = sync_exchange_holdings(
            self.db,
            client=FakeBook(pages=[{"positions": {}, "eof": True}], by_slug={}),
        )
        self.assertEqual(result["status"], "ok")
        self.db.refresh(p)
        self.assertEqual(p.status, "OPEN")


if __name__ == "__main__":
    unittest.main()
