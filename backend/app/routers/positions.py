from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.order import Position, Fill
from app.services.clear_history import in_scoreboard
from app.services.market_labels import labels_for_slugs
from app.services.position_marks import refresh_open_marks
from app.services.win_rate import closed_win_stats
from app.timefmt import iso_utc

router = APIRouter(prefix="/api/positions", tags=["positions"])


def _unrealized(position: Position) -> float:
    if position.current_value_usd is None or position.entry_cost_usd is None:
        return 0.0
    return position.current_value_usd - position.entry_cost_usd


def _open_positions_payload(db: Session) -> dict:
    marks = refresh_open_marks(db)
    positions = db.query(Position).filter_by(status="OPEN").all()
    titles = labels_for_slugs(db, [p.us_market_id for p in positions])
    rows = []
    for p in positions:
        mark = marks.get(p.id) or {}
        title = mark.get("title") or titles.get(p.us_market_id)
        rows.append(
            {
                "id": p.id,
                "trader_wallet": p.source_trader_wallet,
                "market": title or p.us_market_id,
                "title": title,
                "slug": p.us_market_id,
                "outcome": p.outcome,
                "side": p.side,
                "quantity": p.quantity_held,
                "entry_price": p.entry_price,
                "entry_cost": p.entry_cost_usd,
                "current_price": p.current_price,
                "current_value": p.current_value_usd,
                "unrealized_pnl": _unrealized(p),
                "opened_at": iso_utc(p.opened_at),
            }
        )
    return {"count": len(rows), "positions": rows}


@router.get("/")
async def list_open_positions(db: Session = Depends(get_db)):
    """List all open positions."""
    return _open_positions_payload(db)


@router.get("/open")
async def list_open_positions_path(db: Session = Depends(get_db)):
    """Same list, on a path the dashboard proxy can fetch without a slash redirect."""
    return _open_positions_payload(db)


@router.get("/history")
async def position_history(db: Session = Depends(get_db)):
    """Get closed positions (trade history)."""
    closed = (
        db.query(Position)
        .filter_by(status="CLOSED")
        .order_by(Position.closed_at.desc(), Position.opened_at.desc())
        .all()
    )
    titles = labels_for_slugs(db, [p.us_market_id for p in closed])

    return {
        "count": len(closed),
        "closed_positions": [
            {
                "id": p.id,
                "market": titles.get(p.us_market_id) or p.us_market_id,
                "title": titles.get(p.us_market_id),
                "slug": p.us_market_id,
                "outcome": p.outcome,
                "side": p.side,
                "quantity": p.quantity_held,
                "entry_price": p.entry_price,
                "entry_cost": p.entry_cost_usd,
                "exit_price": p.current_price,
                "exit_value": p.current_value_usd,
                "pnl": p.pnl_usd,
                "pnl_percent": (p.pnl_usd / p.entry_cost_usd * 100)
                if p.entry_cost_usd and p.entry_cost_usd > 0
                else 0,
                "is_live": bool(p.is_live),
                "close_number": p.close_number,
                "opened_at": iso_utc(p.opened_at),
                "closed_at": iso_utc(p.closed_at),
            }
            for p in closed
        ],
    }


@router.get("/{position_id}")
async def get_position(position_id: str, db: Session = Depends(get_db)):
    """Get details of a specific position."""
    position = db.query(Position).filter_by(id=position_id).first()

    if not position:
        return {"status": "not_found", "message": f"Position {position_id} not found"}

    # Get associated fills
    fills = (
        db.query(Fill).filter_by(order_request_id=position_id).all()
    )  # Simplified; real impl would use order_request_id

    return {
        "status": "ok",
        "position": {
            "id": position.id,
            "market": position.us_market_id,
            "outcome": position.outcome,
            "side": position.side,
            "quantity": position.quantity_held,
            "entry_price": position.entry_price,
            "entry_cost": position.entry_cost_usd,
            "current_price": position.current_price,
            "current_value": position.current_value_usd,
            "pnl": position.pnl_usd,
            "status": position.status,
            "close_number": position.close_number,
            "opened_at": iso_utc(position.opened_at),
            "closed_at": iso_utc(position.closed_at),
        },
        "fills": [
            {
                "fill_id": f.id,
                "quantity": f.quantity,
                "price": f.fill_price,
                "amount": f.fill_amount_usd,
                "timestamp": iso_utc(f.filled_at),
            }
            for f in fills
        ],
    }


@router.post("/{position_id}/close")
async def close_position(position_id: str, current_price: float | None = None, db: Session = Depends(get_db)):
    """Close a position. Live positions are sold on Polymarket US before being marked closed."""
    from app.services.position_closer import close_positions

    position = db.query(Position).filter_by(id=position_id).first()

    if not position:
        return {"status": "not_found", "message": f"Position {position_id} not found"}

    if position.status != "OPEN":
        return {
            "status": "error",
            "message": f"Position is {position.status}, not OPEN",
        }

    if position.is_live:
        group = db.query(Position).filter_by(status="OPEN", is_live=True, us_market_id=position.us_market_id).all()
    else:
        group = [position]
    results = close_positions(db, group, paper_price=current_price)
    mine = next((r for r in results if r["position_id"] == position_id), results[0])

    if not mine["status"].startswith("closed"):
        return {"status": "error", "message": mine.get("error", "Position is still open")}

    entry_cost = position.entry_cost_usd or 0
    return {
        "status": "ok",
        "message": f"Position {position_id} closed",
        "result": {
            "exit_price": mine["exit_price"],
            "exit_value": position.current_value_usd,
            "entry_cost": entry_cost,
            "pnl": mine["pnl"],
            "pnl_percent": (mine["pnl"] / entry_cost * 100) if entry_cost > 0 else 0,
        },
    }


@router.get("/summary/portfolio")
async def portfolio_summary(db: Session = Depends(get_db)):
    """Get overall portfolio summary."""
    refresh_open_marks(db)
    open_positions = db.query(Position).filter_by(status="OPEN").all()
    closed_positions = [
        row
        for row in db.query(Position).filter_by(status="CLOSED").all()
        if in_scoreboard(row.closed_at or row.opened_at)
    ]

    total_cost = sum(p.entry_cost_usd or 0 for p in open_positions)
    total_value = sum(p.current_value_usd or 0 for p in open_positions)
    unrealized_pnl = sum(_unrealized(p) for p in open_positions)

    realized_pnl = sum(p.pnl_usd or 0 for p in closed_positions)
    wins = closed_win_stats(p.pnl_usd for p in closed_positions)

    return {
        "status": "ok",
        "summary": {
            "open_positions": len(open_positions),
            "closed_positions": len(closed_positions),
            "total_trades_executed": len(open_positions) + len(closed_positions),
            "total_cost_open": total_cost,
            "total_value_open": total_value,
            "unrealized_pnl": unrealized_pnl,
            "unrealized_pnl_percent": (unrealized_pnl / total_cost * 100)
            if total_cost > 0
            else 0,
            "realized_pnl": realized_pnl,
            "total_pnl": unrealized_pnl + realized_pnl,
            "winning_trades": wins["winning_trades"],
            "win_rate_pct": wins["win_rate_pct"],
        },
    }
