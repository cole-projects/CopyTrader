from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import datetime
from uuid import uuid4
from app.database import get_db
from app.models.paper_trading import PaperPosition, PaperOrder, PaperAccount

router = APIRouter(prefix="/api/paper", tags=["paper_trading"])


@router.get("/positions")
async def get_paper_positions(db: Session = Depends(get_db)):
    """Get all open paper trading positions."""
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
                "current_price": p.current_price or p.entry_price,
                "unrealized_pnl": p.unrealized_pnl or 0,
                "opened_at": p.opened_at.isoformat() if p.opened_at else None,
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
        }

    open_positions = db.query(PaperPosition).filter_by(status="OPEN").count()
    closed_positions = db.query(PaperPosition).filter_by(status="CLOSED").count()

    unrealized = 0.0
    for pos in db.query(PaperPosition).filter_by(status="OPEN").all():
        unrealized += pos.unrealized_pnl or 0

    return {
        "open_positions": open_positions,
        "closed_positions": closed_positions,
        "total_trades_executed": account.total_trades,
        "realized_pnl": account.realized_pnl,
        "unrealized_pnl": unrealized,
        "total_pnl": account.realized_pnl + unrealized,
    }


@router.get("/balance")
async def get_paper_balance(db: Session = Depends(get_db)):
    """Get paper trading account balance."""
    account = db.query(PaperAccount).filter_by(id="singleton").first()

    if not account:
        account = PaperAccount(id="singleton", current_balance=10000.0, initial_balance=10000.0)
        db.add(account)
        db.commit()

    return {
        "current_balance": account.current_balance,
        "initial_balance": account.initial_balance,
        "available_funds": account.current_balance,
        "test_wallet": account.test_wallet or "Not set",
        "mode": "paper",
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


@router.post("/position/{position_id}/close")
async def close_paper_position(
    position_id: str,
    exit_price: float,
    db: Session = Depends(get_db),
):
    """Close a paper trading position."""
    position = db.query(PaperPosition).filter_by(id=position_id).first()

    if not position:
        return {"status": "error", "message": "Position not found"}

    if position.status == "CLOSED":
        return {"status": "error", "message": "Position already closed"}

    exit_value = position.quantity * exit_price
    pnl = exit_value - position.entry_cost

    position.current_price = exit_price
    position.current_value = exit_value
    position.unrealized_pnl = pnl
    position.status = "CLOSED"
    position.closed_at = datetime.utcnow()

    account = db.query(PaperAccount).filter_by(id="singleton").first()
    if account:
        account.realized_pnl += pnl
        account.current_balance += pnl

    db.commit()

    return {
        "status": "ok",
        "message": f"Closed position with ${pnl:.2f} P&L",
        "pnl": pnl,
        "exit_price": exit_price,
    }


@router.post("/close-all")
async def close_all_paper_positions(db: Session = Depends(get_db)):
    """Close all open paper positions."""
    open_positions = db.query(PaperPosition).filter_by(status="OPEN").all()

    if not open_positions:
        return {"status": "ok", "closed": 0, "message": "No open positions"}

    total_pnl = 0.0
    for position in open_positions:
        pnl = position.unrealized_pnl or 0
        total_pnl += pnl
        position.status = "CLOSED"
        position.closed_at = datetime.utcnow()

    account = db.query(PaperAccount).filter_by(id="singleton").first()
    if account:
        account.realized_pnl += total_pnl
        account.current_balance += total_pnl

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
