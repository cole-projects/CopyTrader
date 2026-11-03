from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.market import MarketMapping
from pydantic import BaseModel

router = APIRouter(prefix="/api/markets", tags=["markets"])


class MarketMappingCreate(BaseModel):
    international_market_id: str
    us_market_id: str
    event_name: str
    outcome: str
    verification_notes: str | None = None


class MarketMappingResponse(BaseModel):
    international_market_id: str
    us_market_id: str | None
    event_name: str
    outcome: str
    is_verified: bool
    verification_notes: str | None = None


@router.get("/mappings")
async def list_mappings(db: Session = Depends(get_db)):
    """List all market mappings (verified and unverified)."""
    mappings = db.query(MarketMapping).all()
    return {
        "total": len(mappings),
        "verified": len([m for m in mappings if m.is_verified]),
        "mappings": [
            {
                "international_market_id": m.international_market_id,
                "us_market_id": m.us_market_id,
                "event_name": m.event_name,
                "outcome": m.outcome,
                "is_verified": m.is_verified,
                "verification_notes": m.verification_notes,
            }
            for m in mappings
        ],
    }


@router.get("/mappings/verified")
async def list_verified_mappings(db: Session = Depends(get_db)):
    """List only verified market mappings (ready to use)."""
    mappings = db.query(MarketMapping).filter_by(is_verified=True).all()
    return {
        "count": len(mappings),
        "mappings": [
            {
                "international_market_id": m.international_market_id,
                "us_market_id": m.us_market_id,
                "event_name": m.event_name,
                "outcome": m.outcome,
            }
            for m in mappings
        ],
    }


@router.post("/mappings")
async def create_mapping(mapping: MarketMappingCreate, db: Session = Depends(get_db)):
    """Create or verify a market mapping."""
    # Check if mapping already exists
    existing = db.query(MarketMapping).filter_by(
        international_market_id=mapping.international_market_id,
        outcome=mapping.outcome,
    ).first()

    if existing:
        existing.us_market_id = mapping.us_market_id
        existing.event_name = mapping.event_name
        existing.is_verified = True
        existing.verification_notes = mapping.verification_notes
    else:
        existing = MarketMapping(
            international_market_id=mapping.international_market_id,
            us_market_id=mapping.us_market_id,
            event_name=mapping.event_name,
            outcome=mapping.outcome,
            is_verified=True,
            verification_notes=mapping.verification_notes,
        )
        db.add(existing)

    db.commit()
    return {
        "status": "ok",
        "message": f"Mapping created: {mapping.international_market_id}/{mapping.outcome} → {mapping.us_market_id}",
    }


@router.get("/mappings/{intl_market_id}/{outcome}")
async def get_mapping(
    intl_market_id: str, outcome: str, db: Session = Depends(get_db)
):
    """Get mapping for a specific international market and outcome."""
    mapping = db.query(MarketMapping).filter_by(
        international_market_id=intl_market_id,
        outcome=outcome,
    ).first()

    if not mapping:
        return {
            "status": "not_found",
            "message": f"No mapping for {intl_market_id}/{outcome}",
            "us_market_id": None,
            "is_verified": False,
        }

    return {
        "status": "ok",
        "international_market_id": mapping.international_market_id,
        "us_market_id": mapping.us_market_id,
        "event_name": mapping.event_name,
        "outcome": mapping.outcome,
        "is_verified": mapping.is_verified,
        "verification_notes": mapping.verification_notes,
    }


@router.delete("/mappings/{intl_market_id}/{outcome}")
async def delete_mapping(
    intl_market_id: str, outcome: str, db: Session = Depends(get_db)
):
    """Delete a market mapping."""
    mapping = db.query(MarketMapping).filter_by(
        international_market_id=intl_market_id,
        outcome=outcome,
    ).first()

    if not mapping:
        return {"status": "not_found", "message": "Mapping not found"}

    db.delete(mapping)
    db.commit()
    return {"status": "ok", "message": "Mapping deleted"}
