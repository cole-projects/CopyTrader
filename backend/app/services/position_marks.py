"""Mark open positions from Polymarket US. Does not place orders."""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.models.order import Fill, Position

# Trades placed on Polymarket, rather than copied from a watched wallet.
MANUAL_WALLET = "polymarket"

US_GATEWAY = "https://gateway.polymarket.us"
CACHE_TTL_SECONDS = 3.0
PORTFOLIO_PAGES = 5
_QUOTE_CACHE: dict[str, tuple[float, dict]] = {}
_PORTFOLIO = {"at": 0.0, "rows": None, "complete": False}
_CACHE_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UsPortfolio:
    """US book snapshot. complete is False unless pagination finished with holdings or eof."""

    rows: dict[str, dict]
    complete: bool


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


def _is_no(outcome: str | None, slug: str | None = None) -> bool:
    from app.services.position_closer import held_no_outcome

    return held_no_outcome(outcome, slug)


def outcome_mark(
    outcome: str | None,
    best_bid: float | None,
    best_ask: float | None,
    slug: str | None = None,
) -> float | None:
    if best_bid is not None and best_ask is not None:
        yes = (best_bid + best_ask) / 2
    elif best_bid is not None:
        yes = best_bid
    elif best_ask is not None:
        yes = best_ask
    else:
        return None
    price = (1 - yes) if _is_no(outcome, slug) else yes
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


def live_entry_cost(entry: dict, quantity: float) -> float | None:
    """Polymarket's own cost for this lot (includes the entry fee), split by share of the US position.

    Live positions use this so "spent" matches the Polymarket app to the cent; shares x fill price
    leaves out the fee Polymarket charges on the buy.
    """
    us_cost = _amount(entry.get("cost"))
    us_qty = abs(_amount(entry.get("netPositionDecimal")) or 0)
    local_qty = abs(quantity or 0)
    if us_cost is None or us_cost <= 0 or local_qty <= 0:
        return None
    share = min(local_qty / us_qty, 1.0) if us_qty else 1.0
    return round(us_cost * share, 4)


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
    # Spent comes from the position (live lots already carry Polymarket's fee-inclusive cost,
    # see live_entry_cost); fall back to Polymarket `cost` only when we have none.
    if entry_cost is not None:
        cost = entry_cost
    elif us_cost is not None:
        cost = us_cost * share
    else:
        cost = 0
    return round(value / local_qty, 4), value, value - cost


def _us_client():
    from app.adapters.polymarket_us import PolymarketUSClient
    from app.config import settings

    key_id = (settings.polymarket_key_id or "").strip()
    secret = (settings.polymarket_secret_key or "").strip()
    if not key_id or not secret:
        return None
    return PolymarketUSClient(key_id, secret)


def load_us_portfolio(client=None) -> UsPortfolio | None:
    """Fetch the US book. None means the request failed; do not treat that as empty."""
    use_cache = client is None
    now = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            cached = _PORTFOLIO["rows"]
            if cached is not None and now - _PORTFOLIO["at"] < CACHE_TTL_SECONDS:
                return UsPortfolio(cached, bool(_PORTFOLIO.get("complete")))
    client = client if client is not None else _us_client()
    if client is None:
        return None
    rows: dict[str, dict] = {}
    cursor = None
    saw_eof = False
    next_cursor = None
    try:
        for _ in range(PORTFOLIO_PAGES):
            payload = client.get_positions(cursor=cursor)
            chunk = payload.get("positions") or {}
            if isinstance(chunk, dict):
                rows.update(chunk)
            next_cursor = payload.get("nextCursor")
            if payload.get("eof") is True:
                saw_eof = True
                next_cursor = None
                break
            if not next_cursor:
                break
            cursor = next_cursor
    except Exception:
        logger.warning("US portfolio marks failed", exc_info=True)
        return None
    # An empty page without eof can be a glitch; do not close lots from it.
    complete = saw_eof or (bool(rows) and not next_cursor)
    if use_cache:
        with _CACHE_LOCK:
            _PORTFOLIO["at"] = time.monotonic()
            _PORTFOLIO["rows"] = rows
            _PORTFOLIO["complete"] = complete
    return UsPortfolio(rows, complete)


