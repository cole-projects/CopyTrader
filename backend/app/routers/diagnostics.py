from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.timefmt import iso_utc
from app.models.signal import CopyOpportunity
from app.models.settings import StrategySettings
from app.services.trade_processor import TradeProcessor

router = APIRouter(prefix="/api/diagnostics", tags=["diagnostics"])


@router.get("/risk-decisions")
async def list_risk_decisions(db: Session = Depends(get_db)):
    """List all risk evaluation decisions."""
    opportunities = db.query(CopyOpportunity).all()

    eligible_count = sum(
        1 for o in opportunities if o.status == "READY_TO_SUBMIT"
    )
    skipped_count = sum(1 for o in opportunities if o.status == "SKIPPED")

    return {
        "total_signals": len(opportunities),
        "eligible": eligible_count,
        "skipped": skipped_count,
        "decisions": [
            {
                "id": o.id,
                "status": o.status,
                "reason_code": o.reason_code,
                "outcome": o.outcome,
                "source_price": o.source_price,
                "max_executable_price": o.max_executable_price,
                "checked_at": iso_utc(o.eligibility_checked_at),
                "diagnostic_log": o.diagnostic_log,
            }
            for o in opportunities
        ],
    }


@router.get("/risk-decisions/skipped")
async def list_skipped_signals(db: Session = Depends(get_db)):
    """List all skipped signals with reasons."""
    skipped = db.query(CopyOpportunity).filter_by(status="SKIPPED").all()

    reason_counts = {}
    for signal in skipped:
        reason = signal.reason_code or "UNKNOWN"
        reason_counts[reason] = reason_counts.get(reason, 0) + 1

    return {
        "total_skipped": len(skipped),
        "by_reason": reason_counts,
        "signals": [
            {
                "id": o.id,
                "outcome": o.outcome,
                "reason": o.reason_code,
                "source_price": o.source_price,
                "details": o.diagnostic_log,
            }
            for o in skipped
        ],
    }


@router.get("/risk-decisions/{reason}")
async def list_by_reason(reason: str, db: Session = Depends(get_db)):
    """List all signals that were skipped for a specific reason."""
    signals = db.query(CopyOpportunity).filter_by(
        status="SKIPPED",
        reason_code=reason,
    ).all()

    return {
        "reason": reason,
        "count": len(signals),
        "signals": [
            {
                "id": o.id,
                "outcome": o.outcome,
                "source_price": o.source_price,
                "created_at": iso_utc(o.created_at),
                "details": o.diagnostic_log,
            }
            for o in signals
        ],
    }


