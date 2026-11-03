"""
Trade processing service: detects → matches → risk checks → fills.
"""
import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from uuid import uuid4

from app.models.signal import SourceTradeEvent, CopyOpportunity
from app.models.market import MarketMapping
from app.models.settings import StrategySettings
from app.models.order import Position

logger = logging.getLogger(__name__)


class TradeProcessor:
    """Process detected source trades through the full copy workflow."""

    @staticmethod
    def find_market_mapping(
        intl_market_id: str,
        db: Session,
    ) -> dict:
        """Look up US market mapping for International market."""
        mapping = db.query(MarketMapping).filter_by(
            international_market_id=intl_market_id,
            is_verified=True,
        ).first()

        if not mapping:
            return {"status": "no_match", "us_market_id": None}

        return {"status": "matched", "us_market_id": mapping.us_market_id}

    @staticmethod
    def check_signal_expiration(
        source_timestamp: datetime,
        max_age_seconds: int,
    ) -> dict:
        """Check if signal is still within the time window."""
        age = datetime.utcnow() - source_timestamp
        max_age = timedelta(seconds=max_age_seconds)

        if age > max_age:
            return {"status": "expired", "reason": "SIGNAL_EXPIRED"}

        return {"status": "valid", "age_seconds": int(age.total_seconds())}

    @staticmethod
    def check_price_tolerance(
        source_price: float,
        max_executable_price: float,
        side: str,
        max_tolerance_cents: float,
    ) -> dict:
        """Check if price is within tolerance."""
        tolerance_dollars = max_tolerance_cents / 100
        acceptable_max = source_price + tolerance_dollars

        if max_executable_price > acceptable_max:
            return {
                "status": "too_expensive",
                "reason": "PRICE_TOLERANCE",
                "source_price": source_price,
                "max_acceptable": acceptable_max,
                "best_available": max_executable_price,
            }

        return {"status": "acceptable", "executable_price": max_executable_price}

    @staticmethod
    def check_exposure_capacity(
        current_exposure: float,
        stake_usd: float,
        max_exposure: float,
    ) -> dict:
        """Check if new stake would exceed exposure cap."""
        new_total = current_exposure + stake_usd

        if new_total > max_exposure:
            return {
                "status": "over_limit",
                "reason": "EXPOSURE_LIMIT",
                "current_exposure": current_exposure,
                "new_stake": stake_usd,
                "total_would_be": new_total,
                "max_allowed": max_exposure,
            }

        return {
            "status": "within_capacity",
            "available_capacity": max_exposure - new_total,
        }

    @staticmethod
    def check_duplicate_position(
        trader_wallet: str,
        us_market_id: str,
        outcome: str,
        db: Session,
    ) -> dict:
        """Check if position already exists for this market/outcome."""
        existing = (
            db.query(Position)
            .filter_by(
                source_trader_wallet=trader_wallet,
                us_market_id=us_market_id,
                outcome=outcome,
                status="OPEN",
            )
            .first()
        )

        if existing:
            return {
                "status": "duplicate",
                "reason": "POSITION_ALREADY_OPEN",
                "existing_position_id": existing.id,
            }

        return {"status": "no_duplicate"}

    @classmethod
    def evaluate_trade(
        cls,
        source_event: SourceTradeEvent,
        settings: StrategySettings,
        db: Session,
    ) -> dict:
        """Run full eligibility check on a detected trade."""

        # 1. Market mapping
        mapping = cls.find_market_mapping(source_event.international_market_id, db)
        if mapping["status"] != "matched":
            return {
                "status": "skipped",
                "reason_code": "NO_MARKET_MATCH",
                "message": "No verified US market mapping found",
            }

        us_market_id = mapping["us_market_id"]

        # 2. Signal expiration
        expiry = cls.check_signal_expiration(
            source_event.source_timestamp,
            settings.max_signal_age_seconds,
        )
        if expiry["status"] != "valid":
            return {
                "status": "skipped",
                "reason_code": expiry["reason"],
                "message": f"Signal age: {expiry.get('age_seconds', 0)}s",
            }

        # 3. Price tolerance (simplified - assume we have current US price)
        # In real impl, would fetch from market data
        current_us_price = source_event.price  # Placeholder
        tolerance_check = cls.check_price_tolerance(
            source_event.price,
            current_us_price,
            source_event.side,
            settings.max_price_difference_cents,
        )
        if tolerance_check["status"] != "acceptable":
            return {
                "status": "skipped",
                "reason_code": tolerance_check["reason"],
                "message": f"Source: ${source_event.price}, Best US: ${tolerance_check.get('best_available', 0)}",
            }

        # 4. Exposure check
        # In real impl, would calculate current total exposure
        current_exposure = 0  # Placeholder
        capacity_check = cls.check_exposure_capacity(
            current_exposure,
            settings.fixed_stake_usd,
            settings.max_open_exposure_usd,
        )
        if capacity_check["status"] != "within_capacity":
            return {
                "status": "skipped",
                "reason_code": capacity_check["reason"],
                "message": f"Would reach {capacity_check.get('total_would_be', 0)} of {capacity_check.get('max_allowed', 0)}",
            }

        # 5. Duplicate position check
        dup_check = cls.check_duplicate_position(
            source_event.source_trader_wallet,
            us_market_id,
            source_event.outcome,
            db,
        )
        if dup_check["status"] != "no_duplicate":
            return {
                "status": "skipped",
                "reason_code": dup_check["reason"],
                "message": "Position already open for this market/outcome",
            }

        # All checks passed
        return {
            "status": "ready",
            "us_market_id": us_market_id,
            "executable_price": current_us_price,
            "stake": settings.fixed_stake_usd,
        }

    @classmethod
    def process_detected_trades(
        cls,
        db: Session,
    ) -> dict:
        """
        Process all unprocessed detected trades through the risk engine.
        """
        try:
            # Get unprocessed source events (no corresponding CopyOpportunity)
            processed_ids = (
                db.query(CopyOpportunity.source_trade_event_id)
                .distinct()
                .all()
            )
            processed_ids = [p[0] for p in processed_ids]

            unprocessed = db.query(SourceTradeEvent).all()
            unprocessed = [
                e for e in unprocessed if e.id not in processed_ids
            ]

            if not unprocessed:
                return {
                    "status": "ok",
                    "trades_checked": 0,
                    "opportunities_created": 0,
                }

            # Get current settings
            settings = db.query(StrategySettings).filter_by(
                id="singleton"
            ).first()

            if not settings:
                return {
                    "status": "error",
                    "message": "Strategy settings not configured",
                }

            ready_count = 0
            skipped_count = 0

            for event in unprocessed:
                # Evaluate the trade
                result = cls.evaluate_trade(event, settings, db)

                # Create CopyOpportunity record
                opportunity = CopyOpportunity(
                    id=str(uuid4()),
                    source_trade_event_id=event.id,
                    international_market_id=event.international_market_id,
                    us_market_id=result.get("us_market_id"),
                    outcome=event.outcome,
                    side=event.side,
                    source_price=event.price,
                    max_executable_price=result.get("executable_price"),
                    status="READY_TO_SUBMIT" if result["status"] == "ready" else "SKIPPED",
                    reason_code=None if result["status"] == "ready" else result.get("reason_code"),
                    eligibility_checked_at=datetime.utcnow(),
                    diagnostic_log=result.get("message", ""),
                )
                db.add(opportunity)

                if result["status"] == "ready":
                    ready_count += 1
                    logger.info(f"Trade ready to copy: {event.id}")
                else:
                    skipped_count += 1
                    logger.info(f"Trade skipped: {result.get('reason_code')}")

            db.commit()

            return {
                "status": "ok",
                "trades_checked": len(unprocessed),
                "opportunities_created": ready_count,
                "skipped": skipped_count,
            }

        except Exception as e:
            db.rollback()
            logger.error(f"Error processing trades: {e}")
            return {"status": "error", "message": str(e)}
