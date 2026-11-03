from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import datetime
from app.database import get_db
from app.models.order import Position
from app.models.settings import StrategySettings

router = APIRouter(prefix="/api/account", tags=["account"])


@router.post("/close-all")
async def close_all_positions(db: Session = Depends(get_db)):
    """Close all open positions with confirmation."""
    open_positions = db.query(Position).filter_by(status="OPEN").all()

    if not open_positions:
        return {"status": "ok", "message": "No open positions to close", "closed": 0}

    closed_count = 0
    results = []

    for position in open_positions:
        try:
            exit_value = position.quantity_held * (position.current_price or position.entry_price)
            pnl = exit_value - position.entry_cost_usd

            position.status = "CLOSED"
            position.closed_at = datetime.utcnow()
            position.current_value_usd = exit_value
            position.pnl_usd = pnl

            db.commit()
            closed_count += 1
            results.append(
                {
                    "position_id": position.id,
                    "market": position.us_market_id,
                    "pnl": pnl,
                    "status": "closed",
                }
            )
        except Exception as e:
            db.rollback()
            results.append(
                {
                    "position_id": position.id,
                    "market": position.us_market_id,
                    "status": "failed",
                    "error": str(e),
                }
            )

    return {
        "status": "ok",
        "message": f"Closed {closed_count} positions",
        "closed": closed_count,
        "total_attempted": len(open_positions),
        "results": results,
    }


@router.post("/pause-automation")
async def pause_automation(db: Session = Depends(get_db)):
    """Pause new entries without closing existing positions."""
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()

    if not strategy:
        strategy = StrategySettings(id="singleton", automation_paused=True)
        db.add(strategy)
    else:
        strategy.automation_paused = True

    db.commit()

    return {
        "status": "ok",
        "message": "Automation paused - existing positions remain open",
        "automation_paused": True,
    }


@router.post("/resume-automation")
async def resume_automation(db: Session = Depends(get_db)):
    """Resume automatic trading."""
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()

    if not strategy:
        strategy = StrategySettings(id="singleton", automation_paused=False)
        db.add(strategy)
    else:
        strategy.automation_paused = False

    db.commit()

    return {
        "status": "ok",
        "message": "Automation resumed",
        "automation_paused": False,
    }


@router.post("/emergency-stop")
async def emergency_stop(db: Session = Depends(get_db)):
    """Emergency stop: prevent new entries and pending orders."""
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()

    if not strategy:
        strategy = StrategySettings(id="singleton", automation_paused=True)
        db.add(strategy)
    else:
        strategy.automation_paused = True

    db.commit()

    # Cancel pending orders (would be implemented in executor)
    from app.models.order import OrderRequest

    pending = db.query(OrderRequest).filter_by(status="PENDING").all()
    for order in pending:
        order.status = "CANCELLED"
    db.commit()

    return {
        "status": "ok",
        "message": "Emergency stop activated - all new entries blocked",
        "automation_paused": True,
        "pending_cancelled": len(pending),
    }


def _usd_balance(payload: dict) -> tuple[float | None, float | None, str]:
    rows = payload.get("balances")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        if "currentBalance" in payload:
            rows = [payload]
        else:
            return 0.0, 0.0, "USD"
    chosen = next((row for row in rows if str(row.get("currency", "")).upper() == "USD"), rows[0])
    return chosen.get("currentBalance"), chosen.get("buyingPower"), chosen.get("currency") or "USD"


@router.get("/balance")
async def get_balance(db: Session = Depends(get_db)):
    """Read the Polymarket US balance. Does not place orders."""
    from app.adapters.polymarket_us import PolymarketUSClient, PolymarketUSError
    from app.config import read_execution_mode, settings

    execution_mode = read_execution_mode()
    live_trading = execution_mode.allows_live_orders
    key_id = (settings.polymarket_key_id or "").strip()
    secret = (settings.polymarket_secret_key or "").strip()
    base = {
        "status": "ok",
        "connected": False,
        "keys_configured": bool(key_id and secret),
        "balance": None,
        "available_funds": None,
        "currency": "USD",
        "mode": "live" if live_trading else "paper",
        "live_trading": live_trading,
        "connection_error": None,
    }
    if not key_id or not secret:
        base["connection_error"] = "Polymarket US key ID and secret are not set"
        return base
    try:
        payload = PolymarketUSClient(key_id, secret).get_balances()
    except PolymarketUSError as exc:
        base["status"] = "error"
        base["connection_error"] = str(exc).replace(key_id, "").replace(secret, "").strip()
        return base
    except Exception:
        base["status"] = "error"
        base["connection_error"] = "Could not reach Polymarket US"
        return base

    current, buying_power, currency = _usd_balance(payload)
    base.update(
        {
            "connected": True,
            "balance": current,
            "available_funds": buying_power,
            "currency": currency,
        }
    )
    return base


@router.get("/pending-orders")
async def get_pending_orders(db: Session = Depends(get_db)):
    """Get all pending orders waiting for fills."""
    from app.models.order import OrderRequest

    pending = db.query(OrderRequest).filter_by(status="PENDING").all()

    return {
        "count": len(pending),
        "pending_orders": [
            {
                "order_id": o.id,
                "market": o.us_market_id,
                "side": o.side,
                "quantity": o.quantity,
                "limit_price": o.limit_price,
                "submitted_at": o.submitted_at.isoformat() if o.submitted_at else None,
            }
            for o in pending
        ],
    }
