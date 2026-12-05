import os
import sys
import threading
import time
import logging
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from app.database import SessionLocal
from app.config import read_execution_mode
from app.models.order import Position
from app.models.settings import StrategySettings
from app.models.paper_trading import PaperAccount, PaperPosition
from app.models.trader import TrackedTrader
from app.services.close_number import assign_close_number
from app.services.fees import net_exit_value
from app.services.paper_copy import copy_new_paper_trades
from app.services.price_window import signal_age_seconds
from app.services.wallet_activity import normalize_wallet
from app.services.trade_stream import TradeStream
from app.services.adaptive import kelly_in_use, sync_tracked_wallets
from app.services.position_closer import close_positions
from app.services.position_marks import sync_exchange_holdings
from monitor import SourceTradeMonitor
from matcher import MarketMatcher
from risk import RiskEngine
from decision_log import classify, log_decision
from executor import LiveExecutor, PaperExecutor
from pricing import executable_outcome_price, normalize_outcome

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# Live buys whose first US quote was too far. Recheck until source_timestamp + max age.
_PRICE_WAITS: dict[str, dict] = {}


def _price_wait_key(wallet: str, market_id: str, outcome: str) -> str:
    return f"{wallet}|{market_id}|{outcome}"


def _drop_price_wait(wallet: str, market_id: str, outcome: str) -> None:
    _PRICE_WAITS.pop(_price_wait_key(wallet, market_id or "", outcome or ""), None)


def _retry_live_price_waits(db, matcher, risk_engine, live_executor, execution_mode) -> None:
    if not execution_mode.allows_live_orders:
        return
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    if strategy is None or not bool(strategy.price_recovery_monitoring_enabled):
        _PRICE_WAITS.clear()
        return
    _, _, _, max_age = strategy.copy_limits(live=True)
    for key, item in list(_PRICE_WAITS.items()):
        event = item["event"]
        source_timestamp = event.get("source_timestamp")
        age = signal_age_seconds(source_timestamp)
        if age > max_age:
            logger.info(
                "  ✗ BUY %s @ $%s (%s) → PRICE_TIMEOUT after %.0fs",
                event.get("quantity"),
                event.get("price"),
                item.get("outcome"),
                age,
            )
            log_decision(event, item["wallet"], "EXPIRED", "PRICE_TIMEOUT")
            _PRICE_WAITS.pop(key, None)
            continue
        verified = matcher.verify_and_map(
            event.get("international_market_id"),
            intl_title=event.get("title") or "",
            intl_outcome=event.get("outcome"),
            intl_slug=event.get("slug"),
        )
        if not verified:
            continue
        outcome = item.get("outcome") or verified.outcome or event.get("outcome")
        outcome_key = normalize_outcome(outcome)
        if outcome_key is None:
            _PRICE_WAITS.pop(key, None)
            continue
        quote = executable_outcome_price(
            outcome_key,
            "BUY",
            verified.best_bid,
            verified.best_ask,
        )
        risk_eval = risk_engine.evaluate(
            source_trader_wallet=item["wallet"],
            international_market_id=event.get("international_market_id"),
            outcome=outcome,
            source_price=event.get("price"),
            source_timestamp=source_timestamp,
            us_market_id=verified.us_market_id,
            current_us_price=quote if quote is not None else event.get("price"),
            us_market_min_qty=verified.minimum_qty,
            us_market_price_tick=verified.tick_size,
            side="BUY",
            for_live=True,
        )
        if not risk_eval.eligible:
            if risk_eval.reason_code not in {"PRICE_TOLERANCE"}:
                logger.info(
                    "  ✗ BUY %s @ $%s (%s) → %s while waiting for price",
                    event.get("quantity"),
                    event.get("price"),
                    outcome,
                    risk_eval.reason_code,
                )
                log_decision(event, item["wallet"], "SKIPPED", risk_eval.reason_code,
                             details="while waiting for price", us_quote=quote)
                _PRICE_WAITS.pop(key, None)
            continue
        execution = live_executor.execute_signal(
            source_trader_wallet=item["wallet"],
            international_market_id=event.get("international_market_id"),
            outcome=outcome,
            us_market_id=verified.us_market_id,
            side="BUY",
            source_price=event.get("price"),
            source_timestamp=source_timestamp,
            detected_at=event.get("detected_at"),
            transaction_hash=event.get("transaction_hash"),
            source_event_id=(
                f"{event.get('transaction_hash')}_{item['wallet']}"
                if event.get("transaction_hash")
                else None
            ),
            tick_size=verified.tick_size,
            minimum_qty=verified.minimum_qty,
            current_us_price=quote,
        )
        log_decision(
            event,
            item["wallet"],
            "EXECUTED" if execution else "FAILED",
            None if execution else (live_executor.last_skip or "NOT_FILLED"),
            details="after price recovered",
            us_market_id=verified.us_market_id,
            us_quote=quote,
            stake=(risk_eval.details or {}).get("fixed_stake"),
            execution=execution,
        )
        _PRICE_WAITS.pop(key, None)
        if execution:
            logger.info(
                "  ✓ BUY %s @ $%s (%s) → %s [LIVE] after price recovered",
                event.get("quantity"),
                event.get("price"),
                outcome,
                verified.us_market_id,
            )
        else:
            logger.warning("  ⚠ BUY recovered quote but live order did not fill")


