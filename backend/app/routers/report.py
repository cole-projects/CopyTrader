from fastapi import APIRouter

from app.database import SessionLocal
from app.services import trader_report

router = APIRouter(prefix="/api/report", tags=["report"])


@router.get("")
def get_report():
    """Trader CLV scores and his-vs-our P&L. Built in the background; `refreshing` while it rebuilds."""
    return trader_report.snapshot(SessionLocal)


@router.post("/refresh")
def refresh_report():
    return trader_report.snapshot(SessionLocal, force=True)
