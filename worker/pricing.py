"""Limit price and intent for a Polymarket US copy. Does not send orders."""

import math

INTENTS = {
    ("yes", "BUY"): "ORDER_INTENT_BUY_LONG",
    ("yes", "SELL"): "ORDER_INTENT_SELL_LONG",
    ("no", "BUY"): "ORDER_INTENT_BUY_SHORT",
    ("no", "SELL"): "ORDER_INTENT_SELL_SHORT",
}


def normalize_outcome(outcome: str | None) -> str | None:
    text = (outcome or "").strip().casefold()
    if text in {"yes", "y"}:
        return "yes"
    if text in {"no", "n"}:
        return "no"
    return None


def executable_outcome_price(
    outcome: str,
    side: str,
    best_bid: float | None,
    best_ask: float | None,
) -> float | None:
    """Price we would actually pay or receive on that outcome."""
    side_name = side.upper()
    if outcome == "yes" and side_name == "BUY":
        return best_ask
    if outcome == "yes" and side_name == "SELL":
        return best_bid
    if outcome == "no" and side_name == "BUY" and best_bid is not None:
        return 1 - best_bid
    if outcome == "no" and side_name == "SELL" and best_ask is not None:
        return 1 - best_ask
    return None


def _snap(price: float, tick: float, direction: str) -> float:
    step = tick if tick and tick > 0 else 0.01
    count = price / step
    if direction == "down":
        snapped = math.floor(count + 1e-9) * step
    else:
        snapped = math.ceil(count - 1e-9) * step
    return round(snapped, 4)


def yes_limit_for_outcome(
    outcome: str,
    side: str,
    source_price: float,
    tolerance: float,
    tick: float,
) -> float | None:
    """
    US order price is always the YES price.
    The limit stays inside the 2 cent collar on the outcome the source traded.
    """
    side_name = side.upper()
    if outcome == "yes" and side_name == "BUY":
        yes_price = _snap(source_price + tolerance, tick, "down")
    elif outcome == "yes" and side_name == "SELL":
        yes_price = _snap(source_price - tolerance, tick, "up")
    elif outcome == "no" and side_name == "BUY":
        yes_price = _snap(1 - (source_price + tolerance), tick, "up")
    elif outcome == "no" and side_name == "SELL":
        yes_price = _snap(1 - (source_price - tolerance), tick, "down")
    else:
        return None

    if yes_price < 0.01 or yes_price > 0.99:
        return None

    outcome_limit = yes_price if outcome == "yes" else round(1 - yes_price, 4)
    worst = source_price + tolerance if side_name == "BUY" else source_price - tolerance
    if side_name == "BUY" and outcome_limit - worst > 0.0001:
        return None
    if side_name == "SELL" and worst - outcome_limit > 0.0001:
        return None
    return yes_price


def contract_quantity(stake_usd: float, outcome_price: float, minimum_qty: float | None) -> float | None:
    if outcome_price <= 0 or stake_usd <= 0:
        return None
    raw = stake_usd / outcome_price
    if minimum_qty is not None and minimum_qty >= 1:
        quantity = float(math.floor(raw))
    else:
        quantity = math.floor(raw * 100) / 100
    if quantity <= 0:
        return None
    if minimum_qty is not None and quantity + 1e-9 < minimum_qty:
        return None
    if quantity * outcome_price > stake_usd + 0.001:
        return None
    return quantity


def build_live_order(
    market_slug: str,
    outcome: str,
    side: str,
    source_price: float,
    tolerance: float,
    tick: float,
    stake_usd: float,
    minimum_qty: float | None,
) -> dict | None:
    """Build the POST body. Returns None when the order would break a safety rule."""
    intent = INTENTS.get((outcome, side.upper()))
    if not intent or not market_slug:
        return None
    yes_price = yes_limit_for_outcome(outcome, side, source_price, tolerance, tick)
    if yes_price is None:
        return None
    outcome_price = yes_price if outcome == "yes" else round(1 - yes_price, 4)
    quantity = contract_quantity(stake_usd, outcome_price, minimum_qty)
    if quantity is None:
        return None
    return {
        "marketSlug": market_slug,
        "type": "ORDER_TYPE_LIMIT",
        "price": {"value": f"{yes_price:.4f}", "currency": "USD"},
        "quantity": quantity,
        "tif": "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL",
        "intent": intent,
        "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_AUTOMATIC",
        "participateDontInitiate": False,
        "synchronousExecution": True,
        "maxBlockTime": "8",
    }
