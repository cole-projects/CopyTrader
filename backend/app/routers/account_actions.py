from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import datetime
from app.database import get_db
from app.models.order import Position
from app.models.settings import StrategySettings
from app.timefmt import iso_utc

router = APIRouter(prefix="/api/account", tags=["account"])


@router.post("/close-all")
async def close_all_positions(db: Session = Depends(get_db)):
    """Close all open positions with confirmation."""
    from app.services.position_closer import close_positions

    open_positions = db.query(Position).filter_by(status="OPEN").all()

    if not open_positions:
        return {"status": "ok", "message": "No open positions to close", "closed": 0}

    results = close_positions(db, open_positions)
    closed_count = sum(1 for r in results if r["status"].startswith("closed"))
    still_open = len(open_positions) - closed_count
    message = f"Closed {closed_count} of {len(open_positions)} positions"
    if still_open:
        message += f". {still_open} still open. See the reasons below."

    return {
        "status": "ok" if not still_open else "partial",
        "message": message,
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


def _number(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _usd_balance(payload: dict) -> tuple[float | None, float | None, float | None, str]:
    rows = payload.get("balances")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows:
        if "currentBalance" in payload:
            rows = [payload]
        else:
            return 0.0, 0.0, None, "USD"
    chosen = next((row for row in rows if str(row.get("currency", "")).upper() == "USD"), rows[0])
    return (
        _number(chosen.get("currentBalance")),
        _number(chosen.get("buyingPower")),
        _number(chosen.get("assetNotional")),
        chosen.get("currency") or "USD",
    )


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

    current, buying_power, asset_notional, currency = _usd_balance(payload)
    from app.services.position_marks import load_us_positions, portfolio_value, reported_account_value

    marks = None
    if asset_notional is None and current is not None:
        loaded = load_us_positions()
        if loaded is not None:
            marks = portfolio_value(0.0, loaded)
    shown, cash = reported_account_value(current, asset_notional, marks)
    if shown is None:
        shown = current
    base.update(
        {
            "connected": True,
            "balance": shown,
            "available_funds": cash if cash is not None else buying_power,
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
                "submitted_at": iso_utc(o.submitted_at),
            }
            for o in pending
        ],
    }
