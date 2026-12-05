"""Trader report: closing line value (CLV) score, and his P&L vs ours on the same bets.

CLV compares the price paid with the price right at game start (the "close"). Win/loss on a few dozen
bets is mostly luck; consistently buying below the close is skill that shows up much sooner. The close
is the international Polymarket price at game start (the market he trades), used for both him and us so
both are measured against the same fair price.

Score: like a credit score, 300-850, from the average CLV per bet in cents:
    score = 600 + 100 * avg_cents  (clamped)
    Great >= 750 (+1.5c or better) | Good 650-749 | Fair 550-649 (within 0.5c of the close) | Bad < 550

Slippage: for each copied bet that closed, what we made vs what the same stake would have made at his
price. The gap is what the delay cost.

Built in a background thread (network-heavy: one market + one price-history call per new bet) and
served from memory; closing prices are cached in the closing_prices table once the game has started.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from statistics import mean

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.order import Position
from app.models.report import ClosingPrice
from app.models.signal import CopyOpportunity, SourceTradeEvent
from app.models.trader import TrackedTrader
from app.services.clear_history import in_scoreboard, in_window, previous_windows, scoreboard_start_utc
from app.services.edge import fee_cents, game_key, summarize_edge
from app.services.realized_pnl import Reconciliations
from app.services.wallet_activity import DATA_API, _activity_rows, is_copyable_sports_trade, parse_trade_activity
from app.timefmt import iso_utc

logger = logging.getLogger(__name__)

CLOB = "https://clob.polymarket.com"
HTTP = {"User-Agent": "CopyTrader/report"}
HIS_DAYS = 14  # how far back his bets are scored
MAX_ACTIVITY_PAGES = 30  # 500 rows each; he makes ~1,000 sports trades a day
REFRESH_SECONDS = 30 * 60
MIN_BETS_FOR_CONFIDENCE = 30
EDGE_KEYS = ("bets", "games", "before_fee_cents", "after_fee_cents", "fee_cents", "low_cents", "high_cents",
             "beat_close_pct", "avg_clv_cents", "confident")


# ---------------------------------------------------------------- sports

SPORTS = ("nba", "nfl")
_LEAGUE = re.compile(r"(?:^|[-_/])(nba|nfl)(?:[-_/]|$)", re.I)


def sport_of(slug: str | None) -> str | None:
    found = _LEAGUE.search(slug or "")
    return found.group(1).casefold() if found else None


def bet_type(slug: str | None) -> str:
    """US slugs: aec- = game (moneyline), asc- = spread. International: '-spread-' in the slug."""
    text = (slug or "").casefold()
    if text.startswith("asc-") or "-spread" in text or re.search(r"-(?:pos|neg)-\d+pt\d+$", text):
        return "spread"
    return "moneyline"


def by_sport(bets: list[dict], summarize) -> dict:
    return {sport: summarize([b for b in bets if sport_of(b.get("market")) == sport]) for sport in SPORTS}


# ---------------------------------------------------------------- scoring

def _sport_clv(bets: list[dict]) -> dict:
    summary = summarize_clv(bets, {})
    return {k: summary[k] for k in EDGE_KEYS}


def summarize_clv(bets: list[dict], skipped: dict[str, int]) -> dict:
    """bets: [{"clv_cents": float, "entry": price, "market": slug, ...}] -> edge before/after fee.

    The trader score is the average cents per share vs the closing line after the Polymarket US
    taker fee at the entry price, with a 90% range by game (services/edge.py).
    """
    values = [b["clv_cents"] for b in bets]
    avg = mean(values) if values else None
    edge = summarize_edge(
        (game_key(b.get("market"), str(i)), b["clv_cents"], b["clv_cents"] - fee_cents(b.get("entry")))
        for i, b in enumerate(bets)
    )
    return {
        **edge,
        "avg_clv_cents": round(avg, 2) if avg is not None else None,
        "confident": len(values) >= MIN_BETS_FOR_CONFIDENCE,
        "skipped": skipped,
        "recent": sorted(bets, key=lambda b: b.get("game_start") or "", reverse=True)[:25],
    }


# ---------------------------------------------------------------- closing prices

def parse_game_start(raw) -> datetime | None:
    """CLOB game_start_time ("2026-11-24 01:15:00+00", ISO, or Z) -> naive UTC."""
    text = str(raw or "").strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00").replace(" ", "T", 1)
    if text.endswith(("+00", "-00")):
        text += ":00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def price_at(history: list[dict], ts: int) -> float | None:
    """Last price at or before ts from a CLOB prices-history list of {"t", "p"}."""
    best = None
    for point in history:
        try:
            when, price = int(point["t"]), float(point["p"])
        except (KeyError, TypeError, ValueError):
            continue
        if when <= ts:
            best = price
    return best


def fetch_close(client: httpx.Client, condition_id: str, outcome: str) -> tuple[str | None, datetime | None, float | None]:
    """(token_id, game_start, price at game start) from the international CLOB."""
    response = client.get(f"{CLOB}/markets/{condition_id}", timeout=10.0)
    market = response.json() if response.status_code == 200 else None
    if not isinstance(market, dict):
        return None, None, None
    start = parse_game_start(market.get("game_start_time"))
    wanted = outcome.strip().casefold()
    token = next(
        (str(t.get("token_id")) for t in market.get("tokens") or []
         if isinstance(t, dict) and str(t.get("outcome") or "").strip().casefold() == wanted),
        None,
    )
    if not (token and start):
        return token, start, None
    ts = int(start.replace(tzinfo=timezone.utc).timestamp())
    response = client.get(
        f"{CLOB}/prices-history",
        params={"market": token, "startTs": ts - 6 * 3600, "endTs": ts, "fidelity": 1},
        timeout=15.0,
    )
    history = (response.json() or {}).get("history") if response.status_code == 200 else None
    return token, start, price_at(history or [], ts)


def closing_price(db: Session, client: httpx.Client, condition_id: str, outcome: str,
                  now: datetime | None = None) -> tuple[datetime | None, float | None]:
    """(game_start, close) using the cache; only cached once the game has started."""
    row = db.get(ClosingPrice, (condition_id, outcome))
    if row is not None:
        return row.game_start, row.close_price
    now = now or datetime.utcnow()
    try:
        token, start, close = fetch_close(client, condition_id, outcome)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Closing price lookup failed for %s %s: %s", condition_id, outcome, exc)
        return None, None
    if start is not None and start + timedelta(minutes=5) <= now:
        db.add(ClosingPrice(condition_id=condition_id, outcome=outcome, token_id=token,
                            game_start=start, close_price=close, fetched_at=now))
        db.commit()
    return start, close


# ---------------------------------------------------------------- his bets

def fetch_his_buys(client: httpx.Client, wallet: str, since: datetime) -> list[dict]:
    """His NBA/NFL game-line buys since `since`, from public activity (newest first)."""
    buys: list[dict] = []
    cursor = None
    for _ in range(MAX_ACTIVITY_PAGES):
        params = {"user": wallet, "limit": 500}
        if cursor:
            params["cursor"] = cursor
        response = client.get(f"{DATA_API}/v2/activity", params=params, timeout=20.0)
        response.raise_for_status()
        rows, pagination = _activity_rows(response.json())
        oldest = None
        for row in rows:
            event = parse_trade_activity(row, wallet) if isinstance(row, dict) else None
            if not event:
                continue
            oldest = event["source_timestamp"]
            if event["side"] == "BUY" and is_copyable_sports_trade(event) and oldest >= since:
                buys.append(event)
        cursor = pagination.get("next_cursor")
        if (oldest is not None and oldest < since) or not (pagination.get("has_more") and cursor):
            break
    return buys


def group_pregame(buys: list[dict]) -> dict[tuple[str, str], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for event in buys:
        key = ((event.get("international_market_id") or "").strip(), (event.get("outcome") or "").strip())
        if key[0] and key[1]:
            groups.setdefault(key, []).append(event)
    return groups


def his_clv(db: Session, client: httpx.Client, wallet: str, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    since = now - timedelta(days=HIS_DAYS)
    skipped = {"in_game": 0, "not_started": 0, "no_price": 0}
    bets = []
    for (cid, outcome), rows in group_pregame(fetch_his_buys(client, wallet, since)).items():
        start, close = closing_price(db, client, cid, outcome, now)
        if start is None or start > now:
            skipped["not_started"] += 1
            continue
        pre = [r for r in rows if r["source_timestamp"] < start]
        if not pre:
            skipped["in_game"] += 1
            continue
        if close is None:
            skipped["no_price"] += 1
            continue
        shares = sum(r["quantity"] for r in pre)
        entry = sum(r["quantity"] * r["price"] for r in pre) / shares
        bets.append({
            "market": rows[0].get("slug") or rows[0].get("title"),
            "outcome": outcome,
            "entry": round(entry, 4),
            "close": round(close, 4),
            "clv_cents": round((close - entry) * 100, 2),
            "game_start": iso_utc(start),
        })
    summary = summarize_clv(bets, skipped)
    summary["window_days"] = HIS_DAYS
    summary["by_sport"] = by_sport(bets, _sport_clv)
    return summary


# ---------------------------------------------------------------- our copies

def copied_bets(db: Session, window: tuple[datetime, datetime] | None = None
                ) -> list[tuple[Position, CopyOpportunity, SourceTradeEvent | None]]:
    """Live positions (current scoreboard period, or `window`) with the opportunity and his trade they copied."""
    def keep(stamp):
        return in_window(stamp, *window) if window else in_scoreboard(stamp)

    positions = [p for p in db.query(Position).filter(Position.is_live.is_(True)).all() if keep(p.opened_at)]
    opps = {(o.us_market_id, o.first_fill_at): o for o in db.query(CopyOpportunity).all()}
    out = []
    for position in positions:
        opp = opps.get((position.us_market_id, position.opened_at))
        if opp is None:
            continue
        event = db.get(SourceTradeEvent, opp.source_trade_event_id) if opp.source_trade_event_id else None
        out.append((position, opp, event))
    return out


def our_clv(db: Session, client: httpx.Client, now: datetime | None = None,
            window: tuple[datetime, datetime] | None = None) -> dict:
    now = now or datetime.utcnow()
    skipped = {"in_game": 0, "not_started": 0, "no_price": 0}
    bets = []
    for position, opp, event in copied_bets(db, window):
        cid = (opp.international_market_id or "").strip()
        outcome = ((event.outcome if event else None) or "").strip()  # his outcome name (team)
        if not (cid and outcome and position.entry_price):
            skipped["no_price"] += 1
            continue
        start, close = closing_price(db, client, cid, outcome, now)
        if start is None or start > now:
            skipped["not_started"] += 1
            continue
        if position.opened_at is None or position.opened_at >= start:
            skipped["in_game"] += 1
            continue
        if close is None:
            skipped["no_price"] += 1
            continue
        bets.append({
            "market": position.us_market_id,
            "outcome": outcome,
            "entry": round(position.entry_price, 4),
            "his_entry": round(opp.source_price, 4) if opp.source_price else None,
            "close": round(close, 4),
            "clv_cents": round((close - position.entry_price) * 100, 2),
            "game_start": iso_utc(start),
        })
    summary = summarize_clv(bets, skipped)
    summary["by_sport"] = by_sport(bets, _sport_clv)
    return summary


def slippage_report(db: Session) -> dict:
    """His P&L vs ours on the same closed bets: what the same stake would have made at his price."""
    recs = Reconciliations.load(db)
    rows = []
    for position, opp, _event in copied_bets(db):
        if position.status == "OPEN":
            continue
        result = recs.result(position)  # Polymarket's figure once confirmed, the same one every page shows
        ours, his, cost, pnl = position.entry_price, opp.source_price, result.cost, result.pnl
        if not (result.confirmed or position.pnl_usd is not None) or not (ours and his and cost):
            continue
        shares = result.shares or cost / ours
        exit_per_share = (cost + pnl) / shares  # what each share returned, after any sell fee
        # Same money before fees, bought at his price; fees stay on both sides so they are not "delay".
        at_his = shares * ours / his * exit_per_share - cost
        rows.append({
            "market": position.us_market_id,
            "opened_at": iso_utc(position.opened_at),
            "our_price": round(ours, 4),
            "his_price": round(his, 4),
            "cents_worse": round((ours - his) * 100, 2),
            "stake": round(cost, 2),
            "our_pnl": round(pnl, 2),
            "recorded_pnl": round(result.recorded_pnl, 2),
            "pnl_source": result.source,
            "pnl_at_his_price": round(at_his, 2),
            "delay_cost": round(at_his - pnl, 2),
            "our_roi_pct": round(100 * pnl / cost, 1),
            "his_roi_pct": round(100 * (exit_per_share / his - 1), 1),
        })
    report = _slippage_totals(rows)
    report["recent"] = sorted(rows, key=lambda r: r["opened_at"] or "", reverse=True)[:30]
    report["by_sport"] = by_sport(rows, _slippage_totals)
    return report


def _slippage_totals(rows: list[dict]) -> dict:
    staked = sum(r["stake"] for r in rows)
    ours = sum(r["our_pnl"] for r in rows)
    at_his = sum(r["pnl_at_his_price"] for r in rows)
    return {
        "bets": len(rows),
        "staked": round(staked, 2),
        "our_pnl": round(ours, 2),
        "pnl_at_his_price": round(at_his, 2),
        "delay_cost": round(at_his - ours, 2),
        "our_roi_pct": round(100 * ours / staked, 1) if staked else None,
        "his_roi_pct": round(100 * at_his / staked, 1) if staked else None,
        "avg_cents_worse": round(mean(r["cents_worse"] for r in rows), 2) if rows else None,
        "worse_price_pct": round(100 * sum(r["cents_worse"] > 0 for r in rows) / len(rows)) if rows else None,
    }


# ---------------------------------------------------------------- snapshot

def _research_name(db: Session, wallet: str) -> str | None:
    """The paper-test nickname for a live wallet that has none of its own (e.g. ropetard)."""
    from app.models.audit import ResearchTrader

    row = db.query(ResearchTrader).filter(func.lower(ResearchTrader.wallet) == wallet.lower()).first()
    return row.nickname if row else None


def _candidate_scores(db: Session, client: httpx.Client, now: datetime, live_wallets: set[str]) -> list[dict]:
    """Every NBA/NFL pre-game bet each paper-test trader made in the window, at his own prices.

    Same score as the live trader's "His own bets" card, so candidates can be compared before they
    have many paper bets. Live traders are skipped (their own card already covers them).
    """
    from app.models.audit import ResearchTrader

    out = []
    for row in db.query(ResearchTrader).filter(ResearchTrader.active.is_(True)).all():
        if row.wallet.lower() in live_wallets:
            continue
        try:
            clv = his_clv(db, client, row.wallet, now)
        except httpx.HTTPError as exc:
            logger.warning("Trader report: activity fetch failed for %s: %s", row.wallet, exc)
            clv = {"error": "Could not load this trader's bets right now."}
        out.append({"wallet": row.wallet, "nickname": row.nickname, **clv})
    return out


def build_report(db: Session) -> dict:
    now = datetime.utcnow()
    with httpx.Client(headers=HTTP) as client:
        traders = []
        for trader in db.query(TrackedTrader).filter(TrackedTrader.is_active.is_(True)).all():
            try:
                clv = his_clv(db, client, trader.wallet_address, now)
            except httpx.HTTPError as exc:
                logger.warning("Trader report: activity fetch failed for %s: %s", trader.wallet_address, exc)
                clv = {"error": "Could not load this trader's bets right now."}
            nickname = trader.nickname or _research_name(db, trader.wallet_address)
            traders.append({"wallet": trader.wallet_address, "nickname": nickname, **clv})
        candidates = _candidate_scores(db, client, now, {t["wallet"].lower() for t in traders})
        ours = our_clv(db, client, now)
        previous = []
        for name, start, end in previous_windows():
            clv = our_clv(db, client, now, window=(start, end))
            clv.pop("recent", None)
            previous.append({"name": name, "start": iso_utc(start), "end": iso_utc(end), "us": clv})
    return {
        "generated_at": iso_utc(now),
        "since": iso_utc(scoreboard_start_utc()),
        "traders": traders,
        "candidates": candidates,
        "us": ours,
        "previous": previous,
        "slippage": slippage_report(db),
    }


_state: dict = {"report": None, "running": False, "error": None, "started": 0.0}
_lock = threading.Lock()


def _refresh(session_factory) -> None:
    db = session_factory()
    try:
        report = build_report(db)
        with _lock:
            _state.update(report=report, error=None)
    except Exception:
        logger.exception("Trader report refresh failed")
        with _lock:
            _state["error"] = "The report could not be built. It will retry shortly."
    finally:
        db.close()
        with _lock:
            _state["running"] = False


def snapshot(session_factory, force: bool = False) -> dict:
    """Current report; starts a background rebuild when missing, stale (30 min) or forced."""
    with _lock:
        stale = time.time() - _state["started"] > REFRESH_SECONDS
        if not _state["running"] and (force or _state["report"] is None or stale):
            _state.update(running=True, started=time.time())
            threading.Thread(target=_refresh, args=(session_factory,), daemon=True, name="trader-report").start()
        return {"report": _state["report"], "refreshing": _state["running"], "error": _state["error"]}
