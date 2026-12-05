from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime
from uuid import uuid4
from app.database import get_db
from app.models.paper_trading import PaperPosition, PaperOrder, PaperAccount
from app.models.settings import StrategySettings
from app.services.adaptive import rates_for_wallet, seed_wallet_rates
from app.services.clear_history import in_scoreboard, in_window, previous_windows
from app.services.close_number import assign_close_number
from app.services.fees import net_exit_value
from app.services.paper_backtest import clear_paper_source, run_paper_backtest, set_paper_source
from app.services.paper_copy import copy_new_paper_trades
from app.services.paper_marks import mark_paper_positions
from app.services.win_rate import closed_win_stats
from app.timefmt import iso_utc


def _paper_strategy(db: Session) -> StrategySettings:
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    if not strategy:
        strategy = StrategySettings(id="singleton", paper_automation_paused=True)
        db.add(strategy)
        db.flush()
    return strategy

router = APIRouter(prefix="/api/paper", tags=["paper_trading"])


@router.get("/positions")
async def get_paper_positions(db: Session = Depends(get_db)):
    """Get all open paper trading positions."""
    copy_new_paper_trades(db)
    mark_paper_positions(db)
    positions = db.query(PaperPosition).filter_by(status="OPEN").all()

    return {
        "count": len(positions),
        "positions": [
            {
                "id": p.id,
                "market": p.market,
                "outcome": p.outcome,
                "side": p.side,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "entry_cost": p.entry_cost,
                "current_price": p.current_price or p.entry_price,
                "unrealized_pnl": p.unrealized_pnl or 0,
                "opened_at": iso_utc(p.opened_at),
            }
            for p in positions
        ],
    }


@router.get("/portfolio-summary")
async def get_paper_portfolio_summary(db: Session = Depends(get_db)):
    """Get paper trading portfolio summary."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        return {
            "open_positions": 0,
            "closed_positions": 0,
            "total_trades_executed": 0,
            "realized_pnl": 0.0,
            "unrealized_pnl": 0.0,
            "total_pnl": 0.0,
            "total_cost_open": 0.0,
            "pending_orders": 0,
            "max_open_exposure_usd": 50.0,
            "paper_automation_paused": True,
            "winning_trades": 0,
            "win_rate_pct": None,
        }

    copy_new_paper_trades(db)
    mark_paper_positions(db)
    db.refresh(account)
    open_rows = db.query(PaperPosition).filter_by(status="OPEN").all()
    closed_rows = [
        row
        for row in db.query(PaperPosition).filter_by(status="CLOSED").all()
        if in_scoreboard(row.closed_at or row.opened_at)
    ]
    pending_orders = db.query(PaperOrder).filter_by(status="PENDING").count()
    unrealized = sum(pos.unrealized_pnl or 0 for pos in open_rows)
    realized = sum(row.unrealized_pnl or 0 for row in closed_rows)
    exposure = sum(pos.entry_cost or 0 for pos in open_rows)
    strategy = _paper_strategy(db)
    wins = closed_win_stats(row.unrealized_pnl for row in closed_rows)

    return {
        "open_positions": len(open_rows),
        "closed_positions": len(closed_rows),
        "total_trades_executed": len(open_rows) + len(closed_rows),
        "realized_pnl": realized,
        "unrealized_pnl": unrealized,
        "total_pnl": realized + unrealized,
        "total_cost_open": exposure,
        "pending_orders": pending_orders,
        "max_open_exposure_usd": strategy.paper_max_open_exposure_usd or 50.0,
        "paper_automation_paused": bool(strategy.paper_automation_paused),
        "winning_trades": wins["winning_trades"],
        "win_rate_pct": wins["win_rate_pct"],
    }


@router.get("/previous")
async def get_paper_previous(db: Session = Depends(get_db)):
    """Paper results of each earlier strategy (e.g. BreakTheBank), kept after the scoreboard reset.

    Same figures as the Paper page's Total P&L / Win rate / Trades, for that strategy's window only.
    Paper funds (the balance) are not split; like Portfolio on Account, they carry on.
    """
    rows = db.query(PaperPosition).all()
    out = []
    for name, start, end in previous_windows():
        lots = [r for r in rows if in_window(r.closed_at or r.opened_at, start, end)]
        closed = [r for r in lots if r.status == "CLOSED"]
        pnl = [r.unrealized_pnl or 0 for r in closed]
        wins = closed_win_stats(pnl)
        out.append({
            "name": name,
            "start": iso_utc(start),
            "end": iso_utc(end),
            "trades": len(lots),
            "closed": len(closed),
            "still_open": len(lots) - len(closed),
            "winning_trades": wins["winning_trades"],
            "win_rate_pct": wins["win_rate_pct"],
            "realized_pnl": round(sum(pnl), 2),
            "staked": round(sum(r.entry_cost or 0 for r in closed), 2),
        })
    return {"status": "ok", "strategies": out}


@router.get("/balance")
async def get_paper_balance(db: Session = Depends(get_db)):
    """Get paper trading account balance."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        account = PaperAccount(id="singleton", current_balance=10000.0, initial_balance=10000.0)
        db.add(account)
        db.commit()

    rates = rates_for_wallet(db, account.test_wallet) if account.test_wallet else {}
    return {
        "current_balance": account.current_balance,
        "initial_balance": account.initial_balance,
        "available_funds": account.current_balance,
        "test_wallet": account.test_wallet or "Not set",
        "mode": "paper",
        "nba_win_rate": rates.get("nba"),
        "nfl_win_rate": rates.get("nfl"),
    }