def load_us_positions(client=None) -> dict[str, dict] | None:
    snapshot = load_us_portfolio(client=client)
    if snapshot is None:
        return None
    return snapshot.rows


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


def reported_account_value(
    buying_power: float | None,
    position_marks: float | None = None,
    asset_notional: float | None = None,
) -> tuple[float | None, float | None]:
    """Portfolio total and available cash, matching the Polymarket app.

    The app's large number is available cash plus the current value of open
    positions. Available cash is buying power. currentBalance is higher
    because it still includes funds that are reserved or unsettled, so it is
    not the number on that screen. A zero assetNotional does not mean the
    positions are worthless; their value is the sum of position marks.
    """
    if buying_power is None:
        return None, None
    available = float(buying_power)
    if position_marks is not None:
        holdings = float(position_marks)
    elif asset_notional:
        holdings = float(asset_notional)
    else:
        holdings = 0.0
    return available + holdings, available


def _net_quantity(entry: dict) -> float:
    raw = entry.get("netPositionDecimal")
    if raw in (None, ""):
        raw = entry.get("netPosition")
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def _opened_at(entry: dict) -> datetime | None:
    raw = entry.get("updateTime")
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _manual_id(db: Session, slug: str) -> str:
    base = f"pm_{slug}"[:240]
    row = db.query(Position).filter_by(id=base).first()
    if row is None or row.status == "OPEN":
        return base
    return f"{base}_{int(time.time())}"[:250]


def _add_manual_fill(
    db: Session,
    position_id: str,
    slug: str,
    outcome: str,
    side: str,
    quantity: float,
    fill_price: float,
    fill_amount_usd: float,
    filled_at: datetime,
) -> None:
    db.add(
        Fill(
            id=f"manual_{position_id}_{uuid.uuid4().hex[:12]}"[:250],
            order_request_id=f"manual_{position_id}",
            us_market_id=slug,
            outcome=outcome,
            side=side,
            quantity=quantity,
            fill_price=fill_price,
            fill_amount_usd=fill_amount_usd,
            is_partial="no",
            filled_at=filled_at,
        )
    )


def _positions_for_slug(client, slug: str) -> dict:
    try:
        return client.get_positions(market_slug=slug)
    except TypeError:
        return client.get_positions(slug=slug)


def _trusted_holdings(db: Session, client, rows: dict[str, dict]) -> dict[str, dict] | None:
    """Refuse a blank book that would close every live lot unless each slug is rechecked."""
    if rows:
        return rows
    open_live = db.query(Position).filter_by(status="OPEN", is_live=True).all()
    if not open_live:
        return rows
    if client is None:
        return None
    confirmed: dict[str, dict] = {}
    for position in open_live:
        slug = position.us_market_id
        if not slug:
            continue
        try:
            payload = _positions_for_slug(client, slug)
        except Exception:
            logger.warning("US position recheck failed for %s", slug, exc_info=True)
            return None
        chunk = payload.get("positions") or {}
        if isinstance(chunk, dict) and chunk:
            confirmed.update(chunk)
    return confirmed


