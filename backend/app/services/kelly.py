"""Fractional Kelly stake. The formula is fixed; live, paper, and backtest knobs stay apart."""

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
    probability_source: str | None = None,
    edge: float | None = None,
) -> float | None:
    """Win rate p for Kelly. Manual uses that wallet's seeded NBA or NFL rate, not 54%."""
    if probability_source is None:
        source = (getattr(strategy, "kelly_probability_source", None) or "manual").strip().lower()
    else:
        source = (probability_source or "manual").strip().lower()
    if source == "market_plus_edge":
        if edge is None:
            try:
                edge = float(getattr(strategy, "kelly_edge", None) or 0)
            except (TypeError, ValueError):
                edge = 0.0
        else:
            try:
                edge = float(edge)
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


def resolve_book(live: bool = True, book: str | None = None) -> str:
    """live, paper, or backtest. Unknown book falls back to the live/paper flag."""
    text = (book or "").strip().lower()
    if text in ("live", "paper", "backtest"):
        return text
    return "live" if live else "paper"


_BOOK_FIELDS = {
    "live": {
        "mode": "sizing_mode",
        "stake": "fixed_stake_usd",
        "stake_default": 3.0,
        "fraction": "kelly_fraction",
        "bankroll": "kelly_bankroll_usd",
        "bankroll_default": 15.0,
        "source": "kelly_probability_source",
        "edge": "kelly_edge",
        "one_bet": "kelly_one_bet_per_game",
        "cents": "max_price_difference_cents",
        "cents_default": 2.0,
    },
    "paper": {
        "mode": "paper_sizing_mode",
        "stake": "paper_fixed_stake_usd",
        "stake_default": 5.0,
        "fraction": "paper_kelly_fraction",
        "bankroll": "paper_kelly_bankroll_usd",
        "bankroll_default": 50.0,
        "source": "paper_kelly_probability_source",
        "edge": "paper_kelly_edge",
        "one_bet": "paper_kelly_one_bet_per_game",
        "cents": "paper_max_price_difference_cents",
        "cents_default": 5.0,
    },
    "backtest": {
        "mode": "backtest_sizing_mode",
        "stake": "backtest_fixed_stake_usd",
        "stake_default": 5.0,
        "fraction": "backtest_kelly_fraction",
        "bankroll": "backtest_kelly_bankroll_usd",
        "bankroll_default": 50.0,
        "source": "backtest_kelly_probability_source",
        "edge": "backtest_kelly_edge",
        "one_bet": "backtest_kelly_one_bet_per_game",
        "cents": "backtest_max_price_difference_cents",
        "cents_default": 5.0,
    },
}


def _tolerance_cents(
    strategy, override: float | None, live: bool = True, book: str | None = None
) -> float:
    if override is not None:
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    resolved = resolve_book(live, book)
    try:
        return float(strategy.copy_limits(live=live, book=resolved)[2])
    except Exception:
        fields = _BOOK_FIELDS[resolved]
        return float(getattr(strategy, fields["cents"], None) or fields["cents_default"])


def kelly_controls(
    strategy, live: bool = True, book: str | None = None
) -> tuple[str, float, float | None, float | None, str, float]:
    """Sizing mode, flat stake, fraction, bankroll, probability source, and edge."""
    fields = _BOOK_FIELDS[resolve_book(live, book)]
    edge = getattr(strategy, fields["edge"], None)
    return (
        (getattr(strategy, fields["mode"], None) or "kelly").strip().lower(),
        float(getattr(strategy, fields["stake"], None) or fields["stake_default"]),
        getattr(strategy, fields["fraction"], None),
        getattr(strategy, fields["bankroll"], None),
        (getattr(strategy, fields["source"], None) or "manual").strip().lower(),
        float(0.30 if edge is None else edge),
    )


def one_bet_per_game(strategy, live: bool = True, book: str | None = None) -> bool:
    resolved = resolve_book(live, book)
    mode = kelly_controls(strategy, live=live, book=resolved)[0]
    if mode != "kelly":
        return False
    flag = getattr(strategy, _BOOK_FIELDS[resolved]["one_bet"], None)
    return True if flag is None else bool(flag)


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
    live: bool = True,
    book: str | None = None,
) -> tuple[float, str | None]:
    """Dollar stake for this copy. Reason is set when Kelly says skip.

    Live, paper, and backtest each keep their own fraction, bankroll, and probability knobs.
    """
    resolved = resolve_book(live, book)
    mode, fallback, fraction, bankroll, source, edge = kelly_controls(
        strategy, live=live, book=resolved
    )
    if mode != "kelly":
        return fallback, None
    pi, skip = kelly_pi(
        market_price,
        us_ask,
        _tolerance_cents(strategy, max_price_diff_cents, live=live, book=resolved),
    )
    if skip:
        return 0.0, skip
    if pi is None:
        return 0.0, "KELLY_NO_EDGE"
    probability = resolve_probability(
        strategy,
        pi,
        market_id=market_id,
        db=db,
        source_wallet=source_wallet,
        probability_source=source,
        edge=edge,
    )
    if probability is None:
        return 0.0, "KELLY_NO_RATE"
    stake = kelly_stake_usd(
        probability,
        pi,
        0.25 if fraction is None else fraction,
        _BOOK_FIELDS[resolved]["bankroll_default"] if bankroll is None else bankroll,
    )
    if stake <= 0:
        return 0.0, "KELLY_NO_EDGE"
    return stake, None


def same_game_already_open(db: Session, us_market_id: str | None, paper: bool = False) -> bool:
    """True when an open lot in this book is already on this NBA/NFL game."""
    key = game_key(us_market_id)
    if not key:
        return False
    if paper:
        from app.models.paper_trading import PaperPosition

        rows = db.query(PaperPosition).filter_by(status="OPEN").all()
        return any(game_key(row.slug or row.market) == key for row in rows)
    from app.models.order import Position

    for row in db.query(Position).filter_by(status="OPEN", is_live=True).all():
        if game_key(row.us_market_id) == key:
            return True
    return False