@router.get("/account")
async def get_paper_account(db: Session = Depends(get_db)):
    """Get paper trading account details."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        account = PaperAccount(id="singleton")
        db.add(account)
        db.commit()

    return {
        "test_wallet": account.test_wallet,
        "initial_balance": account.initial_balance,
        "current_balance": account.current_balance,
        "total_trades": account.total_trades,
        "realized_pnl": account.realized_pnl,
        "unrealized_pnl": account.unrealized_pnl,
    }


@router.post("/account/setup")
async def setup_paper_account(wallet: str, initial_balance: float, db: Session = Depends(get_db)):
    """Setup or reset paper trading account."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        account = PaperAccount(
            id="singleton",
            test_wallet=wallet,
            initial_balance=initial_balance,
            current_balance=initial_balance,
        )
        db.add(account)
    else:
        account.test_wallet = wallet
        account.initial_balance = initial_balance
        account.current_balance = initial_balance
        account.realized_pnl = 0.0
        account.unrealized_pnl = 0.0
        account.total_trades = 0

        # Clear all paper positions and orders
        db.query(PaperPosition).delete()
        db.query(PaperOrder).delete()

    db.commit()

    return {
        "status": "ok",
        "message": "Paper account setup complete",
        "test_wallet": wallet,
        "initial_balance": initial_balance,
    }


@router.post("/position/open")
async def open_paper_position(
    market: str,
    outcome: str,
    side: str,
    quantity: float,
    entry_price: float,
    db: Session = Depends(get_db),
):
    """Manually open a paper trading position."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        account = PaperAccount(id="singleton")
        db.add(account)
        db.commit()

    position_id = str(uuid4())
    entry_cost = quantity * entry_price

    position = PaperPosition(
        id=position_id,
        market=market,
        outcome=outcome,
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        current_price=entry_price,
        entry_cost=entry_cost,
        current_value=entry_cost,
        unrealized_pnl=0.0,
        status="OPEN",
        opened_at=datetime.utcnow(),
    )

    db.add(position)
    account.total_trades += 1
    db.commit()

    return {
        "status": "ok",
        "position_id": position_id,
        "message": f"Opened {side} {quantity} of {outcome} at ${entry_price}",
    }


def _close_one_paper_position(
    position: PaperPosition,
    account: Optional[PaperAccount],
    exit_price: Optional[float] = None,
    db: Optional[Session] = None,
) -> dict:
    """Mark one paper lot closed and return proceeds. Open subtracted cost, so close credits exit value."""
    price = exit_price if exit_price is not None else (position.current_price or position.entry_price or 0.0)
    exit_value = net_exit_value((position.quantity or 0.0) * price)
    pnl = exit_value - (position.entry_cost or 0.0)
    position.current_price = price
    position.current_value = exit_value
    position.unrealized_pnl = pnl
    position.status = "CLOSED"
    position.closed_at = datetime.utcnow()
    if db is not None:
        assign_close_number(db, position)
    if account:
        account.realized_pnl = (account.realized_pnl or 0.0) + pnl
        account.current_balance = (account.current_balance or 0.0) + exit_value
    return {"pnl": pnl, "exit_price": price, "exit_value": exit_value, "close_number": position.close_number}


@router.post("/position/{position_id}/close")
async def close_paper_position(
    position_id: str,
    exit_price: Optional[float] = None,
    db: Session = Depends(get_db),
):
    """Close one paper trading position at the given price, or the current mark."""
    position = db.query(PaperPosition).filter_by(id=position_id).first()

    if not position:
        return {"status": "error", "message": "Position not found"}

    if position.status != "OPEN":
        return {"status": "error", "message": "Position already closed"}

    if exit_price is None:
        mark_paper_positions(db)
        db.refresh(position)
        if position.status != "OPEN":
            return {
                "status": "ok",
                "message": f"Closed position with ${(position.unrealized_pnl or 0):.2f} P&L",
                "pnl": position.unrealized_pnl or 0,
                "exit_price": position.current_price,
                "exit_value": position.current_value,
                "close_number": position.close_number,
            }

    account = db.query(PaperAccount).filter_by(id="singleton").first()
    closed = _close_one_paper_position(position, account, exit_price, db=db)
    db.commit()

    return {
        "status": "ok",
        "message": f"Closed position with ${closed['pnl']:.2f} P&L",
        "pnl": closed["pnl"],
        "exit_price": closed["exit_price"],
        "exit_value": closed["exit_value"],
        "close_number": closed.get("close_number"),
    }


@router.post("/close-all")
async def close_all_paper_positions(db: Session = Depends(get_db)):
    """Close all open paper positions at the current mark."""
    mark_paper_positions(db)
    open_positions = db.query(PaperPosition).filter_by(status="OPEN").all()

    if not open_positions:
        return {"status": "ok", "closed": 0, "total_pnl": 0.0, "message": "No open positions"}

    account = db.query(PaperAccount).filter_by(id="singleton").first()
    total_pnl = 0.0
    for position in open_positions:
        closed = _close_one_paper_position(position, account, db=db)
        total_pnl += closed["pnl"]

    db.commit()

    return {
        "status": "ok",
        "closed": len(open_positions),
        "total_pnl": total_pnl,
        "message": f"Closed {len(open_positions)} positions",
    }


@router.post("/reset")
async def reset_paper_account(db: Session = Depends(get_db)):
    """Reset paper trading account (clear all trades)."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if account:
        account.current_balance = account.initial_balance
        account.realized_pnl = 0.0
        account.unrealized_pnl = 0.0
        account.total_trades = 0

    db.query(PaperPosition).delete()
    db.query(PaperOrder).delete()
    db.commit()

    return {
        "status": "ok",
        "message": "Paper account reset",
    }


