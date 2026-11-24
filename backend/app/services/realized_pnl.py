"""Realized P&L for every dashboard page, from one place.

Polymarket's own record is authoritative for a closed lot once the hourly check (pnl_reconcile.py) has read
it: real fill prices, buy and sell commissions, and the real settlement. A lot the check has not confirmed
falls back to what the bot recorded. Positions are never edited, so the bot's original figure stays
available as `recorded_pnl` for comparison.

Read-only: nothing here writes to the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.models.audit import PnlReconciliation
from app.models.order import Position

SOURCE_POLYMARKET = "polymarket"
SOURCE_BOT = "bot"


@dataclass(frozen=True)
class LotResult:
    pnl: float  # authoritative realized P&L, fees included
    cost: float  # money spent on the lot, buy fee included
    fees: float  # buy + sell commissions
    shares: float | None
    recorded_pnl: float  # what the bot recorded, kept for comparison
    confirmed: bool  # True when `pnl` is Polymarket's figure

    @property
    def source(self) -> str:
        return SOURCE_POLYMARKET if self.confirmed else SOURCE_BOT

    @property
    def roi_pct(self) -> float:
        return round(100 * self.pnl / self.cost, 1) if self.cost else 0.0


class Reconciliations:
    """The latest Polymarket check for each lot, loaded once per request."""

    def __init__(self, rows: dict[str, PnlReconciliation]):
        self.rows = rows
        stamps = [r.checked_at for r in rows.values() if r.checked_at]
        self.checked_at: datetime | None = max(stamps) if stamps else None

    @classmethod
    def load(cls, db: Session) -> "Reconciliations":
        try:
            if not inspect(db.get_bind()).has_table("pnl_reconciliations"):
                return cls({})
        except Exception:
            return cls({})
        return cls({r.position_id: r for r in db.query(PnlReconciliation).all()})

    def get(self, position_id: str) -> PnlReconciliation | None:
        return self.rows.get(position_id)

    def result(self, position: Position) -> LotResult:
        """Realized result of a closed lot (an open lot has none; callers skip it)."""
        return lot_result(position, self.get(position.id))


def lot_result(position: Position, rec: PnlReconciliation | None) -> LotResult:
    recorded = position.pnl_usd or 0
    if rec is not None and rec.exchange_pnl is not None:
        return LotResult(
            pnl=rec.exchange_pnl,
            cost=(rec.exchange_cost or 0) + (rec.entry_fee or 0),
            fees=(rec.entry_fee or 0) + (rec.exit_fee or 0),
            shares=rec.exchange_qty,
            recorded_pnl=recorded,
            confirmed=True,
        )
    return LotResult(
        pnl=recorded,
        cost=position.entry_cost_usd or 0,
        fees=(position.entry_fee_usd or 0) + (position.exit_fee_usd or 0),
        shares=position.quantity_held,
        recorded_pnl=recorded,
        confirmed=False,
    )


def source_summary(results: list[LotResult], recs: Reconciliations) -> dict:
    """How much of a total is Polymarket-confirmed, for labels under each figure."""
    return {
        "realized_source": SOURCE_POLYMARKET if results and all(r.confirmed for r in results) else
        (SOURCE_BOT if not any(r.confirmed for r in results) else "mixed"),
        "confirmed_lots": sum(1 for r in results if r.confirmed),
        "closed_lots": len(results),
        "recorded_pnl": round(sum(r.recorded_pnl for r in results), 2),
        "reconciled_at": recs.checked_at.isoformat() if recs.checked_at else None,
    }
