"""Trader report: CLV score meter and his-vs-our P&L on the same bets."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
import app.models  # noqa: F401  (registers every table)
from app.models.order import Position
from app.models.report import ClosingPrice
from app.models.signal import CopyOpportunity, SourceTradeEvent
from app.services import trader_report as tr

WALLET = "0x1234567890abcdef1234567890abcdef12345678"
NOW = datetime(2026, 11, 24, 12, 0)
START = datetime(2026, 11, 23, 18, 0)  # game start, before NOW
START_TS = int(START.replace(tzinfo=timezone.utc).timestamp())


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _client(calls: list, history_price=0.55, start="2026-11-23 18:00:00+00", activity=None):
    """Fake Polymarket: one market (Bears/Lions), its price history, and an activity page."""

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.startswith("/markets/"):
            return httpx.Response(200, json={
                "game_start_time": start,
                "tokens": [{"outcome": "Bears", "token_id": "tok-bears"}, {"outcome": "Lions", "token_id": "tok-lions"}],
            })
        if request.url.path == "/prices-history":
            return httpx.Response(200, json={"history": [
                {"t": START_TS - 3600, "p": 0.50},
                {"t": START_TS - 60, "p": history_price},
                {"t": START_TS + 600, "p": 0.90},  # in-game: must be ignored
            ]})
        if request.url.path == "/v2/activity":
            return httpx.Response(200, json={"data": activity or [], "pagination": {"has_more": False}})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def _buy(price, size, when, slug="nfl-chi-det-2026-11-23", outcome="Bears", cid="0xmarket"):
    return {"type": "TRADE", "side": "BUY", "price": price, "size": size, "timestamp": int(when.replace(tzinfo=timezone.utc).timestamp()),
            "conditionId": cid, "outcome": outcome, "slug": slug, "title": slug}


class ScoreTests(unittest.TestCase):
    def test_score_is_credit_score_shaped(self):
        self.assertEqual(tr.clv_score(0.0), 600)
        self.assertEqual(tr.clv_score(1.5), 750)
        self.assertEqual(tr.clv_score(10), 850)  # clamped
        self.assertEqual(tr.clv_score(-10), 300)
        self.assertIsNone(tr.clv_score(None))

    def test_bands(self):
        self.assertEqual(tr.score_band(780), "Great")
        self.assertEqual(tr.score_band(700), "Good")
        self.assertEqual(tr.score_band(600), "Fair")
        self.assertEqual(tr.score_band(500), "Bad")

    def test_summary_flags_small_samples(self):
        s = tr.summarize_clv([{"clv_cents": 1.0}, {"clv_cents": -0.5}], {})
        self.assertEqual(s["bets"], 2)
        self.assertEqual(s["avg_clv_cents"], 0.25)
        self.assertEqual(s["beat_close_pct"], 50)
        self.assertFalse(s["confident"])


class ClosingPriceTests(unittest.TestCase):
    def test_parses_clob_start_formats(self):
        for raw in ("2026-11-23 18:00:00+00", "2026-11-23T18:00:00Z", "2026-11-23T13:00:00-05:00"):
            self.assertEqual(tr.parse_game_start(raw), START, raw)
        self.assertIsNone(tr.parse_game_start(""))

    def test_close_is_last_price_before_start(self):
        calls = []
        db = _db()
        start, close = tr.closing_price(db, _client(calls), "0xmarket", "Bears", now=NOW)
        self.assertEqual(start, START)
        self.assertEqual(close, 0.55)

    def test_started_games_are_cached_and_not_refetched(self):
        calls = []
        db = _db()
        client = _client(calls)
        tr.closing_price(db, client, "0xmarket", "Bears", now=NOW)
        tr.closing_price(db, client, "0xmarket", "Bears", now=NOW)
        self.assertEqual(calls.count("/prices-history"), 1)
        self.assertIsNotNone(db.get(ClosingPrice, ("0xmarket", "Bears")))

    def test_upcoming_games_are_not_cached(self):
        db = _db()
        tr.closing_price(db, _client([]), "0xmarket", "Bears", now=START - timedelta(hours=1))
        self.assertIsNone(db.get(ClosingPrice, ("0xmarket", "Bears")))


class HisClvTests(unittest.TestCase):
    def test_pregame_buys_volume_weighted_against_close(self):
        activity = [
            _buy(0.50, 100, START - timedelta(hours=2)),
            _buy(0.53, 300, START - timedelta(hours=1)),  # VWAP = 0.5225
            _buy(0.80, 500, START + timedelta(minutes=30)),  # in-game: left out of the entry
        ]
        result = tr.his_clv(_db(), _client([], activity=activity), WALLET, now=NOW)
        self.assertEqual(result["bets"], 1)
        bet = result["recent"][0]
        self.assertAlmostEqual(bet["entry"], 0.5225, places=4)
        self.assertAlmostEqual(bet["clv_cents"], 2.75, places=2)  # 55c close - 52.25c
        self.assertEqual(result["band"], "Great")

    def test_in_game_only_and_other_sports_are_skipped(self):
        activity = [
            _buy(0.80, 100, START + timedelta(minutes=30)),
            _buy(0.40, 100, START - timedelta(hours=1), slug="mlb-nyy-bos-2026-11-23"),
        ]
        result = tr.his_clv(_db(), _client([], activity=activity), WALLET, now=NOW)
        self.assertEqual(result["bets"], 0)
        self.assertEqual(result["skipped"]["in_game"], 1)
        self.assertIsNone(result["score"])


def _copied(db, our_price, his_price, pnl, opened, cost=3.0, status="CLOSED", market="asc-nfl-chi-det-2026-11-23"):
    db.add(SourceTradeEvent(id=f"ev-{opened}", source_trader_wallet=WALLET, international_market_id="0xmarket",
                            outcome="Bears", side="BUY", quantity=1000, price=his_price, source_timestamp=opened))
    db.add(CopyOpportunity(id=f"op-{opened}", source_trade_event_id=f"ev-{opened}", international_market_id="0xmarket",
                           us_market_id=market, outcome="Yes", side="BUY", source_price=his_price, status="FILLED",
                           first_fill_at=opened))
    db.add(Position(id=f"pos-{opened}", source_trader_wallet=WALLET, us_market_id=market, outcome="Yes", side="BUY",
                    quantity_held=0, entry_price=our_price, entry_cost_usd=cost, pnl_usd=pnl, status=status,
                    is_live=True, opened_at=opened))
    db.commit()


class SlippageTests(unittest.TestCase):
    def test_delay_cost_vs_his_price(self):
        db = _db()
        # We paid 52c, he paid 50c; the bet won (exit $1/share). $3 stake: ours 5.769 sh, his 6 sh.
        ours_pnl = 3.0 / 0.52 * 1.0 - 3.0
        _copied(db, 0.52, 0.50, ours_pnl, START - timedelta(hours=1))
        report = tr.slippage_report(db)
        self.assertEqual(report["bets"], 1)
        self.assertAlmostEqual(report["pnl_at_his_price"], 3.0, places=2)
        self.assertAlmostEqual(report["delay_cost"], 3.0 - round(ours_pnl, 2), places=2)
        self.assertEqual(report["avg_cents_worse"], 2.0)
        self.assertEqual(report["his_roi_pct"], 100.0)

    def test_open_positions_and_pre_scoreboard_trades_left_out(self):
        db = _db()
        _copied(db, 0.5, 0.5, None, START - timedelta(hours=1), status="OPEN")
        _copied(db, 0.5, 0.5, 1.0, datetime(2026, 11, 1, 12, 0))  # before the Nov 8 scoreboard start
        self.assertEqual(tr.slippage_report(db)["bets"], 0)


class OurClvTests(unittest.TestCase):
    def test_our_fill_against_the_same_close(self):
        db = _db()
        _copied(db, 0.53, 0.50, 1.0, START - timedelta(hours=1))
        result = tr.our_clv(db, _client([]), now=NOW)
        self.assertEqual(result["bets"], 1)
        self.assertAlmostEqual(result["recent"][0]["clv_cents"], 2.0, places=2)  # 55c close - 53c
        self.assertEqual(result["recent"][0]["his_entry"], 0.5)

    def test_in_game_copies_are_skipped(self):
        db = _db()
        _copied(db, 0.53, 0.50, 1.0, START + timedelta(minutes=10))
        result = tr.our_clv(db, _client([]), now=NOW)
        self.assertEqual(result["bets"], 0)
        self.assertEqual(result["skipped"]["in_game"], 1)


if __name__ == "__main__":
    unittest.main()
