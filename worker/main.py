import sys
import time
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from app.database import SessionLocal
from app.config import read_execution_mode
from app.models.order import Position
from app.models.settings import StrategySettings
from app.models.trader import TrackedTrader
from app.services.position_closer import close_positions, reconcile_settled_live_positions
from app.services.position_marks import load_us_positions
from monitor import SourceTradeMonitor
from matcher import MarketMatcher
from risk import RiskEngine
from executor import LiveExecutor, PaperExecutor
from pricing import executable_outcome_price, normalize_outcome

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


def handle_source_exit(db, event, wallet, us_market_id, execution_mode, outcome=None) -> None:
    """The source sold. Close what we hold from that trader in that market. Never sell what we don't hold."""
    outcome = outcome or event.get("outcome")
    label = f"  ✗ SELL {event['quantity']} @ ${event.get('price')} ({event.get('outcome')})"
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    if strategy is not None and strategy.copy_source_exits is False:
        logger.info(f"{label} → SOURCE_EXIT_COPY_OFF")
        return

    held = db.query(Position).filter_by(
        source_trader_wallet=wallet,
        us_market_id=us_market_id,
        outcome=outcome,
        status="OPEN",
    ).all()
    if not held:
        logger.info(f"{label} → SOURCE_EXIT_NOT_HELD")
        return

    if any(p.is_live for p in held) and not execution_mode.allows_live_orders:
        logger.warning(f"{label} → SOURCE_EXITED, but live trading is off so the real position was not sold")
        held = [p for p in held if not p.is_live]
        if not held:
            return

    for result in close_positions(db, held):
        if result["status"].startswith("closed"):
            logger.info(
                f"  ✓ Source exited → closed {result['market']} "
                f"[{'LIVE' if result['live'] else 'PAPER'}] P&L ${result['pnl']:.2f}"
            )
        else:
            logger.warning(f"  ⚠ Source exited → {result['market']} still open: {result.get('error')}")


