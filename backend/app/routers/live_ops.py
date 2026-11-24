"""Live Trading, Execution Analytics, Performance and Trader Comparison. All read-only except the
reconcile trigger, which only writes pnl_reconciliations."""

from fastapi import APIRouter, Query

from app.database import SessionLocal
from app.services import live_dashboard, pnl_reconcile

router = APIRouter(prefix="/api/live", tags=["live"])


def _read(fn, *args):
    db = SessionLocal()
    try:
        return fn(db, *args)
    finally:
        db.close()


@router.get("/overview")
def overview():
    return _read(live_dashboard.live_overview)


@router.get("/execution")
def execution(days: int = Query(14, ge=1, le=60)):
    return _read(live_dashboard.execution_analytics, days)


@router.get("/performance")
def performance():
    data = _read(live_dashboard.performance)
    data["reconcile"] = pnl_reconcile.status()
    return data


@router.get("/comparison")
def comparison():
    return _read(live_dashboard.trader_comparison)


@router.post("/reconcile")
def reconcile():
    started = pnl_reconcile.run_once(SessionLocal)
    return {"started": started, **pnl_reconcile.status()}
