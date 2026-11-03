"""
Paper trading executor - simulates order fills with realistic slippage.
"""
import logging
import random
from datetime import datetime
from uuid import uuid4
from sqlalchemy.orm import Session

from app.models.order import OrderRequest, Fill, Position
from app.models.signal import CopyOpportunity
from app.models.settings import StrategySettings

logger = logging.getLogger(__name__)


class PaperExecutor:
    """Simulates paper trading fills with realistic behavior."""

    @staticmethod
    def calculate_slippage(price: float) -> float:
        """
        Generate realistic slippage (0-2 cents from execution price).

        Simulates typical market conditions where we might get:
        - 90% of trades at source price
        - 10% with 0-2¢ slippage
        """
        if random.random() < 0.9:
            return 0.0  # Fill at source price
        return random.uniform(0.0, 0.02)  # Up to 2¢ slippage

    @classmethod
    def execute_paper_trade(
        cls,
        opportunity: CopyOpportunity,
        settings: StrategySettings,
        db: Session,
    ) -> dict:
        """
        Execute a paper trade:
        1. Create OrderRequest
        2. Simulate fill with slippage
        3. Create Position
        4. Record metrics
        """
        try:
            now = datetime.utcnow()

            # 1. Create order request
            order_id = str(uuid4())
            order = OrderRequest(
                id=order_id,
                us_market_id=opportunity.us_market_id,
                outcome=opportunity.outcome,
                side=opportunity.side,
                quantity=settings.fixed_stake_usd / opportunity.source_price,
                limit_price=opportunity.max_executable_price,
                budget_usd=settings.fixed_stake_usd,
                status="SUBMITTED",
                submitted_at=now,
            )
            db.add(order)

            # 2. Simulate fill (instant in paper trading)
            slippage = cls.calculate_slippage(opportunity.source_price)
            fill_price = opportunity.source_price + slippage
            fill_amount = settings.fixed_stake_usd

            fill = Fill(
                id=str(uuid4()),
                order_request_id=order_id,
                us_market_id=opportunity.us_market_id,
                outcome=opportunity.outcome,
                side=opportunity.side,
                quantity=order.quantity,
                fill_price=fill_price,
                fill_amount_usd=fill_amount,
                is_partial="no",
                filled_at=now,
            )
            db.add(fill)

            # 3. Create position
            position = Position(
                id=str(uuid4()),
                source_trader_wallet=opportunity.us_market_id.split("-")[0] if "-" in opportunity.us_market_id else "unknown",
                us_market_id=opportunity.us_market_id,
                outcome=opportunity.outcome,
                side=opportunity.side,
                quantity_held=order.quantity,
                entry_price=fill_price,
                current_price=fill_price,
                entry_cost_usd=fill_amount,
                current_value_usd=fill_amount,
                pnl_usd=0.0,
                status="OPEN",
                opened_at=now,
            )
            db.add(position)

            # 4. Update order status
            order.status = "FILLED"
            order.acknowledged_at = now
            order.filled_at = now

            # 5. Update copy opportunity
            opportunity.status = "FILLED"
            opportunity.submitted_at = now
            opportunity.acknowledged_at = now
            opportunity.first_fill_at = now
            opportunity.fully_filled_at = now
            opportunity.order_request_id = order_id

            db.commit()

            latency_ms = int((now - opportunity.created_at).total_seconds() * 1000)

            logger.info(
                f"Paper trade executed: {opportunity.side} {order.quantity:.2f} @ ${fill_price:.4f} "
                f"(slippage: +${slippage:.2f}), latency: {latency_ms}ms"
            )

            return {
                "status": "filled",
                "order_id": order_id,
                "position_id": position.id,
                "quantity": order.quantity,
                "fill_price": fill_price,
                "slippage_cents": slippage * 100,
                "latency_ms": latency_ms,
            }

        except Exception as e:
            db.rollback()
            logger.error(f"Error executing paper trade: {e}")
            return {"status": "error", "message": str(e)}

    @classmethod
    def process_ready_trades(
        cls,
        db: Session,
    ) -> dict:
        """
        Find all READY_TO_SUBMIT opportunities and execute them.
        """
        try:
            # Get all ready trades not yet executed
            ready = (
                db.query(CopyOpportunity)
                .filter_by(status="READY_TO_SUBMIT")
                .all()
            )

            if not ready:
                return {
                    "status": "ok",
                    "trades_executed": 0,
                }

            # Get settings for stake size
            settings = db.query(StrategySettings).filter_by(
                id="singleton"
            ).first()

            if not settings:
                return {
                    "status": "error",
                    "message": "Strategy settings not configured",
                }

            executed_count = 0
            failed_count = 0

            for opportunity in ready:
                result = cls.execute_paper_trade(opportunity, settings, db)

                if result["status"] == "filled":
                    executed_count += 1
                else:
                    failed_count += 1
                    opportunity.status = "FAILED"
                    opportunity.diagnostic_log = result.get("message", "Unknown error")

            db.commit()

            return {
                "status": "ok",
                "trades_executed": executed_count,
                "trades_failed": failed_count,
            }

        except Exception as e:
            db.rollback()
            logger.error(f"Error processing ready trades: {e}")
            return {"status": "error", "message": str(e)}