def main():
    logger.info("CopyTrader Worker starting")
    startup_mode = read_execution_mode()
    if startup_mode.allows_live_orders:
        logger.warning("Live orders are armed. A verified US match can send a real order.")
    else:
        logger.info("Live orders are off. Trades stay on paper until PAPER_MODE is false and LIVE_TRADING is true.")

    db = SessionLocal()
    monitor = SourceTradeMonitor(db)
    matcher = MarketMatcher(db)
    risk_engine = RiskEngine(db)
    paper_executor = PaperExecutor(db)
    live_executor = LiveExecutor(db)

    try:
        iteration = 0
        poll_interval = 7  # Poll every 7 seconds (Polymarket data latency ~5 sec)
        sync_markets_every = 300  # Sync market catalog every 5 minutes

        monitoring_paused_logged = False
        last_mode = (startup_mode.paper_mode, startup_mode.live_trading)

        while True:
            iteration += 1
            logger.info(f"Worker heartbeat #{iteration}")

            db.expire_all()
            try:
                held = load_us_positions()
                if held is not None:
                    for result in reconcile_settled_live_positions(db, held):
                        pnl = result.get("pnl")
                        extra = f" P&L ${pnl:.2f}" if pnl is not None else ""
                        logger.info(f"  ✓ {result['status']} {result['market']}{extra}")
            except Exception:
                logger.warning("Could not reconcile settled US positions", exc_info=True)
            strategy = db.query(StrategySettings).filter_by(id="singleton").first()
            monitoring_paused = True if strategy is None else bool(strategy.automation_paused)
            if monitoring_paused:
                if not monitoring_paused_logged:
                    logger.info("Monitoring paused. New trades will not be polled.")
                    monitoring_paused_logged = True
                time.sleep(poll_interval)
                continue
            monitoring_paused_logged = False
            execution_mode = read_execution_mode()
            mode_key = (execution_mode.paper_mode, execution_mode.live_trading)
            if mode_key != last_mode:
                if execution_mode.allows_live_orders:
                    logger.warning("Live orders are armed. A verified US match can send a real order.")
                else:
                    logger.info("Live orders are off. Matching still runs, and execution stays on paper.")
                last_mode = mode_key

            # Periodically sync market catalogs
            if iteration % (sync_markets_every // poll_interval) == 0:
                logger.info("Syncing market catalogs...")
                # Market sync would happen here (requires API keys)
                logger.info("Market catalog sync would run here (requires API credentials)")

            # Monitor wallets saved from Settings
            traders = db.query(TrackedTrader).filter_by(is_active=True).all()
            if not traders:
                logger.info("No tracked traders. Add a wallet in Settings.")
                time.sleep(poll_interval)
                continue

            for trader in traders:
                test_wallet = trader.wallet_address
                try:
                    events = monitor.monitor_wallet(test_wallet)
                except Exception as e:
                    logger.error(f"Error polling {test_wallet}: {e}")
                    continue
                if not events:
                    continue
                logger.info(f"Detected {len(events)} trade(s) from {test_wallet}; running risk checks...")

                for event in events:
                    intl_market_id = event.get("international_market_id")
                    outcome = event.get("outcome")
                    source_price = event.get("price")
                    source_timestamp = event.get("source_timestamp")

                    verified = matcher.verify_and_map(
                        intl_market_id,
                        intl_title=event.get("title") or "",
                        intl_outcome=outcome,
                        intl_slug=event.get("slug"),
                    )

                    if not verified:
                        logger.info(
                            f"  ✗ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ NO_MARKET_MATCH"
                        )
                        continue

                    if verified.outcome:
                        logger.info(f"  {outcome} on this game is {verified.outcome} on {verified.us_market_id}")
                        outcome = verified.outcome
                    outcome_key = normalize_outcome(outcome)
                    if outcome_key is None:
                        logger.info(
                            f"  ✗ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ OUTCOME_NOT_SUPPORTED"
                        )
                        continue

                    if (event.get("side") or "").upper() == "SELL":
                        handle_source_exit(db, event, test_wallet, verified.us_market_id, execution_mode, outcome)
                        continue

                    quote = executable_outcome_price(
                        outcome_key,
                        event["side"],
                        verified.best_bid,
                        verified.best_ask,
                    )
                    if execution_mode.allows_live_orders and quote is None:
                        logger.info(
                            f"  ✗ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ INSUFFICIENT_LIQUIDITY"
                        )
                        continue

                    risk_eval = risk_engine.evaluate(
                        source_trader_wallet=test_wallet,
                        international_market_id=intl_market_id,
                        outcome=outcome,
                        source_price=source_price,
                        source_timestamp=source_timestamp,
                        us_market_id=verified.us_market_id,
                        current_us_price=quote if quote is not None else source_price,
                        us_market_min_qty=verified.minimum_qty,
                        us_market_price_tick=verified.tick_size,
                        side=event["side"],
                    )

                    if not risk_eval.eligible:
                        logger.info(
                            f"  ✗ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ {risk_eval.reason_code}"
                        )
                        continue

                    if execution_mode.allows_live_orders:
                        execution = live_executor.execute_signal(
                            source_trader_wallet=test_wallet,
                            international_market_id=intl_market_id,
                            outcome=outcome,
                            us_market_id=verified.us_market_id,
                            side=event["side"],
                            source_price=source_price,
                            source_timestamp=source_timestamp,
                            detected_at=event.get("detected_at"),
                            transaction_hash=event.get("transaction_hash"),
                            source_event_id=(
                                f"{event.get('transaction_hash')}_{test_wallet}"
                                if event.get("transaction_hash")
                                else None
                            ),
                            tick_size=verified.tick_size,
                            minimum_qty=verified.minimum_qty,
                        )
                        label = "LIVE"
                    else:
                        execution = paper_executor.execute_signal(
                            source_trader_wallet=test_wallet,
                            international_market_id=intl_market_id,
                            outcome=outcome,
                            us_market_id=verified.us_market_id,
                            side=event["side"],
                            source_price=source_price,
                            current_us_price=quote if quote is not None else source_price,
                            source_timestamp=source_timestamp,
                        )
                        label = "PAPER"

                    if execution:
                        logger.info(
                            f"  ✓ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ {verified.us_market_id} [{label}]"
                        )
                        logger.info(
                            f"    Position {execution['position_id'][:8]}... | "
                            f"Entry: ${execution['entry_price']:.4f} | "
                            f"Cost: ${execution['entry_cost_usd']:.2f}"
                        )
                    else:
                        logger.warning(
                            f"  ⚠ {event['side']} {event['quantity']} @ "
                            f"${source_price} ({outcome}) "
                            f"→ {verified.us_market_id} [{label} NOT FILLED]"
                        )

            time.sleep(poll_interval)

    except KeyboardInterrupt:
        logger.info("Worker shutting down")
    finally:
        monitor.close()
        matcher.close()
        db.close()


if __name__ == "__main__":
    main()
