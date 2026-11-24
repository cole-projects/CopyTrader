import logging
import uuid
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from app.adapters.polymarket_us import PolymarketUSClient, PolymarketUSError
from app.config import read_execution_mode, settings
from app.models.latency import LatencyRecord
from app.models.order import OrderRequest, Fill, Position
from app.models.paper_trading import PaperAccount, PaperOrder, PaperPosition
from app.models.signal import CopyOpportunity
from app.models.settings import StrategySettings
from app.services.close_number import assign_close_number
from app.services.kelly import copy_stake
from pricing import build_live_order, normalize_outcome

logger = logging.getLogger(__name__)


class PaperExecutor:
    """Simulates order execution in paper trading mode."""

    def __init__(self, db: Session):
        self.db = db
        self.strategy = self._load_strategy()

    def _load_strategy(self) -> StrategySettings:
        """Load current strategy settings."""
        strategy = self.db.query(StrategySettings).filter_by(id="singleton").first()
        if not strategy:
            strategy = StrategySettings(id="singleton")
            self.db.add(strategy)
            self.db.commit()
        return strategy

    def execute_signal(
        self,
        source_trader_wallet: str,
        international_market_id: str,
        outcome: str,
        us_market_id: str,
        side: str,
        source_price: float,
        current_us_price: float | None = None,
        source_timestamp: datetime | None = None,
    ) -> dict | None:
        """
        Simulate execution of an eligible signal.

        Returns:
            dict with execution details (position_id, entry_price, quantity, etc.)
            or None if execution failed
        """
        now = datetime.utcnow()
        self.strategy = self._load_strategy()
        current_price = current_us_price or source_price

        # Generate IDs
        order_id = str(uuid.uuid4())
        position_id = str(uuid.uuid4())
        fill_id = str(uuid.uuid4())

        try:
            _, _, tolerance_cents, _ = self.strategy.copy_limits(live=False)
            stake, kelly_skip = copy_stake(
                self.strategy,
                source_price,
                market_id=us_market_id,
                db=self.db,
                us_ask=current_price,
                max_price_diff_cents=tolerance_cents,
                source_wallet=source_trader_wallet,
                live=False,
            )
            if kelly_skip or stake <= 0:
                logger.info("Paper order skipped: %s", kelly_skip or "KELLY_NO_EDGE")
                return None
            quantity = stake / current_price
            fill_price = current_price
            cost = quantity * fill_price

            account = self.db.query(PaperAccount).filter_by(id="singleton").first()
            if not account:
                account = PaperAccount(id="singleton")
                self.db.add(account)
                self.db.flush()
            if (account.current_balance or 0) < cost:
                logger.info(
                    f"Paper copy skipped: need ${cost:.2f}, have ${account.current_balance:.2f}"
                )
                return None

            order = PaperOrder(
                id=order_id,
                test_wallet=source_trader_wallet,
                market=us_market_id,
                outcome=outcome,
                side=side,
                quantity=quantity,
                limit_price=current_price,
                budget_usd=stake,
                status="FILLED",
                submitted_at=now,
                filled_at=now,
            )
            self.db.add(order)
            position = PaperPosition(
                id=position_id,
                test_wallet=source_trader_wallet,
                market=us_market_id,
                condition_id=international_market_id or None,
                outcome=outcome,
                side=side,
                quantity=quantity,
                entry_price=fill_price,
                current_price=fill_price,
                entry_cost=cost,
                current_value=cost,
                unrealized_pnl=0.0,
                status="OPEN",
                opened_at=now,
            )
            self.db.add(position)
            account.current_balance = (account.current_balance or 0) - cost
            account.total_trades = (account.total_trades or 0) + 1
            self.db.commit()

            logger.info(
                f"Paper trade executed: {position_id} | "
                f"{side} {quantity:.2f} @ ${fill_price:.4f} | "
                f"Cost: ${cost:.2f} (paper stake ${stake:.2f})"
            )

            return {
                "position_id": position_id,
                "order_id": order_id,
                "fill_id": fill_id,
                "side": side,
                "quantity": quantity,
                "entry_price": fill_price,
                "entry_cost_usd": cost,
                "fill_timestamp": now.isoformat(),
                "source_price": source_price,
                "slippage": 0.0,
            }

        except Exception as e:
            logger.error(f"Failed to execute signal: {e}")
            self.db.rollback()
            return None

    def _simulate_fill(
        self,
        side: str,
        limit_price: float,
        source_price: float,
        quantity: float,
        budget: float,
    ) -> tuple[float, str]:
        """
        Simulate fill behavior.

        Returns:
            (fill_price, status) where status is "FILLED" or "REJECTED"
        """
        # Paper trading: assume 95% fill rate, realistic slippage
        import random

        # 95% chance of fill
        if random.random() > 0.95:
            return (limit_price, "REJECTED")

        # Simulate slippage (0-2 cents for paper)
        slippage = random.uniform(0, 0.02)

        if side == "BUY":
            # Buyers get slightly worse price (ask side)
            fill_price = limit_price + slippage
        else:
            # Sellers get slightly better price (bid side)
            fill_price = limit_price - slippage

        # Verify still within budget
        if fill_price * quantity > budget * 1.05:  # Allow 5% overage
            return (limit_price, "REJECTED")

        return (fill_price, "FILLED")

    def close_position(
        self,
        position_id: str,
        current_price: float,
    ) -> dict | None:
        """
        Close an open position (simulate exit order).

        Returns:
            dict with exit details (exit_price, pnl, etc.)
        """
        try:
            position = self.db.query(Position).filter_by(id=position_id).first()

            if not position or position.status != "OPEN":
                logger.warning(f"Position {position_id} not open or not found")
                return None

            now = datetime.utcnow()

            # Simulate exit order
            exit_quantity = position.quantity_held

            # Paper fill simulation
            exit_price, fill_status = self._simulate_fill(
                side="SELL" if position.side == "BUY" else "BUY",
                limit_price=current_price,
                source_price=current_price,
                quantity=exit_quantity,
                budget=exit_quantity * current_price,
            )

            if fill_status != "FILLED":
                logger.warning(f"Exit order for {position_id} didn't fill")
                return None

            # Calculate P&L
            exit_value = exit_quantity * exit_price
            entry_cost = position.entry_cost_usd
            pnl = exit_value - entry_cost
            pnl_percent = (pnl / entry_cost * 100) if entry_cost > 0 else 0

            # Record exit fill
            exit_fill = Fill(
                id=str(uuid.uuid4()),
                order_request_id="exit_" + position_id,
                us_market_id=position.us_market_id,
                outcome=position.outcome,
                side="SELL" if position.side == "BUY" else "BUY",
                quantity=exit_quantity,
                fill_price=exit_price,
                fill_amount_usd=exit_value,
                is_partial="no",
                filled_at=now,
            )
            self.db.add(exit_fill)

            # Update position
            position.status = "CLOSED"
            position.closed_at = now
            position.current_price = exit_price
            position.current_value_usd = exit_value
            position.pnl_usd = pnl
            assign_close_number(self.db, position)

            self.db.commit()

            logger.info(
                f"Position {position_id} closed | "
                f"Exit: {exit_quantity:.2f} @ ${exit_price:.4f} | "
                f"P&L: ${pnl:.2f} ({pnl_percent:.1f}%)"
            )

            return {
                "position_id": position_id,
                "exit_price": exit_price,
                "exit_value_usd": exit_value,
                "entry_cost_usd": entry_cost,
                "pnl_usd": pnl,
                "pnl_percent": pnl_percent,
                "exit_timestamp": now.isoformat(),
            }

        except Exception as e:
            logger.error(f"Failed to close position: {e}")
            self.db.rollback()
            return None

    def get_open_positions(
        self, source_trader_wallet: str | None = None
    ) -> list[dict]:
        """Get all open positions, optionally filtered by trader."""
        query = self.db.query(Position).filter_by(status="OPEN")

        if source_trader_wallet:
            query = query.filter_by(source_trader_wallet=source_trader_wallet)

        positions = query.all()

        return [
            {
                "position_id": p.id,
                "trader_wallet": p.source_trader_wallet,
                "market": p.us_market_id,
                "outcome": p.outcome,
                "side": p.side,
                "quantity": p.quantity_held,
                "entry_price": p.entry_price,
                "entry_cost": p.entry_cost_usd,
                "current_price": p.current_price,
                "current_value": p.current_value_usd,
                "unrealized_pnl": p.current_value_usd - p.entry_cost_usd
                if p.current_value_usd
                else 0,
                "opened_at": p.opened_at.isoformat(),
            }
            for p in positions
        ]

    def get_portfolio_summary(self) -> dict:
        """Get overall portfolio summary."""
        open_positions = self.db.query(Position).filter_by(status="OPEN").all()
        closed_positions = self.db.query(Position).filter_by(status="CLOSED").all()

        total_cost = sum(p.entry_cost_usd or 0 for p in open_positions)
        total_value = sum(p.current_value_usd or 0 for p in open_positions)
        unrealized_pnl = total_value - total_cost

        realized_pnl = sum(p.pnl_usd or 0 for p in closed_positions)

        trades_executed = len(open_positions) + len(closed_positions)

        return {
            "open_positions": len(open_positions),
            "closed_positions": len(closed_positions),
            "total_trades_executed": trades_executed,
            "total_cost_open": total_cost,
            "total_value_open": total_value,
            "unrealized_pnl": unrealized_pnl,
            "realized_pnl": realized_pnl,
            "total_pnl": unrealized_pnl + realized_pnl,
        }