def handle_source_exit(db, event, wallet, us_market_id, execution_mode, outcome=None) -> None:
    """The source sold. Close what we hold from that trader in that market. Never sell what we don't hold."""
    outcome = outcome or event.get("outcome")
    label = f"  ✗ SELL {event['quantity']} @ ${event.get('price')} ({event.get('outcome')})"
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    _drop_price_wait(wallet, event.get("international_market_id") or "", event.get("outcome") or outcome or "")
    if strategy is not None and strategy.copy_source_exits is False:
        logger.info(f"{label} → SOURCE_EXIT_COPY_OFF")
        return
    trader = db.query(TrackedTrader).filter_by(wallet_address=wallet).first()
    if trader is not None and trader.copy_sells is False:
        logger.info(f"{label} → SOURCE_EXIT_TRADER_HOLDS (held to settlement)")
        return

    if not execution_mode.allows_live_orders:
        paper_held = (
            db.query(PaperPosition)
            .filter_by(
                test_wallet=wallet,
                condition_id=event.get("international_market_id"),
                outcome=event.get("outcome") or outcome,
                status="OPEN",
            )
            .all()
        )
        if not paper_held:
            paper_held = (
                db.query(PaperPosition)
                .filter_by(
                    test_wallet=wallet,
                    market=us_market_id,
                    outcome=outcome,
                    status="OPEN",
                )
                .all()
            )
        if not paper_held:
            logger.info(f"{label} → SOURCE_EXIT_NOT_HELD")
            return
        account = db.query(PaperAccount).filter_by(id="singleton").first()
        price = float(event.get("price") or 0)
        for position in paper_held:
            exit_value = net_exit_value((position.quantity or 0) * price)
            pnl = exit_value - (position.entry_cost or 0)
            position.current_price = price
            position.current_value = exit_value
            position.unrealized_pnl = pnl
            position.status = "CLOSED"
            position.closed_at = datetime.utcnow()
            assign_close_number(db, position)
            if account:
                account.realized_pnl = (account.realized_pnl or 0) + pnl
                account.current_balance = (account.current_balance or 0) + exit_value
            logger.info(
                f"  ✓ Source exited → closed {position.market} [PAPER] P&L ${pnl:.2f}"
            )
        db.commit()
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


