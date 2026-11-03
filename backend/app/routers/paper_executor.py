"""
Paper trading execution endpoints.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.paper_executor import PaperExecutor

router = APIRouter(prefix="/api/paper-execution", tags=["paper_trading"])


@router.post("/execute-ready-trades")
async def execute_ready_trades(db: Session = Depends(get_db)):
    """
    Execute all READY_TO_SUBMIT trades in paper mode.
    Creates orders, simulates fills, and records positions.
    """
    result = PaperExecutor.process_ready_trades(db)
    return result