@router.get("/strategy-settings")
async def get_current_settings(db: Session = Depends(get_db)):
    """Get current risk strategy settings."""
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()

    if not strategy:
        return {"status": "error", "message": "Strategy settings not found"}

    return {
        "status": "ok",
        "settings": {
            "fixed_stake_usd": strategy.fixed_stake_usd,
            "max_open_exposure_usd": strategy.max_open_exposure_usd,
            "max_price_difference_cents": strategy.max_price_difference_cents,
            "max_signal_age_seconds": strategy.max_signal_age_seconds,
            "paper_fixed_stake_usd": strategy.paper_fixed_stake_usd,
            "paper_max_open_exposure_usd": strategy.paper_max_open_exposure_usd,
            "paper_max_price_difference_cents": strategy.paper_max_price_difference_cents,
            "paper_max_signal_age_seconds": strategy.paper_max_signal_age_seconds,
            "sizing_mode": strategy.sizing_mode or "kelly",
            "kelly_fraction": strategy.kelly_fraction if strategy.kelly_fraction is not None else 0.25,
            "kelly_bankroll_usd": strategy.kelly_bankroll_usd if strategy.kelly_bankroll_usd is not None else 15.0,
            "kelly_probability_source": strategy.kelly_probability_source or "manual",
            "kelly_edge": strategy.kelly_edge if strategy.kelly_edge is not None else 0.30,
            "kelly_one_bet_per_game": True if strategy.kelly_one_bet_per_game is None else bool(strategy.kelly_one_bet_per_game),
            "paper_sizing_mode": strategy.paper_sizing_mode or "kelly",
            "paper_kelly_fraction": strategy.paper_kelly_fraction if strategy.paper_kelly_fraction is not None else 0.25,
            "paper_kelly_bankroll_usd": strategy.paper_kelly_bankroll_usd if strategy.paper_kelly_bankroll_usd is not None else 50.0,
            "paper_kelly_probability_source": strategy.paper_kelly_probability_source or "manual",
            "paper_kelly_edge": strategy.paper_kelly_edge if strategy.paper_kelly_edge is not None else 0.30,
            "paper_kelly_one_bet_per_game": True if strategy.paper_kelly_one_bet_per_game is None else bool(strategy.paper_kelly_one_bet_per_game),
            "backtest_fixed_stake_usd": strategy.backtest_fixed_stake_usd,
            "backtest_max_open_exposure_usd": strategy.backtest_max_open_exposure_usd,
            "backtest_max_price_difference_cents": strategy.backtest_max_price_difference_cents,
            "backtest_max_signal_age_seconds": strategy.backtest_max_signal_age_seconds,
            "backtest_sizing_mode": strategy.backtest_sizing_mode or "kelly",
            "backtest_kelly_fraction": strategy.backtest_kelly_fraction if strategy.backtest_kelly_fraction is not None else 0.25,
            "backtest_kelly_bankroll_usd": strategy.backtest_kelly_bankroll_usd if strategy.backtest_kelly_bankroll_usd is not None else 50.0,
            "backtest_kelly_probability_source": strategy.backtest_kelly_probability_source or "manual",
            "backtest_kelly_edge": strategy.backtest_kelly_edge if strategy.backtest_kelly_edge is not None else 0.30,
            "backtest_kelly_one_bet_per_game": True if strategy.backtest_kelly_one_bet_per_game is None else bool(strategy.backtest_kelly_one_bet_per_game),
            "min_entry_price_cents": strategy.min_entry_price_cents or 0.0,
            "paper_min_entry_price_cents": strategy.paper_min_entry_price_cents or 0.0,
            "backtest_min_entry_price_cents": strategy.backtest_min_entry_price_cents or 0.0,
            "paper_mode": strategy.paper_mode,
            "live_trading_enabled": strategy.live_trading_enabled,
            "automation_paused": strategy.automation_paused,
            "paper_automation_paused": bool(strategy.paper_automation_paused),
            "price_recovery_monitoring_enabled": strategy.price_recovery_monitoring_enabled,
            "copy_source_exits": strategy.copy_source_exits,
            "paper_copy_source_exits": strategy.paper_copy_source_exits is not False,
        },
    }


@router.put("/strategy-settings")
async def update_settings(settings_update: dict, db: Session = Depends(get_db)):
    """Update risk strategy settings."""
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()

    if not strategy:
        strategy = StrategySettings(id="singleton")
        db.add(strategy)

    # Update only provided fields
    for key, value in settings_update.items():
        if hasattr(strategy, key):
            setattr(strategy, key, value)

    db.commit()

    return {
        "status": "ok",
        "message": "Settings updated",
        "updated_fields": list(settings_update.keys()),
    }


@router.get("/exposure")
async def get_exposure_summary(db: Session = Depends(get_db)):
    """Get current exposure across all positions and orders."""
    from app.models.order import Position, OrderRequest

    # Copy exposure only. Trades placed directly on Polymarket are shown
    # on the account, and they do not count against the copy cap.
    from app.services.position_marks import MANUAL_WALLET

    open_positions = (
        db.query(Position)
        .filter(Position.status == "OPEN", Position.source_trader_wallet != MANUAL_WALLET)
        .all()
    )
    position_value = sum(p.entry_cost_usd or 0 for p in open_positions)
    position_count = len(open_positions)

    # Pending orders
    pending_orders = db.query(OrderRequest).filter_by(status="PENDING").all()
    reserved_value = sum(o.budget_usd or 0 for o in pending_orders)
    pending_count = len(pending_orders)

    # Max exposure setting
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    max_exposure = strategy.max_open_exposure_usd if strategy else 15.0

    total_exposure = position_value + reserved_value
    remaining_capacity = max_exposure - total_exposure

    return {
        "status": "ok",
        "total_exposure": total_exposure,
        "positions_value": position_value,
        "position_count": position_count,
        "reserved_in_orders": reserved_value,
        "pending_order_count": pending_count,
        "max_allowed": max_exposure,
        "remaining_capacity": remaining_capacity,
        "utilization_percent": (total_exposure / max_exposure * 100) if max_exposure > 0 else 0,
    }


@router.post("/process-trades")
async def manual_process_trades(db: Session = Depends(get_db)):
    """Manually trigger trade processing through the risk engine."""
    result = TradeProcessor.process_detected_trades(db)
    return result
