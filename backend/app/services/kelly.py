"""Fractional Kelly stake for live copy. The formula is fixed; knobs live on settings."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

GAME_SLUG = re.compile(
    r"(?:(?:aec|asc)-)?(?P<league>nba|nfl)-(?P<a>[a-z]{2,3})-(?P<b>[a-z]{2,3})"
    r"-(?P<date>\d{4}-\d{2}-\d{2})",
    re.I,
)


def game_key(slug: str | None) -> str | None:
    """Same NBA/NFL game, whether the slug is international or US (aec-/asc-)."""
    found = GAME_SLUG.search(slug or "")
    if not found:
        return None
    away, home = sorted(
        (found.group("a").casefold(), found.group("b").casefold())
    )
    return f"{found.group('league').casefold()}:{away}:{home}:{found.group('date')}"


def clip_probability(value: float) -> float:
    return min(0.99, max(0.01, float(value)))


def full_kelly_fraction(probability: float, market_price: float) -> float | None:
    """Share of bankroll full Kelly would spend. 0 means no edge (skip)."""
    try:
        p = float(probability)
        price = float(market_price)
    except (TypeError, ValueError):
        return None
    if price <= 0 or price >= 1:
        return None
    if p <= price:
        return 0.0
    return (p - price) / (1.0 - price)


def kelly_stake_usd(
    probability: float,
    market_price: float,
    fraction: float,
    bankroll: float,
) -> float:
    full = full_kelly_fraction(probability, market_price)
    if full is None or full <= 0:
        return 0.0
    try:
        frac = float(fraction)
        book = float(bankroll)
    except (TypeError, ValueError):
        return 0.0
    if frac <= 0 or book <= 0:
        return 0.0
    return frac * full * book


def resolve_probability(
    strategy,
    market_price: float,
    market_id: str | None = None,
    db: Session | None = None,
    source_wallet: str | None = None,
) -> float | None:
    """Win rate p for Kelly. Manual uses that wallet's seeded NBA or NFL rate, not 54%."""
    source = (getattr(strategy, "kelly_probability_source", None) or "manual").strip().lower()
    if source == "market_plus_edge":
        try:
            edge = float(getattr(strategy, "kelly_edge", None) or 0)
        except (TypeError, ValueError):
            edge = 0.0
        try:
            return clip_probability(float(market_price) + edge)
        except (TypeError, ValueError):
            return None
    if db is None:
        return None
    from app.services.adaptive import current_probability, sport_from_slug

    sport = sport_from_slug(market_id)
    if sport not in ("nba", "nfl"):
        return None
    return current_probability(db, sport, source_wallet)


def _tolerance_cents(strategy, override: float | None) -> float:
    if override is not None:
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    try:
        return float(strategy.copy_limits(live=True)[2])
    except Exception:
        return float(getattr(strategy, "max_price_difference_cents", None) or 2.0)


def kelly_pi(
    fill_price: float | None,
    us_ask: float | None,
    max_price_diff_cents: float,
) -> tuple[float | None, str | None]:
    """Price Kelly uses as π. The ask if it is inside the dashboard collar; skip if worse."""
    if fill_price is None:
        return None, "KELLY_NO_EDGE"
    try:
        fill = float(fill_price)
    except (TypeError, ValueError):
        return None, "KELLY_NO_EDGE"
    if us_ask is None:
        return fill, None
    try:
        ask = float(us_ask)
    except (TypeError, ValueError):
        return None, "KELLY_NO_EDGE"
    if ask <= 0 or ask >= 1:
        return None, "KELLY_NO_EDGE"
    if (ask - fill) * 100 > float(max_price_diff_cents):
        return None, "PRICE_TOLERANCE"
    return ask, None


def copy_stake(
    strategy,
    market_price: float | None,
    market_id: str | None = None,
    db: Session | None = None,
    us_ask: float | None = None,
    max_price_diff_cents: float | None = None,
    source_wallet: str | None = None,
) -> tuple[float, str | None]:
    """Dollar stake for this copy. Reason is set when Kelly says skip."""
    fallback = float(getattr(strategy, "fixed_stake_usd", None) or 3.0)
    mode = (getattr(strategy, "sizing_mode", None) or "kelly").strip().lower()
    if mode != "kelly":
        return fallback, None
    pi, skip = kelly_pi(market_price, us_ask, _tolerance_cents(strategy, max_price_diff_cents))
    if skip:
        return 0.0, skip
    if pi is None:
        return 0.0, "KELLY_NO_EDGE"
    probability = resolve_probability(
        strategy, pi, market_id=market_id, db=db, source_wallet=source_wallet
    )
    if probability is None:
        return 0.0, "KELLY_NO_RATE"
    fraction = getattr(strategy, "kelly_fraction", None)
    bankroll = getattr(strategy, "kelly_bankroll_usd", None)
    stake = kelly_stake_usd(
        probability,
        pi,
        0.25 if fraction is None else fraction,
        15.0 if bankroll is None else bankroll,
    )
    if stake <= 0:
        return 0.0, "KELLY_NO_EDGE"
    return stake, None


def same_game_already_open(db: Session, us_market_id: str | None) -> bool:
    """True when an open live lot is already on this NBA/NFL game."""
    key = game_key(us_market_id)
    if not key:
        return False
    from app.models.order import Position

    for row in db.query(Position).filter_by(status="OPEN", is_live=True).all():
        if game_key(row.us_market_id) == key:
            return True
    return False
