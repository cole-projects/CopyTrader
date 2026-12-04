"""Edge vs the closing line, in cents per share, before and after the Polymarket US fee.

One place for the maths behind the trader score (Account), the sport table (NBA vs NFL) and the
paper comparison (Traders), so all three pages agree.
"""

from __future__ import annotations

import random
import re
from typing import Iterable

# Polymarket US API taker fee per contract: 0.0695 * p * (1 - p) (docs.polymarket.us/fees).
US_FEE_COEF = 0.0695
MIN_GAMES_FOR_RANGE = 5


def fee_cents(price: float | None) -> float:
    """Taker fee in cents per share at this price."""
    if price is None or not 0 < price < 1:
        return 0.0
    return 100 * US_FEE_COEF * price * (1 - price)


def game_key(slug: str | None, fallback: str) -> str:
    """Bets on the same game (moneyline and spreads) win or lose together, so they share a key."""
    parts = re.sub(r"^(?:aec|asc)-", "", (slug or "").casefold()).split("-")  # US slugs: aec-/asc- prefix
    return "-".join(parts[:6]) if len(parts) >= 6 else fallback


def summarize_edge(points: Iterable[tuple[str, float, float]]) -> dict:
    """points: (game key, cents before fee, cents after fee) per bet.

    The 90% range resamples whole games (1,000 draws, fixed seed so the page doesn't flicker).
    """
    by_game: dict[str, list[tuple[float, float]]] = {}
    for game, before, after in points:
        by_game.setdefault(game, []).append((before, after))
    values = [v for game in by_game.values() for v in game]
    if not values:
        return {"bets": 0, "games": 0, "before_fee_cents": None, "after_fee_cents": None,
                "fee_cents": None, "low_cents": None, "high_cents": None, "beat_close_pct": None}
    games = list(by_game.values())
    low = high = None
    if len(games) >= MIN_GAMES_FOR_RANGE:
        rng = random.Random(0)
        means = []
        for _ in range(1000):
            sample = [v for _ in games for v in games[rng.randrange(len(games))]]
            means.append(sum(a for _, a in sample) / len(sample))
        means.sort()
        low, high = round(means[50], 2), round(means[949], 2)
    before = sum(b for b, _ in values) / len(values)
    after = sum(a for _, a in values) / len(values)
    return {
        "bets": len(values),
        "games": len(games),
        "before_fee_cents": round(before, 2),
        "after_fee_cents": round(after, 2),
        "fee_cents": round(before - after, 2),
        "low_cents": low,
        "high_cents": high,
        "beat_close_pct": round(100.0 * sum(b > 0 for b, _ in values) / len(values)),
    }