class LiveExecutor:
    """Sends a Polymarket US order only when paper mode is off and live trading is on."""

    def __init__(self, db: Session):
        self.db = db
        self.last_skip: str | None = None  # why the last execute_signal sent or filled nothing

    def execute_signal(
        self,
        source_trader_wallet: str,
        international_market_id: str,
        outcome: str,
        us_market_id: str,
        side: str,
        source_price: float,
        source_timestamp: datetime | None = None,
        detected_at: datetime | None = None,
        transaction_hash: str | None = None,
        source_event_id: str | None = None,
        tick_size: float = 0.01,
        minimum_qty: float | None = None,
        current_us_price: float | None = None,
    ) -> dict | None:
        self.last_skip = None
        mode = read_execution_mode()
        if not mode.allows_live_orders:
            logger.error("Refusing live order because paper mode is on or live trading is off.")
            self.last_skip = "LIVE_DISARMED"
            return None
        if (side or "").upper() != "BUY":
            logger.error("Refusing live sell order. Exits go through the close-position path only.")
            self.last_skip = "SELL_NOT_COPIED"
            return None

        key_id = (settings.polymarket_key_id or "").strip()
        secret = (settings.polymarket_secret_key or "").strip()
        if not key_id or not secret:
            logger.error("Refusing live order because Polymarket US keys are not configured.")
            self.last_skip = "NO_API_KEYS"
            return None

        outcome_key = normalize_outcome(outcome)
        if outcome_key is None:
            logger.info("Live order skipped: only Yes and No outcomes can be copied")
            self.last_skip = "OUTCOME_NOT_SUPPORTED"
            return None

        strategy = self.db.query(StrategySettings).filter_by(id="singleton").first()
        if strategy is None:
            strategy = StrategySettings(id="singleton")
        _, _, tolerance_cents, _ = strategy.copy_limits(live=True)
        stake, kelly_skip = copy_stake(
            strategy,
            source_price,
            market_id=us_market_id,
            db=self.db,
            us_ask=current_us_price,
            max_price_diff_cents=tolerance_cents,
            source_wallet=source_trader_wallet,
        )
        if kelly_skip or stake <= 0:
            logger.info("Live order skipped: %s", kelly_skip or "KELLY_NO_EDGE")
            self.last_skip = kelly_skip or "KELLY_NO_EDGE"
            return None
        order_body = build_live_order(
            market_slug=us_market_id,
            outcome=outcome_key,
            side=side,
            source_price=source_price,
            tolerance=tolerance_cents / 100,
            tick=tick_size,
            stake_usd=stake,
            minimum_qty=minimum_qty,
        )
        if order_body is None:
            logger.info("Live order skipped: price, size, or outcome is outside the safety limits")
            self.last_skip = "ORDER_OUTSIDE_LIMITS"
            return None

        identity = transaction_hash or international_market_id
        order_id = f"live_{identity}_{source_trader_wallet}"[:250]
        existing = self.db.query(OrderRequest).filter_by(id=order_id).first()
        if existing:
            logger.info("This trade already has an order record. Not sending another.")
            self.last_skip = "DUPLICATE_ORDER"
            return None

        submitted_at = datetime.utcnow()
        order = OrderRequest(
            id=order_id,
            copy_opportunity_id=order_id,
            us_market_id=us_market_id,
            outcome=outcome,
            side=side,
            quantity=order_body["quantity"],
            limit_price=float(order_body["price"]["value"]),
            budget_usd=stake,
            status="PENDING",
            submitted_at=submitted_at,
        )
        self.db.add(order)
        self.db.commit()

        try:
            response = PolymarketUSClient(key_id, secret).create_order(order_body)
        except PolymarketUSError as exc:
            order.status = "REJECTED"
            self.db.commit()
            logger.warning(f"Polymarket US rejected the order ({exc.status_code})")
            self.last_skip = f"EXCHANGE_REJECTED_{exc.status_code}"
            return None
        except Exception:
            order.status = "UNCERTAIN"
            self.db.commit()
            logger.error("Order request did not return a confirmed result. Not retrying.")
            self.last_skip = "ORDER_UNCONFIRMED"
            return None

        return self._record_fill(
            order=order,
            response=response,
            source_trader_wallet=source_trader_wallet,
            international_market_id=international_market_id,
            outcome=outcome,
            outcome_key=outcome_key,
            side=side,
            source_price=source_price,
            source_timestamp=source_timestamp,
            detected_at=detected_at,
            source_event_id=source_event_id,
            stake=stake,
        )

    def _record_fill(
        self,
        order: OrderRequest,
        response: dict,
        source_trader_wallet: str,
        international_market_id: str,
        outcome: str,
        outcome_key: str,
        side: str,
        source_price: float,
        source_timestamp: datetime | None,
        detected_at: datetime | None,
        source_event_id: str | None,
        stake: float,
    ) -> dict | None:
        filled_qty = 0.0
        yes_notional = 0.0
        yes_shares = 0.0
        entry_fee = None
        fee_ids: set = set()
        state = None
        for execution in response.get("executions") or []:
            nested = execution.get("order") or {}
            state = nested.get("state") or state
            cum = nested.get("cumQuantity")
            if cum not in (None, ""):
                try:
                    filled_qty = max(filled_qty, float(cum))
                except (TypeError, ValueError):
                    pass
            if execution.get("type") not in {"EXECUTION_TYPE_FILL", "EXECUTION_TYPE_PARTIAL_FILL"}:
                continue
            try:
                shares = float(execution.get("lastShares") or 0)
                yes_px = float((execution.get("lastPx") or {}).get("value"))
            except (TypeError, ValueError):
                continue
            if shares > 0:
                yes_shares += shares
                yes_notional += shares * yes_px
            fee = _money(execution.get("commissionNotionalCollected"))
            if fee is not None and execution.get("id") not in fee_ids:
                fee_ids.add(execution.get("id"))
                entry_fee = (entry_fee or 0.0) + fee

        order.exchange_order_id = response.get("id")
        order.acknowledged_at = datetime.utcnow()
        if filled_qty <= 0:
            saw_terminal = any(
                execution.get("type") in {
                    "EXECUTION_TYPE_CANCELED",
                    "EXECUTION_TYPE_EXPIRED",
                    "EXECUTION_TYPE_REJECTED",
                }
                or (execution.get("order") or {}).get("state") in {
                    "ORDER_STATE_CANCELED",
                    "ORDER_STATE_REJECTED",
                    "ORDER_STATE_EXPIRED",
                }
                for execution in response.get("executions") or []
            )
            order.status = "CANCELED" if saw_terminal else "UNCERTAIN"
            self.db.commit()
            logger.info(f"Live order {order.exchange_order_id} did not fill ({state})")
            self.last_skip = "NOT_FILLED_" + (order.status or "UNKNOWN")
            return None

        if yes_shares > 0:
            avg_yes = yes_notional / yes_shares
        else:
            avg_yes = order.limit_price
        fill_price = avg_yes if outcome_key == "yes" else round(1 - avg_yes, 4)
        # Spent = shares x price + Polymarket's buy commission. Before, the fee was only added
        # when the dashboard later synced costs, so lots that closed first left it out.
        cost = filled_qty * fill_price + (entry_fee or 0.0)
        now = datetime.utcnow()
        fill_id = str(uuid.uuid4())
        position_id = str(uuid.uuid4())

        try:
            self._store_fill(
                order=order,
                fill_id=fill_id,
                position_id=position_id,
                filled_qty=filled_qty,
                fill_price=fill_price,
                cost=cost,
                entry_fee=entry_fee,
                state=state,
                now=now,
                source_trader_wallet=source_trader_wallet,
                international_market_id=international_market_id,
                outcome=outcome,
                side=side,
                source_price=source_price,
                source_timestamp=source_timestamp,
                detected_at=detected_at,
                source_event_id=source_event_id,
                stake=stake,
            )
        except Exception:
            self.db.rollback()
            saved = self.db.query(OrderRequest).filter_by(id=order.id).first()
            if saved:
                saved.status = "UNCERTAIN"
                saved.exchange_order_id = response.get("id")
                self.db.commit()
            logger.error("Fill was reported but could not be saved. Not retrying.")
            self.last_skip = "FILL_NOT_SAVED"
            return None

        logger.info(
            f"Live trade filled: {order.exchange_order_id} | "
            f"{side} {filled_qty:.2f} @ ${fill_price:.4f} | Cost: ${cost:.2f}"
            f" (fee ${entry_fee or 0:.2f})"
        )
        return {
            "position_id": position_id,
            "order_id": order.id,
            "fill_id": fill_id,
            "side": side,
            "quantity": filled_qty,
            "entry_price": fill_price,
            "entry_cost_usd": cost,
            "fill_timestamp": now.isoformat(),
            "source_price": source_price,
            "exchange_order_id": order.exchange_order_id,
        }

    def _store_fill(
        self,
        order: OrderRequest,
        fill_id: str,
        position_id: str,
        filled_qty: float,
        fill_price: float,
        cost: float,
        state: str | None,
        now: datetime,
        source_trader_wallet: str,
        international_market_id: str,
        outcome: str,
        side: str,
        source_price: float,
        source_timestamp: datetime | None,
        detected_at: datetime | None,
        source_event_id: str | None,
        stake: float,
        entry_fee: float | None = None,
    ) -> None:
        self.db.add(
            Fill(
                id=fill_id,
                order_request_id=order.id,
                us_market_id=order.us_market_id,
                outcome=outcome,
                side=side,
                quantity=filled_qty,
                fill_price=fill_price,
                fill_amount_usd=cost,
                is_partial="no" if state == "ORDER_STATE_FILLED" else "yes",
                filled_at=now,
            )
        )
        self.db.add(
            Position(
                id=position_id,
                source_trader_wallet=source_trader_wallet,
                us_market_id=order.us_market_id,
                outcome=outcome,
                side=side,
                quantity_held=filled_qty,
                entry_price=fill_price,
                current_price=fill_price,
                entry_cost_usd=cost,
                entry_fee_usd=entry_fee,
                current_value_usd=cost,
                pnl_usd=0.0,
                status="OPEN",
                is_live=True,
                opened_at=now,
            )
        )
        if source_event_id:
            self.db.add(
                CopyOpportunity(
                    id=order.id,
                    source_trade_event_id=source_event_id,
                    international_market_id=international_market_id,
                    us_market_id=order.us_market_id,
                    outcome=outcome,
                    side=side,
                    source_price=source_price,
                    max_executable_price=order.limit_price,
                    status="FILLED",
                    submitted_at=order.submitted_at,
                    acknowledged_at=order.acknowledged_at,
                    first_fill_at=now,
                    fully_filled_at=now if state == "ORDER_STATE_FILLED" else None,
                    order_request_id=order.id,
                )
            )
        seen_at = detected_at or order.submitted_at or now
        elapsed_ms = int((now - seen_at).total_seconds() * 1000) if seen_at else None
        self.db.add(
            LatencyRecord(
                id=str(uuid.uuid4()),
                copy_opportunity_id=order.id,
                source_trader_wallet=source_trader_wallet,
                us_market_id=order.us_market_id,
                outcome=outcome,
                source_trade_timestamp=source_timestamp,
                first_detected_at=seen_at,
                submitted_at=order.submitted_at,
                acknowledged_at=order.acknowledged_at,
                first_fill_at=now,
                fully_filled_at=now if state == "ORDER_STATE_FILLED" else None,
                detection_to_first_fill_ms=elapsed_ms,
                detection_to_full_fill_ms=elapsed_ms if state == "ORDER_STATE_FILLED" else None,
                status="FILLED",
                source_price=source_price,
                actual_fill_price=fill_price,
                is_paper_trade="no",
                is_live_fill="yes",
                config_snapshot=f"stake={stake}",
            )
        )
        order.status = "FILLED"
        self.db.commit()


def _money(value) -> float | None:
    """Polymarket amount ({"value": "0.07"} or a plain number) as a float."""
    if isinstance(value, dict):
        value = value.get("value")
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
