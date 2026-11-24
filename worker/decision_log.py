"""One row per detected source trade: what the live bot did with it and why (signal_decisions).

Writes through its own database session and swallows every error, so logging can never block,
delay or roll back a live order. Nothing in the order path reads this table.
"""

import logging
import re
from datetime import datetime

from app.database import SessionLocal
from app.models.audit import SignalDecision

logger = logging.getLogger(__name__)

_GAME = re.compile(r"^(nba|nfl)-[a-z0-9]+-[a-z0-9]+-\d{4}-\d{2}-\d{2}")


def classify(slug: str | None) -> tuple[str, str, str | None]:
    """(sport, market type, game slug) from an international Polymarket slug."""
    text = (slug or "").casefold()
    game = _GAME.match(text)
    sport = game.group(1) if game else "other"
    if not game:
        return sport, "other", None
    rest = text[game.end():]
    if not rest:
        kind = "moneyline"
    elif rest.startswith("-spread"):
        kind = "spread"
    elif rest.startswith("-total"):
        kind = "total"
    else:
        kind = "other"
    return sport, kind, game.group(0)


def _live_exposure(db, wallet: str) -> float | None:
    """Same sum as the risk engine's exposure cap: open live lots plus orders still in flight."""
    try:
        from sqlalchemy import func

        from app.models.order import OrderRequest, Position

        held = (
            db.query(func.coalesce(func.sum(Position.entry_cost_usd), 0.0))
            .filter(Position.source_trader_wallet == wallet, Position.status == "OPEN", Position.is_live.is_(True))
            .scalar()
        )
        pending = (
            db.query(func.coalesce(func.sum(OrderRequest.budget_usd), 0.0))
            .filter(OrderRequest.status.in_(["PENDING", "UNCERTAIN"]))
            .scalar()
        )
        return round(float(held or 0) + float(pending or 0), 2)
    except Exception:
        return None


def event_id(event: dict, wallet: str) -> str | None:
    tx = event.get("transaction_hash")
    return f"{tx}_{wallet}" if tx else None


def log_decision(
    event: dict,
    wallet: str,
    decision: str,
    reason: str | None = None,
    *,
    details: str | None = None,
    us_market_id: str | None = None,
    us_quote: float | None = None,
    stake: float | None = None,
    exposure: float | None = None,
    execution: dict | None = None,
) -> None:
    """Insert or update this signal's row. Later calls (a price wait that fills) overwrite the decision."""
    row_id = event_id(event, wallet)
    if not row_id:
        return
    db = None
    try:
        db = SessionLocal()
        row = db.get(SignalDecision, row_id)
        if row is None:
            sport, kind, game = classify(event.get("slug"))
            row = SignalDecision(
                id=row_id,
                source_wallet=wallet,
                transaction_hash=event.get("transaction_hash"),
                condition_id=event.get("international_market_id"),
                slug=event.get("slug"),
                event_slug=game,
                title=event.get("title"),
                sport=sport,
                market_type=kind,
                outcome=event.get("outcome"),
                side=(event.get("side") or "").upper() or None,
                source_price=event.get("price"),
                source_quantity=event.get("quantity"),
                source_timestamp=event.get("source_timestamp"),
                detected_at=event.get("detected_at"),
            )
            db.add(row)
        row.decision = decision
        row.reason_code = reason
        row.decided_at = datetime.utcnow()
        if details is not None:
            row.details = str(details)[:2000]
        if us_market_id is not None:
            row.us_market_id = us_market_id
        if us_quote is not None:
            row.us_quote = us_quote
        if stake is not None:
            row.stake_usd = stake
        if row.exposure_at_detection is None:
            row.exposure_at_detection = exposure if exposure is not None else _live_exposure(db, wallet)
        if execution:
            row.position_id = execution.get("position_id")
            row.fill_price = execution.get("entry_price")
            stamp = execution.get("fill_timestamp")
            if stamp:
                try:
                    row.filled_at = datetime.fromisoformat(stamp)
                except ValueError:
                    pass
            order_id = execution.get("order_id")
            if order_id:
                from app.models.order import OrderRequest

                order = db.get(OrderRequest, order_id)
                if order is not None:
                    row.submitted_at = order.submitted_at
        db.commit()
    except Exception:
        logger.debug("Could not log signal decision", exc_info=True)
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