def process_events(db, events, test_wallet, matcher, risk_engine, live_executor, paper_executor,
                   execution_mode, strategy) -> None:
    """Match, check and copy (or skip and log) each new trade by one source wallet."""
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
            sport, kind, _ = classify(event.get("slug"))
            if sport == "other":
                reason = "NOT_NBA_NFL"
            elif kind not in ("moneyline", "spread"):
                reason = "UNSUPPORTED_MARKET_TYPE"
            else:
                reason = "NO_MARKET_MATCH"
            log_decision(event, test_wallet, "SKIPPED", reason)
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
            log_decision(event, test_wallet, "SKIPPED", "OUTCOME_NOT_SUPPORTED",
                         us_market_id=verified.us_market_id)
            continue

        if (event.get("side") or "").upper() == "SELL":
            log_decision(event, test_wallet, "SOURCE_EXIT", None, us_market_id=verified.us_market_id)
            handle_source_exit(
                db,
                event,
                test_wallet,
                verified.us_market_id,
                execution_mode,
                event.get("outcome") or outcome,
            )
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
            log_decision(event, test_wallet, "SKIPPED", "INSUFFICIENT_LIQUIDITY",
                         us_market_id=verified.us_market_id)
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
            for_live=True,
        )

        if not risk_eval.eligible:
            wait_on_price = (
                execution_mode.allows_live_orders
                and (event.get("side") or "").upper() == "BUY"
                and risk_eval.reason_code == "PRICE_TOLERANCE"
                and strategy is not None
                and bool(strategy.price_recovery_monitoring_enabled)
            )
            if wait_on_price:
                _PRICE_WAITS[_price_wait_key(test_wallet, intl_market_id or "", outcome or "")] = {
                    "event": event,
                    "wallet": test_wallet,
                    "outcome": outcome,
                }
                logger.info(
                    f"  … {event['side']} {event['quantity']} @ "
                    f"${source_price} ({outcome}) "
                    f"→ WAITING_FOR_PRICE"
                )
            else:
                logger.info(
                    f"  ✗ {event['side']} {event['quantity']} @ "
                    f"${source_price} ({outcome}) "
                    f"→ {risk_eval.reason_code}"
                )
            log_decision(
                event,
                test_wallet,
                "WAITING" if wait_on_price else "SKIPPED",
                risk_eval.reason_code,
                details=(risk_eval.details or {}).get("message") or risk_eval.details,
                us_market_id=verified.us_market_id,
                us_quote=quote,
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
                current_us_price=quote,
            )
            label = "LIVE"
            log_decision(
                event,
                test_wallet,
                "EXECUTED" if execution else "FAILED",
                None if execution else (live_executor.last_skip or "NOT_FILLED"),
                us_market_id=verified.us_market_id,
                us_quote=quote,
                stake=(risk_eval.details or {}).get("fixed_stake"),
                execution=execution,
            )
        else:
            execution = paper_executor.execute_signal(
                source_trader_wallet=test_wallet,
                international_market_id=intl_market_id,
                outcome=event.get("outcome") or outcome,
                us_market_id=event.get("title") or verified.us_market_id,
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


ADAPTIVE_EVERY_SECONDS = 300


class AdaptiveRunner:
    """Adaptive NBA/NFL win rates, kept off the trading loop.

    They only feed Kelly sizing, so the sync runs only while a book sizes with Kelly, at most every
    ADAPTIVE_EVERY_SECONDS, in its own thread and DB session. It used to run at the top of every
    7 s cycle (~1.2 s and ~25 Polymarket requests each time), delaying the live wallet check.
    """

    def __init__(self, session_factory=SessionLocal, every: float = ADAPTIVE_EVERY_SECONDS):
        self.session_factory = session_factory
        self.every = every
        self._thread: threading.Thread | None = None
        self._last = 0.0

    def maybe_start(self, strategy, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        if not kelly_in_use(strategy):
            return False
        if self._thread is not None and self._thread.is_alive():
            return False
        if now - self._last < self.every:
            return False
        self._last = now
        self._thread = threading.Thread(target=self._run, daemon=True, name="adaptive-sync")
        self._thread.start()
        return True

    def _run(self) -> None:
        db = self.session_factory()
        try:
            result = sync_tracked_wallets(db)
            if result.get("ingested") or result.get("settled"):
                logger.info(
                    "Adaptive model ingested %s settled %s across %s wallet(s)",
                    result.get("ingested"), result.get("settled"), result.get("wallets"),
                )
        except Exception:
            logger.warning("Adaptive model sync failed", exc_info=True)
        finally:
            db.close()


def _live_wallets(session_factory=SessionLocal) -> list[str]:
    db = session_factory()
    try:
        return [t.wallet_address for t in db.query(TrackedTrader).filter_by(is_active=True).all()]
    finally:
        db.close()


def _stream_enabled() -> bool:
    return os.getenv("TRADE_STREAM_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


def _wait_for_stream(db, stream, deadline, monitor, matcher, risk_engine, live_executor, paper_executor) -> None:
    """Sleep until the next poll, but act at once on trades the real-time stream delivers.

    Each batch rechecks the pause switch and the live gate first, so a pause takes effect immediately.
    Stream trades are stored with the poller's ids, so the poller's later copy of a trade is ignored.
    """
    if stream is None:
        time.sleep(max(0.0, deadline - time.time()))
        return
    while time.time() < deadline:
        rows = stream.wait(deadline - time.time())
        if not rows:
            continue
        db.expire_all()
        strategy = db.query(StrategySettings).filter_by(id="singleton").first()
        execution_mode = read_execution_mode()
        if strategy is None or bool(strategy.automation_paused) or not execution_mode.allows_live_orders:
            continue  # paused: drop; the poller remains the record of what he did
        by_wallet: dict[str, list[dict]] = {}
        for row in rows:
            by_wallet.setdefault(row["proxy_wallet"], []).append(row)
        for wallet in _live_wallets():
            events = monitor.ingest_stream_rows(by_wallet.get(wallet.lower(), []), wallet)
            if not events:
                continue
            logger.info(f"Stream: {len(events)} trade(s) from {wallet}; running risk checks...")
            try:
                process_events(db, events, wallet, matcher, risk_engine, live_executor, paper_executor,
                               execution_mode, strategy)
            except Exception:
                db.rollback()
                logger.warning("Stream trade handling failed", exc_info=True)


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
        stream = None  # started the first time live copying runs; never while paused
        adaptive_runner = AdaptiveRunner()
        last_mode = (startup_mode.paper_mode, startup_mode.live_trading)

        while True:
            iteration += 1
            logger.info(f"Worker heartbeat #{iteration}")

            db.expire_all()
            try:
                synced = sync_exchange_holdings(db)
                adopted = synced.get("adopted") or 0
                if adopted:
                    logger.info(f"  ✓ adopted {adopted} manual Polymarket position(s)")
                for result in synced.get("closed") or []:
                    pnl = result.get("pnl")
                    extra = f" P&L ${pnl:.2f}" if pnl is not None else ""
                    logger.info(f"  ✓ {result['status']} {result['market']}{extra}")
            except Exception:
                logger.warning("Could not sync US holdings", exc_info=True)
            strategy = db.query(StrategySettings).filter_by(id="singleton").first()
            adaptive_runner.maybe_start(strategy)  # background, only while Kelly sizing is on
            execution_mode = read_execution_mode()
            live_paused = strategy is None or bool(strategy.automation_paused)
            paper_paused = strategy is None or (
                True if strategy.paper_automation_paused is None else bool(strategy.paper_automation_paused)
            )
            run_live = execution_mode.allows_live_orders and not live_paused
            run_paper = not paper_paused
            if not run_live and not run_paper:
                if not monitoring_paused_logged:
                    logger.info("Monitoring paused. New trades will not be polled.")
                    monitoring_paused_logged = True
                if stream is not None:
                    stream.drain()
                time.sleep(poll_interval)
                continue
            monitoring_paused_logged = False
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

            # Live uses live stake/exposure. Paper uses paper stake/exposure.
            wallets = []
            if run_live:
                if stream is None and _stream_enabled():
                    stream = TradeStream(_live_wallets, name="live-trade-stream").start()
                _retry_live_price_waits(db, matcher, risk_engine, live_executor, execution_mode)
                wallets = [
                    trader.wallet_address
                    for trader in db.query(TrackedTrader).filter_by(is_active=True).all()
                ]
            if run_paper:
                try:
                    tick = copy_new_paper_trades(db, force=True)
                    if tick.get("copied") or tick.get("closed"):
                        logger.info(
                            "Paper tick copied %s closed %s at paper size",
                            tick.get("copied"),
                            tick.get("closed"),
                        )
                except Exception:
                    logger.warning("Paper copy tick failed", exc_info=True)
            if run_live and not wallets:
                logger.info("No live copy wallet set. Add one on Settings.")
            if not run_live:
                if stream is not None:
                    stream.drain()
                time.sleep(poll_interval)
                continue

            for test_wallet in wallets:
                try:
                    events = monitor.monitor_wallet(test_wallet)
                except Exception as e:
                    logger.error(f"Error polling {test_wallet}: {e}")
                    continue
                if not events:
                    continue
                logger.info(f"Detected {len(events)} trade(s) from {test_wallet}; running risk checks...")

                process_events(db, events, test_wallet, matcher, risk_engine, live_executor, paper_executor,
                               execution_mode, strategy)

            _wait_for_stream(db, stream, time.time() + poll_interval, monitor, matcher, risk_engine,
                             live_executor, paper_executor)

    except KeyboardInterrupt:
        logger.info("Worker shutting down")
    finally:
        monitor.close()
        matcher.close()
        db.close()


if __name__ == "__main__":
    main()
