"""Close positions. Paper positions close locally. Live positions are sold on Polymarket US first."""

import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.order import Fill, Position

FILL_TYPES = {"EXECUTION_TYPE_FILL", "EXECUTION_TYPE_PARTIAL_FILL"}


def _is_no(outcome: str | None) -> bool:
    return (outcome or "").strip().casefold() in {"no", "n"}


def _client():
    from app.adapters.polymarket_us import PolymarketUSClient
    from app.config import settings

    key_id = (settings.polymarket_key_id or "").strip()
    secret = (settings.polymarket_secret_key or "").strip()
    if not key_id or not secret:
        return None
    return PolymarketUSClient(key_id, secret)


def _sold(response: dict) -> tuple[float, float | None]:
    shares_total = 0.0
    notional = 0.0
    for execution in response.get("executions") or []:
        if execution.get("type") not in FILL_TYPES:
            continue
        try:
            shares = float(execution.get("lastShares") or 0)
            price = float((execution.get("lastPx") or {}).get("value"))
        except (TypeError, ValueError):
            continue
        if shares > 0:
            shares_total += shares
            notional += shares * price
    return shares_total, (notional / shares_total if shares_total else None)


def _remaining(client, slug: str) -> float | None:
    try:
        payload = client.get_positions(slug)
    except Exception:
        return None
    entry = (payload.get("positions") or {}).get(slug)
    if not entry:
        return 0.0
    try:
        return abs(float(entry.get("netPositionDecimal") or entry.get("netPosition") or 0))
    except (TypeError, ValueError):
        return None


def _mark_closed(db: Session, position: Position, exit_price: float, order_ref: str, now: datetime) -> dict:
    exit_value = (position.quantity_held or 0) * exit_price
    pnl = exit_value - (position.entry_cost_usd or 0)
    db.add(
        Fill(
            id=str(uuid.uuid4()),
            order_request_id=order_ref,
            us_market_id=position.us_market_id,
            outcome=position.outcome,
            side="SELL" if (position.side or "BUY").upper() == "BUY" else "BUY",
            quantity=position.quantity_held,
            fill_price=exit_price,
            fill_amount_usd=exit_value,
            is_partial="no",
            filled_at=now,
        )
    )
    position.status = "CLOSED"
    position.closed_at = now
    position.current_price = exit_price
    position.current_value_usd = exit_value
    position.pnl_usd = pnl
    return {
        "position_id": position.id,
        "market": position.us_market_id,
        "live": bool(position.is_live),
        "exit_price": exit_price,
        "pnl": pnl,
        "status": "closed",
    }


def close_paper(db: Session, position: Position, price: float | None = None) -> dict:
    exit_price = price if price is not None else (position.current_price or position.entry_price or 0)
    result = _mark_closed(db, position, exit_price, f"paper_close_{position.id}", datetime.utcnow())
    db.commit()
    return result


def close_live_market(db: Session, slug: str, positions: list[Position], client=None) -> list[dict]:
    """Sell everything held in one Polymarket US market, then update matching local positions."""
    client = client if client is not None else _client()
    if client is None:
        return [_failed(p, "Polymarket US keys are not configured") for p in positions]

    from app.adapters.polymarket_us import PolymarketUSError

    try:
        response = client.close_position(slug)
    except PolymarketUSError as exc:
        return [_failed(p, f"Polymarket US refused the close ({exc.status_code}): {exc}") for p in positions]
    except Exception:
        remaining = _remaining(client, slug)
        if remaining == 0:
            return _close_all_local(db, positions, None, "close_unknown", "closed (confirmed by position check)")
        return [_failed(p, "Close request did not return. Check Polymarket before retrying.") for p in positions]

    sold_qty, avg_yes = _sold(response)
    remaining = _remaining(client, slug)
    order_ref = f"close_{response.get('id') or slug}"

    if remaining == 0:
        return _close_all_local(db, positions, avg_yes, order_ref, "closed")

    if sold_qty > 0:
        held = sum(p.quantity_held or 0 for p in positions) or 1
        keep_ratio = max(0.0, 1 - sold_qty / held)
        for p in positions:
            p.quantity_held = (p.quantity_held or 0) * keep_ratio
            p.entry_cost_usd = (p.entry_cost_usd or 0) * keep_ratio
        db.commit()
        return [
            _failed(p, f"Only part sold ({sold_qty:g} contracts). The rest is still open.", "partial")
            for p in positions
        ]

    if remaining is None:
        return [_failed(p, "Close sent but the result could not be confirmed. Check Polymarket.") for p in positions]
    return [_failed(p, "Nobody bought at a usable price. Position is still open.") for p in positions]


