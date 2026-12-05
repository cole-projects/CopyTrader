"""NBA vs NFL: live results split by sport, bet type and price range, plus daily P&L.

Read straight from the live positions table on each request (cheap), scoreboard period only (since the
current strategy start, clear_history.SCOREBOARD_START). Realized P&L is Polymarket's figure once the hourly check has confirmed a lot
(realized_pnl.py), the same source as the Account and Performance pages; each total also carries what the
bot recorded. Scores and delay cost per sport come from the background trader report (trader_report.py).
"""

from __future__ import annotations

from datetime import timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.order import Position
from app.services.clear_history import in_scoreboard
from app.services.realized_pnl import LotResult, Reconciliations, source_summary
from app.services.trader_report import SPORTS, bet_type, sport_of

EASTERN = ZoneInfo("America/New_York")
PRICE_BANDS = (  # (label, low inclusive, high exclusive) in dollars
    ("Under 30¢", 0.0, 0.30),
    ("30–50¢", 0.30, 0.50),
    ("50–70¢", 0.50, 0.70),
    ("70¢ and up", 0.70, 1.01),
)


def _totals(lots: list[tuple[Position, LotResult]]) -> dict:
    staked = sum(r.cost for _, r in lots)
    pnl = sum(r.pnl for _, r in lots)
    wins = sum(r.pnl > 1e-9 for _, r in lots)
    return {
        "bets": len(lots),
        "wins": wins,
        "win_rate_pct": round(100 * wins / len(lots)) if lots else None,
        "pnl": round(pnl, 2),
        "staked": round(staked, 2),
        "roi_pct": round(100 * pnl / staked, 1) if staked else None,
        "fees": round(sum(r.fees for _, r in lots), 2),
        "recorded_pnl": round(sum(r.recorded_pnl for _, r in lots), 2),
        "confirmed_lots": sum(1 for _, r in lots if r.confirmed),
    }


def _closed_day(position: Position) -> str | None:
    stamp = position.closed_at or position.opened_at
    if stamp is None:
        return None
    return stamp.replace(tzinfo=timezone.utc).astimezone(EASTERN).date().isoformat()


def sport_stats(db: Session) -> dict:
    live = [p for p in db.query(Position).filter(Position.is_live.is_(True)).all() if in_scoreboard(p.opened_at)]
    recs = Reconciliations.load(db)
    closed = [(p, recs.result(p)) for p in live if p.status != "OPEN"]
    open_now = [p for p in live if p.status == "OPEN"]

    sports = {}
    for sport in SPORTS:
        mine = [(p, r) for p, r in closed if sport_of(p.us_market_id) == sport]
        open_mine = [p for p in open_now if sport_of(p.us_market_id) == sport]
        entries = [p.entry_price for p, _ in mine if p.entry_price]
        sports[sport] = {
            **_totals(mine),
            "avg_entry_cents": round(100 * sum(entries) / len(entries), 1) if entries else None,
            "open_positions": len(open_mine),
            "open_cost": round(sum(p.entry_cost_usd or 0 for p in open_mine), 2),
            "by_type": {
                kind: _totals([(p, r) for p, r in mine if bet_type(p.us_market_id) == kind])
                for kind in ("moneyline", "spread")
            },
            "by_price": [
                {"label": label, **_totals([(p, r) for p, r in mine if p.entry_price is not None and low <= p.entry_price < high])}
                for label, low, high in PRICE_BANDS
            ],
        }

    days: dict[str, dict] = {}
    for position, result in closed:
        sport, day = sport_of(position.us_market_id), _closed_day(position)
        if sport not in SPORTS or day is None:
            continue
        row = days.setdefault(day, {"date": day, **{s: 0.0 for s in SPORTS}})
        row[sport] += result.pnl

    # Running totals are summed unrounded and rounded per point, so the chart ends on the headline figure.
    daily, running = [], {s: 0.0 for s in SPORTS}
    for d in sorted(days):
        for s in SPORTS:
            running[s] += days[d][s]
        daily.append({"date": d, **{s: round(days[d][s], 2) for s in SPORTS},
                      "running": {s: round(running[s], 2) for s in SPORTS}})

    return {
        "sports": sports,
        "daily": daily,
        "pnl_source": source_summary([r for _, r in closed], recs),
    }
