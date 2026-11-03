from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db

router = APIRouter(prefix="/api/account", tags=["account"])


@router.get("/status")
async def account_status(db: Session = Depends(get_db)):
    return {"status": "ok", "message": "Account endpoint stub"}