@router.get("/history")
async def paper_history(db: Session = Depends(get_db)):
    closed = (
        db.query(PaperPosition)
        .filter_by(status="CLOSED")
        .order_by(PaperPosition.closed_at.desc(), PaperPosition.opened_at.desc())
        .all()
    )
    return {
        "count": len(closed),
        "closed_positions": [
            {
                "id": p.id,
                "market": p.market,
                "outcome": p.outcome,
                "side": p.side,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "entry_cost": p.entry_cost,
                "exit_price": p.current_price,
                "exit_value": p.current_value,
                "pnl": p.unrealized_pnl,
                "close_number": p.close_number,
                "opened_at": iso_utc(p.opened_at),
                "closed_at": iso_utc(p.closed_at),
            }
            for p in closed
        ],
    }


@router.post("/source")
async def set_paper_copy_source(
    wallet: str,
    nba_win_rate: Optional[float] = None,
    nfl_win_rate: Optional[float] = None,
    db: Session = Depends(get_db),
):
    try:
        rates = seed_wallet_rates(db, wallet, nba_win_rate, nfl_win_rate)
        account = set_paper_source(db, wallet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "status": "ok",
        "wallet": account.test_wallet,
        "nba_win_rate": rates.get("nba"),
        "nfl_win_rate": rates.get("nfl"),
    }


@router.delete("/source")
async def clear_paper_copy_source(db: Session = Depends(get_db)):
    account = clear_paper_source(db)
    return {
        "status": "ok",
        "wallet": account.test_wallet,
        "message": "Paper wallet removed. Existing paper positions stay open.",
    }


@router.post("/backtest")
async def paper_backtest(
    wallet: str,
    limit: int = 50,
    sports_only: bool = True,
    db: Session = Depends(get_db),
):
    try:
        return run_paper_backtest(db, wallet, limit=limit, sports_only=sports_only)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not load that wallet: {exc}") from exc


@router.post("/pause")
async def pause_paper_monitoring(db: Session = Depends(get_db)):
    strategy = _paper_strategy(db)
    strategy.paper_automation_paused = True
    db.commit()
    return {
        "status": "ok",
        "message": "Paper monitoring paused. Existing paper positions stay open.",
        "paper_automation_paused": True,
    }


@router.post("/resume")
async def resume_paper_monitoring(db: Session = Depends(get_db)):
    strategy = _paper_strategy(db)
    strategy.paper_automation_paused = False
    db.commit()
    tick = copy_new_paper_trades(db, force=True)
    return {
        "status": "ok",
        "message": "Paper monitoring resumed",
        "paper_automation_paused": False,
        "copied": tick.get("copied", 0),
    }


@router.post("/emergency-stop")
async def paper_emergency_stop(db: Session = Depends(get_db)):
    strategy = _paper_strategy(db)
    strategy.paper_automation_paused = True
    pending = (
        db.query(PaperOrder)
        .filter(PaperOrder.status.in_(["PENDING", "WAITING_FOR_PRICE"]))
        .all()
    )
    for order in pending:
        order.status = "CANCELLED"
    db.commit()
    return {
        "status": "ok",
        "message": "Paper emergency stop. New paper copies are blocked.",
        "paper_automation_paused": True,
        "pending_cancelled": len(pending),
    }
