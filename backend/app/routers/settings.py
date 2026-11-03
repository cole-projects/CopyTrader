from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/")
async def get_settings(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Settings endpoint stub"}


@router.put("/")
async def update_settings(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Settings updated"}


@router.get("/traders")
async def list_traders(db: Session = Depends(get_db)):
    return {"traders": [], "status": "ok"}


@router.post("/traders")
async def add_trader(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Trader added"}


@router.delete("/traders/{wallet}")
async def remove_trader(wallet: str, db: Session = Depends(get_db)):
    return {"status": "ok", "message": f"Removed trader {wallet}"}