def _close_all_local(db, positions, avg_yes, order_ref, label) -> list[dict]:
    now = datetime.utcnow()
    results = []
    for p in positions:
        if avg_yes is None:
            exit_price = p.current_price or p.entry_price or 0
        else:
            exit_price = round(1 - avg_yes, 4) if _is_no(p.outcome) else avg_yes
        result = _mark_closed(db, p, exit_price, order_ref, now)
        result["status"] = label
        results.append(result)
    db.commit()
    return results


def _failed(position: Position, message: str, status: str = "failed") -> dict:
    return {
        "position_id": position.id,
        "market": position.us_market_id,
        "live": bool(position.is_live),
        "status": status,
        "error": message,
    }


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


def _us_qty(entry: dict | None) -> float:
    if not entry:
        return 0.0
    return abs(_amount(entry.get("netPositionDecimal")) or 0)


def exit_price_from_resolution(resolution: dict, quantity: float) -> float | None:
    after = resolution.get("afterPosition") or {}
    if _us_qty(after) > 1e-6:
        return None
    before = resolution.get("beforePosition") or {}
    qty = _us_qty(before) or abs(quantity or 0)
    payout = _amount(before.get("cashValue"))
    if qty <= 0:
        return 0.0
    if payout is None:
        return 0.0
    price = payout / qty
    if price >= 0.8:
        return 1.0
    if price <= 0.2:
        return 0.0
    return round(price, 4)


def load_resolutions(client, slugs: list[str]) -> dict[str, dict]:
    wanted = {slug for slug in slugs if slug}
    if client is None or not wanted:
        return {}
    try:
        payload = client.get_activities(
            types="ACTIVITY_TYPE_POSITION_RESOLUTION",
            limit=50,
        )
    except Exception:
        return {}
    found: dict[str, dict] = {}
    for activity in payload.get("activities") or []:
        if not isinstance(activity, dict):
            continue
        resolution = activity.get("positionResolution") or {}
        slug = resolution.get("marketSlug")
        if slug in wanted and slug not in found:
            found[slug] = resolution
    return found


def reconcile_settled_live_positions(
    db: Session,
    us_positions: dict[str, dict],
    client=None,
) -> list[dict]:
    """Close live copies that Polymarket US has already settled or dropped."""
    live = db.query(Position).filter_by(status="OPEN", is_live=True).all()
    if not live:
        return []
    client = client if client is not None else _client()
    resolutions = load_resolutions(client, [p.us_market_id for p in live])
    results = []
    now = datetime.utcnow()
    for position in live:
        if _us_qty(us_positions.get(position.us_market_id)) > 1e-6:
            continue
        resolution = resolutions.get(position.us_market_id)
        exit_price = (
            exit_price_from_resolution(resolution, position.quantity_held or 0)
            if resolution
            else None
        )
        if exit_price is None:
            last = position.current_price
            if last is not None and last >= 0.95:
                exit_price = 1.0
            elif last is not None and last <= 0.05:
                exit_price = 0.0
            else:
                exit_price = last if last is not None else 0.0
        result = _mark_closed(
            db,
            position,
            exit_price,
            f"settle_{position.us_market_id}",
            now,
        )
        result["status"] = "closed (settled)"
        results.append(result)
    if results:
        db.commit()
    return results


def close_positions(db: Session, positions: list[Position], paper_price: float | None = None, client=None) -> list[dict]:
    results = []
    live_by_market: dict[str, list[Position]] = defaultdict(list)
    for p in positions:
        if p.is_live:
            live_by_market[p.us_market_id].append(p)
        else:
            results.append(close_paper(db, p, paper_price))
    for slug, group in live_by_market.items():
        results.extend(close_live_market(db, slug, group, client=client))
    return results
