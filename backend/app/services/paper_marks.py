"""Mark paper positions from live Polymarket prices. Does not place orders."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.models.paper_trading import PaperAccount, PaperPosition
from app.services.close_number import assign_close_number

CLOB_API = "https://clob.polymarket.com"
GAMMA_API = "https://gamma-api.polymarket.com"
CACHE_TTL_SECONDS = 5.0
logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.Lock()
_MARK_LOCK = threading.Lock()
_MARKET_CACHE: dict[str, tuple[float, dict | None]] = {}
_TITLE_CACHE: dict[str, tuple[float, str | None]] = {}


def _norm(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def quotes_from_market(market: dict | None) -> dict[str, dict]:
    """Map outcome name -> {price, closed} from a CLOB market payload."""
    if not isinstance(market, dict):
        return {}
    closed = bool(market.get("closed"))
    quotes: dict[str, dict] = {}
    for token in market.get("tokens") or []:
        if not isinstance(token, dict):
            continue
        outcome = (token.get("outcome") or "").strip()
        if not outcome:
            continue
        try:
            price = float(token.get("price"))
        except (TypeError, ValueError):
            continue
        if price < 0:
            continue
        quotes[_norm(outcome)] = {"price": price, "closed": closed, "outcome": outcome}
    return quotes


def fetch_clob_market(condition_id: str) -> dict | None:
    cid = (condition_id or "").strip()
    if not cid:
        return None
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _MARKET_CACHE.get(cid)
        if hit and now - hit[0] < CACHE_TTL_SECONDS:
            return hit[1]
    try:
        response = httpx.get(f"{CLOB_API}/markets/{cid}", timeout=8.0)
    except httpx.HTTPError as exc:
        logger.warning("Paper mark lookup failed for %s: %s", cid, exc)
        market = None
    else:
        market = response.json() if response.status_code == 200 else None
        if not isinstance(market, dict):
            market = None
    with _CACHE_LOCK:
        _MARKET_CACHE[cid] = (time.monotonic(), market)
    return market


def condition_id_for_title(title: str) -> str | None:
    wanted = _norm(title)
    if not wanted:
        return None
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _TITLE_CACHE.get(wanted)
        if hit and now - hit[0] < 60.0:
            return hit[1]
    cid = None
    try:
        response = httpx.get(
            f"{GAMMA_API}/public-search",
            params={"q": title},
            timeout=8.0,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        payload = {}
    rows = []
    if isinstance(payload, dict):
        rows.extend(payload.get("markets") or [])
        for event in payload.get("events") or []:
            if isinstance(event, dict):
                rows.extend(event.get("markets") or [])
    for market in rows:
        if not isinstance(market, dict):
            continue
        label = market.get("question") or market.get("groupItemTitle") or market.get("title") or ""
        if _norm(label) != wanted:
            continue
        cid = (market.get("conditionId") or market.get("condition_id") or "").strip() or None
        if cid:
            break
    with _CACHE_LOCK:
        _TITLE_CACHE[wanted] = (time.monotonic(), cid)
    return cid


def fetch_quotes(condition_ids: list[str], titles: list[str] | None = None) -> dict[str, dict[str, dict]]:
    """Return quotes keyed by condition id and by market title."""
    quotes: dict[str, dict[str, dict]] = {}
    ids = [cid for cid in dict.fromkeys(condition_ids) if cid]
    title_to_id: dict[str, str] = {}
    for title in dict.fromkeys(titles or []):
        cid = condition_id_for_title(title)
        if cid:
            title_to_id[title] = cid
            if cid not in ids:
                ids.append(cid)

    markets: dict[str, dict | None] = {}
    if ids:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for cid, market in zip(ids, pool.map(fetch_clob_market, ids)):
                markets[cid] = market

    for cid, market in markets.items():
        token_quotes = quotes_from_market(market)
        if token_quotes:
            quotes[cid] = token_quotes
            question = (market or {}).get("question") or ""
            if question:
                quotes[question] = token_quotes
    for title, cid in title_to_id.items():
        if cid in quotes:
            quotes[title] = quotes[cid]
    return quotes


def _quote_for(position: PaperPosition, quotes: dict[str, dict[str, dict]]) -> dict | None:
    outcome = _norm(position.outcome or "Yes")
    for key in (position.condition_id or "", position.market or ""):
        token_quotes = quotes.get(key) or {}
        found = token_quotes.get(outcome)
        if found:
            return found
    return None


def _fallback_price(position: PaperPosition, fallback: dict | None) -> float | None:
    if not fallback:
        return None
    outcome = (position.outcome or "").strip()
    for key in (
        ((position.condition_id or "").strip(), outcome),
        ((position.market or "").strip(), outcome),
    ):
        if key in fallback:
            return fallback[key]
    return None


def mark_paper_positions(
    db: Session,
    quotes: dict[str, dict[str, dict]] | None = None,
    fallback: dict | None = None,
    settle_closed: bool = True,
) -> dict:
    """Write live marks onto open paper lots. Settles resolved markets."""
    with _MARK_LOCK:
        positions = db.query(PaperPosition).filter_by(status="OPEN").all()
        if not positions:
            return {"open_positions": 0, "settled": 0, "unrealized_pnl": 0.0}

        if quotes is None:
            quotes = fetch_quotes(
                [p.condition_id for p in positions if p.condition_id],
                [p.market for p in positions if not p.condition_id],
            )

        account = db.query(PaperAccount).filter_by(id="singleton").first()
        now = datetime.utcnow()
        unrealized = 0.0
        settled = 0
        changed = False
        for position in positions:
            quote = _quote_for(position, quotes)
            price = quote["price"] if quote else _fallback_price(position, fallback)
            if price is None:
                unrealized += position.unrealized_pnl or 0.0
                continue
            value = (position.quantity or 0.0) * price
            pnl = value - (position.entry_cost or 0.0)
            position.current_price = price
            position.current_value = value
            position.unrealized_pnl = pnl
            changed = True
            if settle_closed and quote and quote.get("closed"):
                position.status = "CLOSED"
                position.closed_at = now
                assign_close_number(db, position)
                if account:
                    account.realized_pnl = (account.realized_pnl or 0.0) + pnl
                    account.current_balance = (account.current_balance or 0.0) + value
                settled += 1
            else:
                unrealized += pnl
        if account:
            account.unrealized_pnl = unrealized
        if changed:
            db.commit()
        return {
            "open_positions": len(positions) - settled,
            "settled": settled,
            "unrealized_pnl": unrealized,
        }
