"""Mark open positions from Polymarket US. Does not place orders."""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy.orm import Session

from app.models.order import Position

US_GATEWAY = "https://gateway.polymarket.us"
CACHE_TTL_SECONDS = 3.0
_QUOTE_CACHE: dict[str, tuple[float, dict]] = {}
_PORTFOLIO = {"at": 0.0, "rows": None}
_CACHE_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def _amount(value) -> float | None:
    if isinstance(value, dict) and value.get("value") not in (None, ""):
        try:
            return float(value["value"])
        except (TypeError, ValueError):
            return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _is_no(outcome: str | None) -> bool:
    return (outcome or "").strip().casefold() in {"no", "n"}


def outcome_mark(
    outcome: str | None,
    best_bid: float | None,
    best_ask: float | None,
) -> float | None:
    if best_bid is not None and best_ask is not None:
        yes = (best_bid + best_ask) / 2
    elif best_bid is not None:
        yes = best_bid
    elif best_ask is not None:
        yes = best_ask
    else:
        return None
    price = (1 - yes) if _is_no(outcome) else yes
    if price < 0 or price > 1:
        return None
    return round(price, 4)


def display_title(meta: dict | None, fallback: str = "") -> str:
    meta = meta or {}
    title = (meta.get("title") or "").strip()
    outcome = (meta.get("outcome") or "").strip()
    if title and outcome:
        return f"{title} · {outcome}"
    return title or fallback


def mark_from_portfolio(
    entry: dict,
    quantity: float,
    entry_cost: float | None = None,
) -> tuple[float, float, float] | None:
    cash = _amount(entry.get("cashValue"))
    us_cost = _amount(entry.get("cost"))
    us_qty = abs(_amount(entry.get("netPositionDecimal")) or 0)
    local_qty = abs(quantity or 0)
    if cash is None or local_qty <= 0:
        return None
    share = local_qty / us_qty if us_qty else 1.0
    value = cash * share
    cost = us_cost * share if us_cost is not None else (entry_cost or 0)
    return round(value / local_qty, 4), value, value - cost


def _us_client():
    from app.adapters.polymarket_us import PolymarketUSClient
    from app.config import settings

    key_id = (settings.polymarket_key_id or "").strip()
    secret = (settings.polymarket_secret_key or "").strip()
    if not key_id or not secret:
        return None
    return PolymarketUSClient(key_id, secret)


def load_us_positions(client=None) -> dict[str, dict]:
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _PORTFOLIO["rows"]
        if cached is not None and now - _PORTFOLIO["at"] < CACHE_TTL_SECONDS:
            return cached
    client = client if client is not None else _us_client()
    if client is None:
        return None
    rows: dict[str, dict] = {}
    cursor = None
    try:
        for _ in range(5):
            payload = client.get_positions(cursor=cursor)
            chunk = payload.get("positions") or {}
            if isinstance(chunk, dict):
                rows.update(chunk)
            cursor = payload.get("nextCursor")
            if payload.get("eof") is True or not cursor:
                break
    except Exception:
        logger.warning("US portfolio marks failed", exc_info=True)
        return None
    with _CACHE_LOCK:
        _PORTFOLIO["at"] = time.monotonic()
        _PORTFOLIO["rows"] = rows
    return rows


def _cached_market(slug: str) -> dict | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _QUOTE_CACHE.get(slug)
        if hit and now - hit[0] < CACHE_TTL_SECONDS:
            return hit[1]
    return None


def _fetch_market(slug: str) -> dict | None:
    cached = _cached_market(slug)
    if cached is not None:
        return cached
    try:
        response = httpx.get(
            f"{US_GATEWAY}/v1/market/slug/{slug}",
            timeout=8.0,
        )
    except httpx.HTTPError as exc:
        logger.warning("US mark lookup failed for %s: %s", slug, exc)
        return None
    if response.status_code != 200:
        return None
    payload = response.json()
    market = payload.get("market") if isinstance(payload, dict) else None
    if not isinstance(market, dict):
        return None
    with _CACHE_LOCK:
        _QUOTE_CACHE[slug] = (time.monotonic(), market)
    return market


def load_markets(slugs: list[str]) -> dict[str, dict]:
    unique = [slug for slug in dict.fromkeys(slugs) if slug]
    found: dict[str, dict] = {}
    missing: list[str] = []
    for slug in unique:
        cached = _cached_market(slug)
        if cached is not None:
            found[slug] = cached
        else:
            missing.append(slug)
    if not missing:
        return found
    with ThreadPoolExecutor(max_workers=8) as pool:
        for slug, market in zip(missing, pool.map(_fetch_market, missing)):
            if market:
                found[slug] = market
    return found


def portfolio_value(cash: float | None, us_positions: dict[str, dict] | None = None) -> float | None:
    """Cash plus live position value, the number Polymarket labels Portfolio."""
    if cash is None:
        return None
    rows = us_positions if us_positions is not None else load_us_positions()
    if rows is None:
        return None
    marked = 0.0
    for entry in rows.values():
        value = _amount(entry.get("cashValue"))
        if value is not None:
            marked += value
    return cash + marked


def refresh_open_marks(
    db: Session,
    us_positions: dict[str, dict] | None = None,
    markets: dict[str, dict] | None = None,
    client=None,
) -> dict[str, dict]:
    """Write live marks onto open positions. Returns id -> title and P&L."""
    fetched_live = False
    if us_positions is None:
        loaded = load_us_positions(client=client)
        if loaded is None:
            us_positions = {}
        else:
            us_positions = loaded
            fetched_live = True
    if fetched_live:
        from app.services.position_closer import reconcile_settled_live_positions

        reconcile_settled_live_positions(
            db, us_positions, client=client
        )
    positions = db.query(Position).filter_by(status="OPEN").all()
    if not positions:
        return {}
    missing = [
        p.us_market_id
        for p in positions
        if p.us_market_id and p.us_market_id not in us_positions
    ]
    if markets is None and missing:
        markets = load_markets(missing)
    markets = markets or {}

    details: dict[str, dict] = {}
    changed = False
    for position in positions:
        slug = position.us_market_id
        entry = us_positions.get(slug)
        title = None
        pnl = None
        if entry:
            title = display_title(entry.get("marketMetadata"), slug or "")
            marked = mark_from_portfolio(
                entry,
                position.quantity_held or 0,
                position.entry_cost_usd,
            )
            if marked:
                price, value, pnl = marked
                position.current_price = price
                position.current_value_usd = value
                changed = True
        if pnl is None:
            market = markets.get(slug)
            if market:
                title = title or (
                    market.get("question") or market.get("title") or ""
                ).strip()
                price = outcome_mark(
                    position.outcome,
                    _amount(market.get("bestBidQuote")),
                    _amount(market.get("bestAskQuote")),
                )
                if price is not None:
                    position.current_price = price
                    position.current_value_usd = (
                        position.quantity_held or 0
                    ) * price
                    pnl = (position.current_value_usd or 0) - (
                        position.entry_cost_usd or 0
                    )
                    changed = True
        if title or pnl is not None:
            details[position.id] = {"title": title, "pnl": pnl}
    if changed:
        db.commit()
    return details
