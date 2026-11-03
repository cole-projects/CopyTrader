"""
Market mapping endpoints for International → US market matching.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import datetime
import logging

from app.database import get_db
from app.models.market import MarketMapping
from app.services.market_matcher import MarketMatcher, MarketCatalog

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/markets", tags=["market_mappings"])


@router.post("/sync-mappings")
async def sync_market_mappings(
    db: Session = Depends(get_db),
):
    """
    Sync and build market mappings.
    This would be called periodically to update the catalog.
    """
    try:
        # In a real implementation, this would:
        # 1. Fetch markets from Polymarket International API
        # 2. Fetch markets from Polymarket US API
        # 3. Match them using MarketMatcher
        # 4. Store verified mappings

        # For MVP, we provide a manual mapping endpoint instead
        return {
            "status": "ok",
            "message": "Use POST /markets/mappings/add to manually add verified mappings",
            "mappings_count": 0,
        }
    except Exception as e:
        logger.error(f"Error syncing mappings: {e}")
        return {"status": "error", "message": str(e)}


@router.post("/mappings/add")
async def add_market_mapping(
    international_market_id: str,
    us_market_id: str,
    event_name: str,
    outcome: str,
    is_verified: bool = True,
    verification_notes: str = "Manually verified",
    db: Session = Depends(get_db),
):
    """Add a verified market mapping."""
    try:
        # Check if already exists
        existing = db.query(MarketMapping).filter_by(
            international_market_id=international_market_id
        ).first()

        if existing:
            existing.us_market_id = us_market_id
            existing.is_verified = is_verified
            existing.verification_notes = verification_notes
            existing.updated_at = datetime.utcnow()
        else:
            mapping = MarketMapping(
                international_market_id=international_market_id,
                us_market_id=us_market_id,
                event_name=event_name,
                outcome=outcome,
                is_verified=is_verified,
                verification_notes=verification_notes,
            )
            db.add(mapping)

        db.commit()
        logger.info(
            f"Added mapping: {international_market_id} → {us_market_id}"
        )

        return {
            "status": "ok",
            "message": "Mapping added",
            "international_market_id": international_market_id,
            "us_market_id": us_market_id,
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error adding mapping: {e}")
        return {"status": "error", "message": str(e)}


@router.get("/mappings/lookup/{international_market_id}")
async def lookup_us_market(
    international_market_id: str,
    db: Session = Depends(get_db),
):
    """Look up US market ID for an International market."""
    mapping = db.query(MarketMapping).filter_by(
        international_market_id=international_market_id
    ).first()

    if not mapping:
        return {
            "status": "not_found",
            "message": "No mapping found for this market",
            "international_market_id": international_market_id,
        }

    if not mapping.is_verified or not mapping.us_market_id:
        return {
            "status": "unverified",
            "message": "Market mapping exists but is not verified",
            "international_market_id": international_market_id,
        }

    return {
        "status": "ok",
        "international_market_id": mapping.international_market_id,
        "us_market_id": mapping.us_market_id,
        "event_name": mapping.event_name,
        "outcome": mapping.outcome,
    }


@router.get("/mappings")
async def list_verified_mappings(
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """List all verified market mappings."""
    mappings = (
        db.query(MarketMapping)
        .filter_by(is_verified=True)
        .limit(limit)
        .all()
    )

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


@router.get("/mappings/unverified")
async def list_unverified_mappings(
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """List unverified market mappings (detected but no US match)."""
    mappings = (
        db.query(MarketMapping)
        .filter_by(is_verified=False)
        .limit(limit)
        .all()
    )

    return {
        "count": len(mappings),
        "unverified": [
            {
                "international_market_id": m.international_market_id,
                "event_name": m.event_name,
                "outcome": m.outcome,
                "notes": m.verification_notes,
            }
            for m in mappings
        ],
    }


@router.post("/mappings/{international_market_id}/verify")
async def verify_mapping(
    international_market_id: str,
    us_market_id: str,
    db: Session = Depends(get_db),
):
    """Verify a market mapping (mark as confirmed)."""
    try:
        mapping = db.query(MarketMapping).filter_by(
            international_market_id=international_market_id
        ).first()

        if not mapping:
            return {"status": "error", "message": "Mapping not found"}

        mapping.us_market_id = us_market_id
        mapping.is_verified = True
        mapping.verification_notes = "Manually verified by user"
        mapping.updated_at = datetime.utcnow()
        db.commit()

        logger.info(f"Verified mapping: {international_market_id} → {us_market_id}")

        return {
            "status": "ok",
            "message": "Mapping verified",
            "international_market_id": international_market_id,
            "us_market_id": us_market_id,
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error verifying mapping: {e}")
        return {"status": "error", "message": str(e)}
