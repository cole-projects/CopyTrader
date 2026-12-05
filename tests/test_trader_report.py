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
from app.services import edge, trader_report as tr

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


# These tests use November 2026 dates; pin the scoreboard to the BreakTheBank-era start they were
# written for. The window itself is tested in test_clear_history.py.
from unittest import mock as _mock  # noqa: E402
from zoneinfo import ZoneInfo as _ZoneInfo  # noqa: E402

_pin = _mock.patch("app.services.clear_history.SCOREBOARD_START",
                   datetime(2026, 11, 8, 16, 10, tzinfo=_ZoneInfo("America/New_York")))


def setUpModule():
    _pin.start()


def tearDownModule():
    _pin.stop()


class ScoreTests(unittest.TestCase):
    def test_score_is_cents_after_the_fee(self):
        # 55c close vs 50c entry = +5c; fee at 50c = 0.0695 * 0.5 * 0.5 = 1.7375c.
        s = tr.summarize_clv([{"clv_cents": 5.0, "entry": 0.50, "market": "nba-lal-bos-2026-12-03"}], {})
        self.assertEqual(s["before_fee_cents"], 5.0)
        self.assertEqual(s["after_fee_cents"], 3.26)
        self.assertEqual(s["fee_cents"], 1.74)
        self.assertIsNone(s["low_cents"])  # range needs 5+ games

    def test_range_groups_bets_by_game(self):
        bets = [{"clv_cents": c, "entry": 0.5, "market": f"nba-a-b-2026-12-0{d}"}
                for d, c in enumerate([3.0, 4.0, 5.0, 2.0, 6.0], start=1)]
        s = tr.summarize_clv(bets, {})
        self.assertEqual(s["games"], 5)
        self.assertLess(s["low_cents"], s["after_fee_cents"])
        self.assertGreater(s["high_cents"], s["after_fee_cents"])
        self.assertGreater(s["low_cents"], 0)

    def test_us_moneyline_and_spread_on_one_game_share_a_key(self):
        self.assertEqual(edge.game_key("aec-nba-lal-bos-2026-12-03", "x"), edge.game_key("asc-nba-lal-bos-2026-12-03-pos-4pt5", "y"))
        self.assertEqual(edge.game_key("nba-lal-bos-2026-12-03-spread-home-4pt5", "x"), "nba-lal-bos-2026-12-03")
        self.assertEqual(edge.game_key("", "fallback"), "fallback")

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
        self.assertAlmostEqual(result["after_fee_cents"], 2.75 - 100 * 0.0695 * 0.5225 * 0.4775, places=2)

    def test_in_game_only_and_other_sports_are_skipped(self):
        activity = [
            _buy(0.80, 100, START + timedelta(minutes=30)),
            _buy(0.40, 100, START - timedelta(hours=1), slug="mlb-nyy-bos-2026-11-23"),
        ]
        result = tr.his_clv(_db(), _client([], activity=activity), WALLET, now=NOW)
        self.assertEqual(result["bets"], 0)
        self.assertEqual(result["skipped"]["in_game"], 1)
        self.assertIsNone(result["after_fee_cents"])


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


class SportTests(unittest.TestCase):
    def test_sport_and_bet_type_from_slugs(self):
        self.assertEqual(tr.sport_of("aec-nba-den-ind-2026-11-07"), "nba")
        self.assertEqual(tr.sport_of("nfl-chi-det-2026-11-23-spread-home-3pt5"), "nfl")
        self.assertIsNone(tr.sport_of("mlb-nyy-bos-2026-11-23"))
        self.assertEqual(tr.bet_type("aec-nfl-kc-atl-2026-11-15"), "moneyline")
        self.assertEqual(tr.bet_type("asc-nfl-kc-atl-2026-11-15-pos-1pt5"), "spread")
        self.assertEqual(tr.bet_type("nba-okc-mia-2026-11-22-spread-home-4pt5"), "spread")
        self.assertEqual(tr.bet_type("nba-okc-mia-2026-11-22"), "moneyline")

    def test_scores_and_delay_cost_split_by_sport(self):
        db = _db()
        _copied(db, 0.52, 0.50, 1.0, START - timedelta(hours=1), market="aec-nfl-chi-det-2026-11-23")
        _copied(db, 0.40, 0.40, -3.0, START - timedelta(hours=2), market="aec-nba-den-ind-2026-11-23")
        slip = tr.slippage_report(db)["by_sport"]
        self.assertEqual((slip["nfl"]["bets"], slip["nba"]["bets"]), (1, 1))
        self.assertEqual(slip["nba"]["delay_cost"], 0.0)
        ours = tr.our_clv(db, _client([]), now=NOW)["by_sport"]
        self.assertEqual((ours["nfl"]["bets"], ours["nba"]["bets"]), (1, 1))


