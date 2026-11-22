import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from app.models.signal import CopyOpportunity
from app.models.settings import StrategySettings
from app.models.order import Position
from app.models.paper_trading import PaperOrder, PaperPosition
from app.config import read_execution_mode, settings
from app.services.kelly import copy_stake, one_bet_per_game, same_game_already_open

logger = logging.getLogger(__name__)


class RiskEvaluation:
    """Result of risk checks for a trade signal."""

    def __init__(self, eligible: bool, reason_code: str | None = None, details: dict | None = None):
        self.eligible = eligible
        self.reason_code = reason_code  # None if eligible, otherwise e.g. "PRICE_TIMEOUT"
        self.details = details or {}


class RiskEngine:
    """Evaluates eligibility of copy opportunities based on risk constraints."""

    def __init__(self, db: Session):
        self.db = db
        self.strategy = self._load_strategy()

    def _load_strategy(self) -> StrategySettings:
        """Load current strategy settings."""
        strategy = self.db.query(StrategySettings).filter_by(id="singleton").first()
        if not strategy:
            # Create default if missing
            strategy = StrategySettings(id="singleton")
            self.db.add(strategy)
            self.db.commit()
        return strategy

    def evaluate(
        self,
        source_trader_wallet: str,
        international_market_id: str,
        outcome: str,
        source_price: float,
        source_timestamp: datetime,
        us_market_id: str | None = None,
        current_us_price: float | None = None,
        us_market_min_qty: float | None = None,
        us_market_price_tick: float | None = None,
        side: str | None = None,
        for_live: bool | None = None,
    ) -> RiskEvaluation:
        """
        Evaluate if a signal is eligible to copy.

        Args:
            source_trader_wallet: Original trader's wallet
            international_market_id: International Polymarket market ID
            outcome: Outcome (Yes/No)
            source_price: Price at which source trader traded
            source_timestamp: When source trade occurred (UTC)
            us_market_id: US market slug (if matched)
            current_us_price: Current US market price (for tolerance check)
            us_market_min_qty: Minimum trade quantity on US market
            us_market_price_tick: Price increment on US market

        Returns:
            RiskEvaluation: eligible=True or False with reason code
        """
        now = datetime.utcnow()
        self.strategy = self._load_strategy()
        order_side = (side or "BUY").upper()
        live = read_execution_mode().allows_live_orders if for_live is None else bool(for_live)
        _, max_exposure, max_price_diff_cents, max_age = self.strategy.copy_limits(live)
        if order_side == "BUY" and self.strategy.below_min_entry_price(source_price, live=live):
            floor_cents = self.strategy.min_entry_price(live=live) * 100
            return RiskEvaluation(
                eligible=False,
                reason_code="BELOW_MIN_PRICE",
                details={
                    "source_price": source_price,
                    "min_entry_price_cents": floor_cents,
                    "message": f"His price {source_price * 100:.0f}¢ is under the {floor_cents:.0f}¢ minimum",
                },
            )
        # π is his fill. The cent window still uses current_us_price only as a copy gate.
        stake, kelly_skip = copy_stake(
            self.strategy,
            source_price,
            market_id=us_market_id,
            db=self.db,
            us_ask=current_us_price,
            max_price_diff_cents=max_price_diff_cents,
            source_wallet=source_trader_wallet,
            live=live,
        )
        if kelly_skip:
            return RiskEvaluation(
                eligible=False,
                reason_code=kelly_skip,
                details={
                    "source_price": source_price,
                    "message": (
                        "No seeded NBA/NFL rate for this market"
                        if kelly_skip == "KELLY_NO_RATE"
                        else "US ask is outside the price window"
                        if kelly_skip == "PRICE_TOLERANCE"
                        else "No Kelly edge at his fill price"
                    ),
                },
            )

        # 1. Check signal age (spec: default 120 seconds)
        age_seconds = (now - source_timestamp).total_seconds()

        if age_seconds > max_age:
            return RiskEvaluation(
                eligible=False,
                reason_code="SIGNAL_EXPIRED",
                details={
                    "age_seconds": age_seconds,
                    "max_allowed": max_age,
                    "message": f"Signal {age_seconds}s old; max {max_age}s allowed",
                },
            )

        # 2. Check price tolerance (spec: default 2¢)
        if current_us_price is not None:
            if order_side == "SELL":
                actual_diff_cents = (source_price - current_us_price) * 100
            else:
                actual_diff_cents = (current_us_price - source_price) * 100

            if actual_diff_cents > max_price_diff_cents:
                return RiskEvaluation(
                    eligible=False,
                    reason_code="PRICE_TOLERANCE",
                    details={
                        "source_price": source_price,
                        "current_us_price": current_us_price,
                        "difference_cents": actual_diff_cents,
                        "max_allowed_cents": max_price_diff_cents,
                        "message": f"US price ${current_us_price:.4f} is {actual_diff_cents:.1f}¢ higher; max {max_price_diff_cents}¢",
                    },
                )

        # 3. Check order minimum & precision
        if us_market_min_qty is not None and current_us_price is not None:
            min_cost = us_market_min_qty * current_us_price

            if min_cost > stake:
                return RiskEvaluation(
                    eligible=False,
                    reason_code="ORDER_MINIMUM_NOT_MET",
                    details={
                        "fixed_stake": stake,
                        "min_qty": us_market_min_qty,
                        "current_price": current_us_price,
                        "min_cost": min_cost,
                        "message": f"Minimum order ${min_cost:.2f} exceeds stake ${stake:.2f}",
                    },
                )

        # 4. Check global exposure cap
        current_exposure = self._calculate_current_exposure(source_trader_wallet, for_live=live)

        remaining_capacity = max_exposure - current_exposure
        if remaining_capacity < stake:
            return RiskEvaluation(
                eligible=False,
                reason_code="EXPOSURE_LIMIT",
                details={
                    "current_exposure": current_exposure,
                    "max_allowed": max_exposure,
                    "remaining_capacity": remaining_capacity,
                    "required_stake": stake,
                    "message": f"Current exposure ${current_exposure:.2f}; can only trade ${remaining_capacity:.2f} more (max ${max_exposure:.2f})",
                },
            )

        # 5. Check if already have open position for this market/outcome
        if live:
            existing_position = self.db.query(Position).filter_by(
                source_trader_wallet=source_trader_wallet,
                us_market_id=us_market_id,
                outcome=outcome,
                status="OPEN",
            ).first()
            existing_id = existing_position.id if existing_position else None
            existing_qty = existing_position.quantity_held if existing_position else None
            existing_px = existing_position.entry_price if existing_position else None
        else:
            existing_position = self.db.query(PaperPosition).filter_by(
                test_wallet=source_trader_wallet,
                market=us_market_id,
                outcome=outcome,
                status="OPEN",
            ).first()
            existing_id = existing_position.id if existing_position else None
            existing_qty = existing_position.quantity if existing_position else None
            existing_px = existing_position.entry_price if existing_position else None

        if existing_position:
            return RiskEvaluation(
                eligible=False,
                reason_code="POSITION_ALREADY_OPEN",
                details={
                    "position_id": existing_id,
                    "quantity_held": existing_qty,
                    "entry_price": existing_px,
                    "message": "Already have an open position on this market/outcome",
                },
            )

        if one_bet_per_game(self.strategy, live=live) and same_game_already_open(
            self.db, us_market_id, paper=not live
        ):
            return RiskEvaluation(
                eligible=False,
                reason_code="KELLY_SAME_GAME",
                details={
                    "us_market_id": us_market_id,
                    "message": "Kelly treats this game as one bet; a lot is already open",
                },
            )

        # All checks passed
        return RiskEvaluation(
            eligible=True,
            reason_code=None,
            details={
                "signal_age_seconds": age_seconds,
                "max_age_allowed": max_age,
                "source_price": source_price,
                "current_us_price": current_us_price,
                "fixed_stake": stake,
                "current_exposure": current_exposure,
                "max_exposure": max_exposure,
                "message": "All risk checks passed; eligible to execute",
            },
        )

    def _calculate_current_exposure(self, source_trader_wallet: str, for_live: bool | None = None) -> float:
        """
        Calculate current open exposure for this trader.
        Includes:
        - Filled position values
        - Outstanding order reservations
        """
        live = read_execution_mode().allows_live_orders if for_live is None else bool(for_live)
        if not live:
            open_paper = self.db.query(PaperPosition).filter_by(status="OPEN").all()
            pending_paper = self.db.query(PaperOrder).filter(
                PaperOrder.status.in_(["PENDING", "UNCERTAIN"])
            ).all()
            return sum(p.entry_cost or 0 for p in open_paper) + sum(
                o.budget_usd or 0 for o in pending_paper
            )

        open_positions = self.db.query(Position).filter_by(
            source_trader_wallet=source_trader_wallet,
            status="OPEN",
            is_live=True,
        ).all()
        position_value = sum(p.entry_cost_usd or 0 for p in open_positions)
        from app.models.order import OrderRequest

        pending_orders = self.db.query(OrderRequest).filter(
            OrderRequest.status.in_(["PENDING", "UNCERTAIN"])
        ).all()
        reserved_value = sum(o.budget_usd or 0 for o in pending_orders)
        return position_value + reserved_value

    def record_decision(
        self,
        copy_opportunity_id: str,
        evaluation: RiskEvaluation,
    ) -> None:
        """Record the risk evaluation result in the database."""
        try:
            opportunity = self.db.query(CopyOpportunity).filter_by(
                id=copy_opportunity_id
            ).first()

            if opportunity:
                if evaluation.eligible:
                    opportunity.status = "READY_TO_SUBMIT"
                    opportunity.ready_to_submit_at = datetime.utcnow()
                else:
                    opportunity.status = "SKIPPED"
                    opportunity.reason_code = evaluation.reason_code

                opportunity.diagnostic_log = str(evaluation.details)
                opportunity.eligibility_checked_at = datetime.utcnow()

                self.db.commit()
                logger.debug(
                    f"Recorded risk decision for {copy_opportunity_id}: {evaluation.reason_code or 'ELIGIBLE'}"
                )
        except Exception as e:
            logger.error(f"Failed to record risk decision: {e}")
            self.db.rollback()
