from fastapi import APIRouter

from app.database import SessionLocal
from app.services import trader_report
from app.services.sport_stats import sport_stats

router = APIRouter(prefix="/api/report", tags=["report"])


@router.get("")
def get_report():
    """Trader CLV scores and his-vs-our P&L. Built in the background; `refreshing` while it rebuilds."""
    return trader_report.snapshot(SessionLocal)


@router.post("/refresh")
def refresh_report():
    return trader_report.snapshot(SessionLocal, force=True)


@router.get("/sports")
def sports_report():
    """NBA vs NFL. Results are live from the database; scores and delay cost come from the trader report."""
    db = SessionLocal()
    try:
        live = sport_stats(db)
    finally:
        db.close()
    snap = trader_report.snapshot(SessionLocal)
    report = snap["report"] or {}
    return {
        **live,
        "his_score": [
            {"wallet": t["wallet"], "nickname": t.get("nickname"), "by_sport": t.get("by_sport")}
            for t in report.get("traders", [])
        ],
        "your_score": (report.get("us") or {}).get("by_sport"),
        "delay": (report.get("slippage") or {}).get("by_sport"),
        "scores_updated_at": report.get("generated_at"),
        "refreshing": snap["refreshing"],
    }
