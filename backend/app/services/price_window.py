"""Source-buy clock: US price must return within max cents before max age."""

from datetime import datetime


def signal_age_seconds(source_timestamp, now: datetime | None = None) -> float:
    if source_timestamp is None:
        return 0.0
    current = now or datetime.utcnow()
    ts = source_timestamp
    if getattr(ts, "tzinfo", None) is not None:
        ts = ts.replace(tzinfo=None)
    if getattr(current, "tzinfo", None) is not None:
        current = current.replace(tzinfo=None)
    return (current - ts).total_seconds()


def price_too_expensive(
    side: str,
    source_price: float | None,
    us_price: float | None,
    max_cents: float,
) -> bool:
    """True when the US executable price is worse than source by more than max_cents."""
    if us_price is None or source_price is None:
        return False
    if (side or "BUY").upper() == "SELL":
        return (source_price - us_price) * 100 > max_cents + 1e-9
    return (us_price - source_price) * 100 > max_cents + 1e-9


def _amount(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, dict):
        for key in ("price", "amount", "mid", "value"):
            parsed = _amount(value.get(key))
            if parsed is not None:
                return parsed
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def us_quote_from_market(market: dict | None) -> float | None:
    if not isinstance(market, dict):
        return None
    for key in ("us_price", "bestAsk", "best_ask", "bestAskQuote"):
        parsed = _amount(market.get(key))
        if parsed is not None:
            return parsed
    return None