def adopt_exchange_positions(db: Session, us_positions: dict[str, dict] | None) -> int:
    """Add Polymarket holdings that this app did not copy, and grow a copied lot when the account holds more."""
    if not us_positions:
        return 0
    added = 0
    changed = False
    now = datetime.utcnow()
    for slug, entry in us_positions.items():
        if not slug or not isinstance(entry, dict):
            continue
        signed = _net_quantity(entry)
        qty = abs(signed)
        if qty <= 1e-6:
            continue
        meta = entry.get("marketMetadata") or {}
        outcome = (meta.get("outcome") or "").strip() or ("No" if signed < 0 else "Yes")
        cost = _amount(entry.get("cost"))
        if cost is None:
            cost = _amount(entry.get("cashValue")) or 0.0
        entry_price = round(cost / qty, 4) if qty else 0.0
        side = "BUY" if signed >= 0 else "SELL"
        opened_at = _opened_at(entry) or now
        existing = (
            db.query(Position)
            .filter_by(status="OPEN", is_live=True, us_market_id=slug)
            .all()
        )
        if not existing:
            position_id = _manual_id(db, slug)
            db.add(
                Position(
                    id=position_id,
                    source_trader_wallet=MANUAL_WALLET,
                    us_market_id=slug,
                    outcome=outcome,
                    side=side,
                    quantity_held=qty,
                    entry_price=entry_price,
                    current_price=entry_price,
                    entry_cost_usd=cost,
                    current_value_usd=_amount(entry.get("cashValue")) or cost,
                    status="OPEN",
                    is_live=True,
                    opened_at=opened_at,
                )
            )
            _add_manual_fill(
                db,
                position_id,
                slug,
                outcome,
                side,
                qty,
                entry_price,
                cost,
                opened_at,
            )
            added += 1
            changed = True
            continue
        if len(existing) != 1:
            continue
        row = existing[0]
        held = row.quantity_held or 0
        if qty > held + 1e-6:
            extra_qty = qty - held
            extra_cost = cost - (row.entry_cost_usd or 0)
            extra_price = (
                round(extra_cost / extra_qty, 4) if extra_qty and extra_cost > 0 else entry_price
            )
            _add_manual_fill(
                db,
                row.id,
                slug,
                outcome or row.outcome,
                row.side or side,
                extra_qty,
                extra_price,
                extra_cost if extra_cost > 0 else extra_qty * extra_price,
                now,
            )
            row.quantity_held = qty
            row.entry_cost_usd = cost
            row.entry_price = entry_price
            if outcome:
                row.outcome = outcome
            changed = True
    if changed:
        db.flush()
    return added


def sync_exchange_holdings(
    db: Session,
    client=None,
    us_positions: dict[str, dict] | None = None,
    complete: bool | None = None,
) -> dict:
    """Adopt manual US lots, then close lots that left a trusted complete snapshot."""
    from app.services.position_closer import reconcile_settled_live_positions

    if us_positions is None:
        snapshot = load_us_portfolio(client=client)
        if snapshot is None:
            logger.warning("US holdings fetch failed; skipping adopt/reconcile")
            return {"status": "fetch_failed", "adopted": 0, "closed": [], "complete": False}
        us_positions = snapshot.rows
        complete = snapshot.complete
    elif complete is None:
        complete = True
    if client is None:
        client = _us_client()

    if not complete:
        logger.warning("US holdings snapshot incomplete; adopting visible lots only")
        adopted = adopt_exchange_positions(db, us_positions)
        if adopted:
            db.commit()
        return {
            "status": "incomplete",
            "adopted": adopted,
            "closed": [],
            "complete": False,
        }

    trusted = _trusted_holdings(db, client, us_positions)
    if trusted is None:
        logger.warning("Could not confirm US holdings; not closing open lots")
        adopted = adopt_exchange_positions(db, us_positions)
        if adopted:
            db.commit()
        return {
            "status": "unconfirmed",
            "adopted": adopted,
            "closed": [],
            "complete": False,
        }

    adopted = adopt_exchange_positions(db, trusted)
    closed = reconcile_settled_live_positions(db, trusted, client=client)
    if adopted and not closed:
        db.commit()
    return {
        "status": "ok",
        "adopted": adopted,
        "closed": closed,
        "complete": True,
    }


def refresh_open_marks(
    db: Session,
    us_positions: dict[str, dict] | None = None,
    markets: dict[str, dict] | None = None,
    client=None,
) -> dict[str, dict]:
    """Write live marks onto open positions. Returns id -> title and P&L."""
    fetched_live = False
    snapshot_complete = False
    if us_positions is None:
        loaded = load_us_portfolio(client=client)
        if loaded is None:
            us_positions = {}
        else:
            us_positions = loaded.rows
            snapshot_complete = loaded.complete
            fetched_live = True
    if fetched_live:
        sync_exchange_holdings(
            db,
            client=client,
            us_positions=us_positions,
            complete=snapshot_complete,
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
            if position.is_live:
                us_cost = live_entry_cost(entry, position.quantity_held or 0)
                if us_cost is not None and us_cost != position.entry_cost_usd:
                    position.entry_cost_usd = us_cost
                    changed = True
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
                    slug,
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
