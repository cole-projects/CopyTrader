"""Close positions. Paper positions close locally. Live positions are sold on Polymarket US first."""

import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.order import Fill, Position
from app.services.close_number import assign_close_number
from app.services.fees import net_exit_value

FILL_TYPES = {"EXECUTION_TYPE_FILL", "EXECUTION_TYPE_PARTIAL_FILL"}
# Floating-point leftovers at or below this are not a real tracked holding.
DUST_QTY = 1e-6


def _is_dust(quantity: float | None) -> bool:
    return abs(quantity or 0) <= DUST_QTY


def held_no_outcome(outcome: str | None, slug: str | None = None) -> bool:
    """True when this lot is the No / plus-spread side of a US Yes-priced market."""
    text = (outcome or "").strip().casefold()
    if text in {"no", "n"}:
        return True
    if text in {"yes", "y"}:
        return False
    slug_l = (slug or "").casefold()
    if text.startswith("+") and "-neg-" in slug_l:
        return True
    if text.startswith("-") and "-pos-" in slug_l:
        return True
    return False


def _is_no(outcome: str | None, slug: str | None = None) -> bool:
    return held_no_outcome(outcome, slug)


def unwrap_resolution(payload: dict | None) -> dict:
    if not payload:
        return {}
    nested = payload.get("positionResolution")
    if isinstance(nested, dict) and (
        nested.get("beforePosition") or nested.get("marketSlug") or nested.get("afterPosition")
    ):
        return nested
    return payload


def is_short_resolution(resolution: dict | None) -> bool:
    payload = unwrap_resolution(resolution)
    if "SHORT" in str(payload.get("side") or ""):
        return True
    before = payload.get("beforePosition") or {}
    signed = _amount(before.get("netPositionDecimal") or before.get("netPosition"))
    return signed is not None and signed < 0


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


def _sold_fee(response: dict) -> float | None:
    """Polymarket's commission on a close order, or None if the response doesn't report it."""
    total = None
    for execution in response.get("executions") or []:
        if execution.get("type") not in FILL_TYPES:
            continue
        fee = _amount(execution.get("commissionNotionalCollected"))
        if fee is not None:
            total = (total or 0.0) + fee
    return total


def _lot_fee(fee_total: float | None, lot_qty: float, total_qty: float) -> float | None:
    if fee_total is None:
        return None
    if total_qty <= 0:
        return 0.0
    return fee_total * (abs(lot_qty or 0) / total_qty)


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


