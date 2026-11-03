from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db

router = APIRouter(prefix="/api/account", tags=["account"])


@router.get("/status")
async def account_status(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Account endpoint stub"}


@router.get("/positions")
async def list_positions(db: Session = Depends(get_db)):
    return {"positions": [], "status": "ok"}


@router.post("/close-position/{position_id}")
async def close_position(position_id: str, db: Session = Depends(get_db)):
    return {"status": "ok", "message": f"Closed position {position_id}"}


@router.post("/close-all")
async def close_all(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Closed all positions"}
