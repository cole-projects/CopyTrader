"""Closed-trade win rate for the live and paper scoreboards."""


def closed_win_stats(pnls) -> dict:
    """Wins among closed lots. A win is realized P&L above zero."""
    rows = [(pnl or 0) for pnl in pnls]
    closed = len(rows)
    wins = sum(1 for pnl in rows if pnl > 1e-9)
    return {
        "winning_trades": wins,
        "win_rate_pct": round(100.0 * wins / closed, 1) if closed else None,
    }