def _mark_closed(
    db: Session,
    position: Position,
    exit_price: float,
    order_ref: str,
    now: datetime,
    exit_fee: float | None = None,
) -> dict:
    """exit_fee: Polymarket's real fee for this lot ($0 at settlement). None = estimate (2%)."""
    gross = (position.quantity_held or 0) * exit_price
    exit_value = net_exit_value(gross) if exit_fee is None else max(0.0, gross - exit_fee)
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
    close_number = assign_close_number(db, position)
    return {
        "position_id": position.id,
        "market": position.us_market_id,
        "live": bool(position.is_live),
        "exit_price": exit_price,
        "pnl": pnl,
        "close_number": close_number,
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

    local_held = sum(abs(p.quantity_held or 0) for p in positions)
    if _is_dust(local_held):
        remaining = _remaining(client, slug)
        if remaining is not None and remaining <= DUST_QTY:
            return _close_all_local(db, positions, None, f"dust_{slug}", "closed (dust)", fee_total=0.0)
        if remaining is not None and remaining > DUST_QTY:
            return [
                _failed(p, "Local qty is dust but Polymarket still shows a holding.")
                for p in positions
            ]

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
        return _close_all_local(
            db, positions, avg_yes, order_ref, "closed", fee_total=_sold_fee(response)
        )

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


def _close_all_local(db, positions, avg_yes, order_ref, label, fee_total: float | None = None) -> list[dict]:
    """fee_total: Polymarket's real commission for the whole close, split by lot size (None = estimate)."""
    now = datetime.utcnow()
    results = []
    total_qty = sum(abs(p.quantity_held or 0) for p in positions)
    for p in positions:
        if avg_yes is None:
            exit_price = p.current_price or p.entry_price or 0
        else:
            exit_price = (
                round(1 - avg_yes, 4) if _is_no(p.outcome, p.us_market_id) else avg_yes
            )
        fee = _lot_fee(fee_total, p.quantity_held or 0, total_qty)
        result = _mark_closed(db, p, exit_price, order_ref, now, exit_fee=fee)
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
    payload = unwrap_resolution(resolution)
    after = payload.get("afterPosition") or {}
    if _us_qty(after) > 1e-6:
        return None
    before = payload.get("beforePosition") or {}
    qty = _us_qty(before) or abs(quantity or 0)
    cash = _amount(before.get("cashValue"))
    realized = _amount(after.get("realized"))
    if realized is None:
        realized = _amount(before.get("realized"))
    if qty <= 0:
        return 0.0
    if cash is not None:
        price = cash / qty
        if price >= 0.8:
            return 1.0
        if price <= 0.2:
            if realized is not None and realized > 1e-9:
                return 1.0
            if is_short_resolution(payload) and (realized is None or abs(realized) < 1e-9):
                return None
            return 0.0
        return round(price, 4)
    if realized is not None and realized > 1e-9:
        return 1.0
    if is_short_resolution(payload):
        return None
    return 0.0


SELL_INTENTS = {"ORDER_INTENT_SELL_LONG", "ORDER_INTENT_SELL_SHORT"}
SELL_ACTIONS = {"ORDER_ACTION_SELL"}


def _activities(client, activity_type: str) -> list[dict]:
    if client is None:
        return []
    try:
        payload = client.get_activities(types=activity_type, limit=50)
    except Exception:
        return []
    rows = payload.get("activities") or []
    return [row for row in rows if isinstance(row, dict)]


def load_resolutions(client, slugs: list[str]) -> dict[str, dict]:
    wanted = {slug for slug in slugs if slug}
    found: dict[str, dict] = {}
    for activity in _activities(client, "ACTIVITY_TYPE_POSITION_RESOLUTION"):
        resolution = unwrap_resolution(activity)
        slug = resolution.get("marketSlug")
        if slug in wanted and slug not in found:
            found[slug] = resolution
    return found


def _our_order(trade: dict) -> dict:
    if not trade.get("isAggressor"):
        return {}
    order = trade.get("aggressor")
    if isinstance(order, dict) and (order.get("intent") or order.get("action") or order.get("side")):
        return order
    execution = trade.get("aggressorExecution") or {}
    nested = execution.get("order") if isinstance(execution, dict) else None
    return nested if isinstance(nested, dict) else {}


def is_exit_trade(trade: dict) -> bool:
    order = _our_order(trade)
    intent = order.get("intent") or ""
    action = order.get("action") or ""
    return action in SELL_ACTIONS or intent in SELL_INTENTS


def outcome_exit_price(trade: dict, outcome: str | None, slug: str | None = None) -> float | None:
    yes_price = _amount(trade.get("price"))
    if yes_price is None:
        return None
    if held_no_outcome(outcome, slug):
        return round(1 - yes_price, 4)
    return round(yes_price, 4)


def load_exit_prices(client, slugs: list[str], outcome_by_slug: dict[str, str | None]) -> dict[str, float]:
    wanted = {slug for slug in slugs if slug}
    found: dict[str, float] = {}
    for activity in _activities(client, "ACTIVITY_TYPE_TRADE"):
        trade = activity.get("trade") or {}
        slug = trade.get("marketSlug")
        if slug not in wanted or slug in found or not is_exit_trade(trade):
            continue
        price = outcome_exit_price(trade, outcome_by_slug.get(slug), slug)
        if price is not None:
            found[slug] = price
    return found


def _outcome_side(outcome: str | None, slug: str | None) -> str:
    return "NO" if held_no_outcome(outcome, slug) else "YES"


def load_exit_fees(client, slugs: list[str]) -> dict[tuple[str, str], tuple[float, float]]:
    """(slug, outcome side) -> (Polymarket sell commission $, shares sold) from recent trades."""
    wanted = {slug for slug in slugs if slug}
    fees: dict[tuple[str, str], list[float]] = {}
    seen: set[str] = set()
    for activity in _activities(client, "ACTIVITY_TYPE_TRADE"):
        trade = activity.get("trade") or {}
        for leg in ("aggressorExecution", "passiveExecution"):
            execution = trade.get(leg) or {}
            order = execution.get("order") or {}
            commission = _amount(execution.get("commissionNotionalCollected"))
            if commission is None or execution.get("id") in seen:
                continue  # the counterparty's leg carries no commission for us
            if order.get("action") not in SELL_ACTIONS and order.get("intent") not in SELL_INTENTS:
                continue
            slug = order.get("marketSlug")
            if slug not in wanted:
                continue
            seen.add(execution.get("id"))
            side = "NO" if order.get("outcomeSide") == "OUTCOME_SIDE_NO" else "YES"
            row = fees.setdefault((slug, side), [0.0, 0.0])
            row[0] += commission
            row[1] += _amount(execution.get("lastShares")) or 0.0
    return {key: (fee, shares) for key, (fee, shares) in fees.items()}


def _reduce_live_position(db: Session, position: Position, remaining: float, exit_price: float, now: datetime) -> dict:
    held = position.quantity_held or 0
    sold = max(0.0, held - remaining)
    if sold <= 1e-9:
        return {
            "position_id": position.id,
            "market": position.us_market_id,
            "live": True,
            "status": "unchanged",
        }
    ratio = remaining / held if held else 0.0
    db.add(
        Fill(
            id=str(uuid.uuid4()),
            order_request_id=f"us_sell_{position.id}",
            us_market_id=position.us_market_id,
            outcome=position.outcome,
            side="SELL",
            quantity=sold,
            fill_price=exit_price,
            fill_amount_usd=sold * exit_price,
            is_partial="yes",
            filled_at=now,
        )
    )
    position.quantity_held = remaining
    position.entry_cost_usd = (position.entry_cost_usd or 0) * ratio
    position.current_price = exit_price
    position.current_value_usd = remaining * exit_price
    return {
        "position_id": position.id,
        "market": position.us_market_id,
        "live": True,
        "exit_price": exit_price,
        "status": "partial (sold on Polymarket)",
    }


def reconcile_settled_live_positions(
    db: Session,
    us_positions: dict[str, dict],
    client=None,
) -> list[dict]:
    """Match live copies to Polymarket US after a settlement or a manual sell."""
    live = db.query(Position).filter_by(status="OPEN", is_live=True).all()
    if not live:
        return []
    client = client if client is not None else _client()
    slugs = [p.us_market_id for p in live]
    resolutions = load_resolutions(client, slugs)
    sells = load_exit_prices(
        client,
        slugs,
        {p.us_market_id: p.outcome for p in live},
    )
    sell_fees = load_exit_fees(client, slugs)
    local_qty_by_side: dict[tuple[str, str], float] = {}
    for p in live:
        key = (p.us_market_id, _outcome_side(p.outcome, p.us_market_id))
        local_qty_by_side[key] = local_qty_by_side.get(key, 0.0) + abs(p.quantity_held or 0)
    results = []
    now = datetime.utcnow()
    for position in live:
        us_qty = _us_qty(us_positions.get(position.us_market_id))
        local_qty = position.quantity_held or 0
        local_dust = _is_dust(local_qty)
        if local_dust:
            # Empty local shells stay OPEN under the normal us>=local check; clear them
            # only when the US book is also empty (or resolved below).
            if us_qty > DUST_QTY:
                continue
        elif us_qty + DUST_QTY >= local_qty:
            continue
        resolution = resolutions.get(position.us_market_id)
        exit_price = (
            exit_price_from_resolution(resolution, local_qty)
            if resolution
            else None
        )
        # Settlement and dust carry no Polymarket fee; a sale uses the real sell commission.
        exit_fee: float | None = 0.0 if (exit_price is not None or local_dust) else None
        if exit_price is None:
            exit_price = sells.get(position.us_market_id)
            if exit_price is not None and not local_dust:
                key = (position.us_market_id, _outcome_side(position.outcome, position.us_market_id))
                fee_total, sold = sell_fees.get(key, (None, 0.0))
                if fee_total is not None and sold > 0:
                    sold_share = min(1.0, sold / (local_qty_by_side.get(key) or local_qty))
                    exit_fee = fee_total / sold * local_qty * sold_share
        if exit_price is None:
            short = held_no_outcome(position.outcome, position.us_market_id) or is_short_resolution(
                resolution
            )
            if short and not local_dust:
                continue
            exit_price = position.current_price if position.current_price is not None else 0.0
        if us_qty <= DUST_QTY:
            if resolution:
                label = "closed (settled)"
            elif local_dust:
                label = "closed (dust)"
            else:
                label = "closed (sold on Polymarket)"
            result = _mark_closed(
                db,
                position,
                exit_price,
                f"us_sync_{position.us_market_id}",
                now,
                exit_fee=exit_fee,
            )
            result["status"] = label
            results.append(result)
        else:
            results.append(_reduce_live_position(db, position, us_qty, exit_price, now))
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