class SportStatsTests(unittest.TestCase):
    def test_live_results_by_sport_type_price_and_day(self):
        from app.services.sport_stats import sport_stats

        db = _db()
        day1, day2 = datetime(2026, 11, 22, 20, 0), datetime(2026, 11, 23, 20, 0)
        rows = [  # market, entry, cost, pnl, closed
            ("aec-nfl-chi-det-2026-11-22", 0.60, 3.0, 2.0, day1),
            ("asc-nfl-chi-det-2026-11-22-neg-3pt5", 0.45, 3.0, -3.0, day1),
            ("aec-nba-den-ind-2026-11-23", 0.25, 2.0, -2.0, day2),
            ("aec-nba-lal-bos-2026-11-23", 0.55, 3.0, 2.5, day2),
        ]
        for i, (market, entry, cost, pnl, closed) in enumerate(rows):
            db.add(Position(id=f"p{i}", source_trader_wallet=WALLET, us_market_id=market, outcome="Yes", side="BUY",
                            quantity_held=0, entry_price=entry, entry_cost_usd=cost, pnl_usd=pnl, status="CLOSED",
                            is_live=True, opened_at=closed - timedelta(hours=3), closed_at=closed))
        db.add(Position(id="open", source_trader_wallet=WALLET, us_market_id="aec-nba-x-y-2026-11-24", outcome="Yes",
                        side="BUY", quantity_held=5, entry_price=0.5, entry_cost_usd=2.5, pnl_usd=0, status="OPEN",
                        is_live=True, opened_at=NOW))
        db.commit()
        stats = sport_stats(db)
        nfl, nba = stats["sports"]["nfl"], stats["sports"]["nba"]
        self.assertEqual((nfl["bets"], nfl["wins"], nfl["pnl"], nfl["roi_pct"]), (2, 1, -1.0, -16.7))
        self.assertEqual(nfl["by_type"]["spread"]["pnl"], -3.0)
        self.assertEqual(nfl["by_type"]["moneyline"]["win_rate_pct"], 100)
        self.assertEqual(nba["by_price"][0]["label"], "Under 30¢")
        self.assertEqual(nba["by_price"][0]["pnl"], -2.0)
        self.assertEqual(nba["open_positions"], 1)
        self.assertEqual(stats["daily"], [
            {"date": "2026-11-22", "nba": 0.0, "nfl": -1.0, "running": {"nba": 0.0, "nfl": -1.0}},
            {"date": "2026-11-23", "nba": 0.5, "nfl": 0.0, "running": {"nba": 0.5, "nfl": -1.0}},
        ])


class CandidateScoreTests(unittest.TestCase):
    def test_candidates_are_scored_on_their_own_bets_and_live_trader_skipped(self):
        from unittest import mock
        from app.models.audit import ResearchTrader

        db = _db()
        live = "0x" + "a" * 40
        db.add_all([
            ResearchTrader(wallet=live, nickname="live-guy", active=True),
            ResearchTrader(wallet="0x" + "b" * 40, nickname="cand", active=True),
            ResearchTrader(wallet="0x" + "c" * 40, nickname="stopped", active=False),
        ])
        db.commit()
        seen = []

        def fake_his(db_, client, wallet, now):
            seen.append(wallet)
            return {"bets": 12, "after_fee_cents": 1.0}

        with mock.patch.object(tr, "his_clv", fake_his):
            out = tr._candidate_scores(db, None, NOW, {live})
        self.assertEqual(seen, ["0x" + "b" * 40])
        self.assertEqual(out, [{"wallet": "0x" + "b" * 40, "nickname": "cand", "bets": 12, "after_fee_cents": 1.0}])

    def test_a_failed_fetch_shows_an_error_card(self):
        from unittest import mock
        from app.models.audit import ResearchTrader

        db = _db()
        db.add(ResearchTrader(wallet="0x" + "b" * 40, nickname="cand", active=True))
        db.commit()

        def boom(*a, **k):
            raise httpx.ConnectError("down")

        with mock.patch.object(tr, "his_clv", boom):
            (card,) = tr._candidate_scores(db, None, NOW, set())
        self.assertIn("error", card)


if __name__ == "__main__":
    unittest.main()
