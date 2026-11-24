"""Research paper book: a forward test of other traders, copied on paper at a fixed $3.

PAPER ONLY. Nothing here can place an order: it never imports the executor or the Polymarket US
trading client, and reads only public Polymarket endpoints. It keeps its own tables
(research_traders / research_signals / research_positions), separate from live and from the
existing paper account. Results never change the live trader; switching is a manual decision.

Rules mirror the live copier as closely as public data allows:
  - NBA/NFL full-game moneyline or spread with an identical market on Polymarket US (same matcher)
  - first buy per market and outcome while no copy is open (live's POSITION_ALREADY_OPEN)
  - live's 30¢ floor (on his price), price tolerance and signal age, read from the live settings each tick
  - price = the US ask we would have paid when we saw the trade; a price over tolerance waits
    until the signal is too old, like live's price recovery
  - $3 stake, a separate $70 exposure cap per trader
  - US taker fee on buys and on sells; none at settlement
  - exits when the source sells (at the US bid), otherwise at settlement (0 or 1)
"""

from __future__ import annotations

import logging
import math
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.models.audit import ResearchPosition, ResearchSignal, ResearchTrader
from app.models.settings import StrategySettings

logger = logging.getLogger(__name__)

DATA_API = "https://data-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"
US_FEE_COEF = 0.0863  # fitted to our own Polymarket US fills: fee ~= 0.0863 * p * (1 - p) * shares
LOOKBACK_SECONDS = 120
POLL_SECONDS = 10
SETTLE_CHECK_SECONDS = 600

# The forward test agreed on 2026-11-24. BreakTheBank is the live trader, here as the benchmark.
DEFAULT_TRADERS = (
    ("0xf0318c32136c2db7fec88b84869aee6a1106c80c", "BreakTheBank", True),
    ("0x1aa20e9c2b2a3963dabb3bf8b36b39abbe2030cc", "qinlaoban", False),
    ("0xa3fec54e1310fb6a05191420c9d44df4087caac5", "tian888", False),
    ("0xc95ed399d2fbaec9461f2abd70e0d96df1921288", "Siddhartha1", False),
)


def us_fee(price: float, shares: float) -> float:
    return round(US_FEE_COEF * price * (1 - price) * shares, 4)


def _worker_path() -> None:
    """The US matcher lives in worker/ (shipped in both images). Import it, never the executor."""
    for candidate in (Path(__file__).resolve().parents[3] / "worker", Path("/app/worker")):
        if candidate.is_dir() and str(candidate) not in sys.path:
            sys.path.append(str(candidate))
            return


def seed_traders(db: Session) -> None:
    now = datetime.utcnow()
    for wallet, nickname, benchmark in DEFAULT_TRADERS:
        if db.get(ResearchTrader, wallet) is None:
            db.add(ResearchTrader(wallet=wallet, nickname=nickname, is_benchmark=benchmark, active=True,
                                  started_at=now, watermark=None))
    db.commit()


def _limits(db: Session) -> dict:
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    if strategy is None:
        return {"stake": 3.0, "cap": 70.0, "tolerance": 2.0, "max_age": 120, "floor": 0.30}
    stake, cap, tolerance, max_age = strategy.copy_limits(live=True)
    floor = strategy.min_entry_price(live=True) if hasattr(strategy, "min_entry_price") else 0.30
    # Fixed $3 for every trader on this book, whatever live is set to.
    return {"stake": 3.0, "cap": float(cap or 70), "tolerance": float(tolerance or 2),
            "max_age": int(max_age or 120), "floor": float(floor or 0)}


def _signal_id(wallet: str, row: dict) -> str:
    return "|".join(str(x) for x in (wallet, row.get("transaction_hash"), row.get("condition_id"),
                                     row.get("outcome"), row.get("side"), row.get("size"), row.get("timestamp")))


class ResearchBook:
    def __init__(self, session_factory):
        _worker_path()
        from matcher import MarketMatcher  # noqa: E402  (read-only US lookups)

        self.session_factory = session_factory
        self.http = httpx.Client(timeout=15.0)
        self._matcher_db = session_factory()
        self.matcher = MarketMatcher(self._matcher_db)
        self._last_settle_check = 0.0

    # ---- one pass -------------------------------------------------------------------------
    def tick(self) -> dict:
        db = self.session_factory()
        stats = {"signals": 0, "filled": 0, "closed": 0}
        try:
            limits = _limits(db)
            for trader in db.query(ResearchTrader).filter_by(active=True).all():
                try:
                    self._poll(db, trader, limits, stats)
                except Exception:
                    db.rollback()
                    logger.warning("Research poll failed for %s", trader.nickname, exc_info=True)
            self._retry_waiting(db, limits, stats)
            if time.time() - self._last_settle_check > SETTLE_CHECK_SECONDS:
                self._settle(db, stats)
                self._last_settle_check = time.time()
        finally:
            db.close()
        return stats

    def _poll(self, db: Session, trader: ResearchTrader, limits: dict, stats: dict) -> None:
        now_ts = int(time.time())
        if trader.watermark is None:
            trader.watermark = now_ts  # forward test: history before the start is never copied
            db.commit()
            return
        params = {"user": trader.wallet, "limit": 500, "start": max(0, trader.watermark - LOOKBACK_SECONDS)}
        rows: list[dict] = []
        for _ in range(5):
            response = self.http.get(f"{DATA_API}/v2/activity", params=params)
            response.raise_for_status()
            payload = response.json()
            rows.extend(payload.get("data") or [])
            page = payload.get("pagination") or {}
            if not page.get("has_more") or not page.get("next_cursor"):
                break
            params = {**params, "cursor": page["next_cursor"]}
        newest = trader.watermark
        for row in sorted(rows, key=lambda r: r.get("timestamp") or 0):
            if row.get("type") != "TRADE":
                continue
            newest = max(newest, int(row.get("timestamp") or 0))
            slug = (row.get("slug") or "").casefold()
            if not (slug.startswith("nba-") or slug.startswith("nfl-")):
                continue
            sid = _signal_id(trader.wallet, row)
            if db.get(ResearchSignal, sid) is not None:
                continue
            self._handle(db, trader, row, sid, limits, stats)
        trader.watermark = newest
        db.commit()

    # ---- decisions -------------------------------------------------------------------------
    def _handle(self, db: Session, trader: ResearchTrader, row: dict, sid: str, limits: dict, stats: dict) -> None:
        from decision_log import classify

        sport, kind, _ = classify(row.get("slug"))
        signal = ResearchSignal(
            id=sid, wallet=trader.wallet, condition_id=row.get("condition_id"), slug=row.get("slug"),
            sport=sport, market_type=kind, outcome=row.get("outcome"), side=(row.get("side") or "").upper(),
            source_price=float(row.get("price") or 0), source_quantity=float(row.get("size") or 0),
            source_timestamp=datetime.utcfromtimestamp(int(row.get("timestamp") or 0)),
            detected_at=datetime.utcnow(),
        )
        db.add(signal)
        stats["signals"] += 1
        open_lot = (
            db.query(ResearchPosition)
            .filter_by(wallet=trader.wallet, condition_id=signal.condition_id, outcome=signal.outcome, status="OPEN")
            .first()
        )
        if signal.side == "SELL":
            if open_lot is None:
                signal.decision, signal.reason_code = "IGNORED", "SOURCE_EXIT_NOT_HELD"
            else:
                self._exit_on_source_sell(open_lot, signal)
                signal.decision = "EXIT"
                stats["closed"] += 1
            return
        if open_lot is not None:
            signal.decision, signal.reason_code = "IGNORED_REPEAT", "POSITION_ALREADY_OPEN"
            return
        if kind not in ("moneyline", "spread"):
            signal.decision, signal.reason_code = "SKIPPED", "UNSUPPORTED_MARKET_TYPE"
            return
        self._evaluate(db, trader.wallet, signal, limits, stats)

    def _quote(self, signal: ResearchSignal, side: str):
        from pricing import executable_outcome_price, normalize_outcome

        verified = self.matcher.verify_and_map(
            signal.condition_id, intl_title="", intl_outcome=signal.outcome, intl_slug=signal.slug
        )
        if not verified:
            return None, None, None
        us_outcome = verified.outcome or signal.outcome
        key = normalize_outcome(us_outcome)
        if key is None:
            return verified, us_outcome, None
        price = executable_outcome_price(key, side, verified.best_bid, verified.best_ask)
        return verified, us_outcome, (None if price is None else round(price, 4))

    def _evaluate(self, db: Session, wallet: str, signal: ResearchSignal, limits: dict, stats: dict) -> None:
        age = (datetime.utcnow() - signal.source_timestamp).total_seconds()
        if signal.source_price < limits["floor"]:
            signal.decision, signal.reason_code = "SKIPPED", "BELOW_MIN_PRICE"
            return
        if age > limits["max_age"]:
            signal.decision, signal.reason_code = "SKIPPED", "SIGNAL_EXPIRED"
            return
        verified, us_outcome, quote = self._quote(signal, "BUY")
        if verified is None:
            signal.decision, signal.reason_code = "SKIPPED", "NO_US_MARKET"
            return
        signal.us_market_id = verified.us_market_id
        if quote is None or quote <= 0 or quote >= 1:
            signal.decision, signal.reason_code = "SKIPPED", "INSUFFICIENT_LIQUIDITY"
            return
        signal.us_quote = quote
        if (quote - signal.source_price) * 100 > limits["tolerance"]:
            signal.decision, signal.reason_code = "WAITING", "PRICE_TOLERANCE"
            return
        exposure = sum(
            p.stake_usd or 0 for p in db.query(ResearchPosition).filter_by(wallet=wallet, status="OPEN").all()
        )
        if exposure + limits["stake"] > limits["cap"] + 1e-9:
            signal.decision, signal.reason_code = "SKIPPED", "EXPOSURE_LIMIT"
            return
        shares = math.floor(limits["stake"] / quote * 100) / 100
        if shares <= 0:
            signal.decision, signal.reason_code = "SKIPPED", "ORDER_MINIMUM_NOT_MET"
            return
        fee = us_fee(quote, shares)
        game_start = self._game_start(signal.condition_id)
        db.add(ResearchPosition(
            id=f"rp|{signal.id}", wallet=wallet, condition_id=signal.condition_id, outcome=signal.outcome,
            us_market_id=verified.us_market_id, us_outcome=us_outcome, sport=signal.sport,
            market_type=signal.market_type, stake_usd=round(shares * quote + fee, 4), shares=shares,
            source_price=signal.source_price, entry_price=quote, entry_fee=fee, status="OPEN",
            opened_at=datetime.utcnow(), game_start=game_start,
        ))
        signal.decision, signal.reason_code = "PAPER_FILLED", None
        stats["filled"] += 1

    def _retry_waiting(self, db: Session, limits: dict, stats: dict) -> None:
        cutoff = datetime.utcnow() - timedelta(seconds=limits["max_age"] + 30)
        for signal in db.query(ResearchSignal).filter(
            ResearchSignal.decision == "WAITING", ResearchSignal.source_timestamp >= cutoff
        ).all():
            open_lot = (
                db.query(ResearchPosition)
                .filter_by(wallet=signal.wallet, condition_id=signal.condition_id, outcome=signal.outcome, status="OPEN")
                .first()
            )
            if open_lot is not None:
                signal.decision, signal.reason_code = "IGNORED_REPEAT", "POSITION_ALREADY_OPEN"
                continue
            try:
                self._evaluate(db, signal.wallet, signal, limits, stats)
            except Exception:
                logger.warning("Research price retry failed", exc_info=True)
            if signal.decision == "SKIPPED" and signal.reason_code == "SIGNAL_EXPIRED":
                signal.reason_code = "PRICE_TIMEOUT"
        # Waits that aged out between ticks.
        for signal in db.query(ResearchSignal).filter(
            ResearchSignal.decision == "WAITING", ResearchSignal.source_timestamp < cutoff
        ).all():
            signal.decision, signal.reason_code = "SKIPPED", "PRICE_TIMEOUT"
        db.commit()

    # ---- exits -----------------------------------------------------------------------------
    def _exit_on_source_sell(self, lot: ResearchPosition, signal: ResearchSignal) -> None:
        try:
            _, _, bid = self._quote(signal, "SELL")
        except Exception:
            bid = None
        kind = "SOURCE_SELL"
        if bid is None or bid < 0:
            bid, kind = signal.source_price, "SOURCE_SELL_NO_QUOTE"  # no US book: his price, flagged
        fee = us_fee(bid, lot.shares)
        lot.exit_price, lot.exit_fee, lot.exit_kind = bid, fee, kind
        lot.pnl_usd = round(lot.shares * bid - fee - lot.stake_usd, 4)
        lot.status, lot.closed_at = "CLOSED", datetime.utcnow()

    def _game_start(self, condition_id: str) -> datetime | None:
        try:
            market = self.http.get(f"{CLOB_API}/markets/{condition_id}").json()
            text = (market.get("game_start_time") or "").replace("Z", "+00:00")
            return datetime.fromisoformat(text).replace(tzinfo=None) if text else None
        except Exception:
            return None

    def _settle(self, db: Session, stats: dict) -> None:
        now = datetime.utcnow()
        for lot in db.query(ResearchPosition).filter_by(status="OPEN").all():
            if lot.game_start and lot.game_start > now - timedelta(hours=2):
                continue
            try:
                market = self.http.get(f"{CLOB_API}/markets/{lot.condition_id}").json()
            except Exception:
                continue
            winners = [t for t in market.get("tokens") or [] if t.get("winner") is True]
            if not market.get("closed") or len(winners) != 1:
                continue
            won = (winners[0].get("outcome") or "").casefold() == (lot.outcome or "").casefold()
            lot.exit_price, lot.exit_fee, lot.exit_kind = (1.0 if won else 0.0), 0.0, "SETTLED"
            lot.pnl_usd = round(lot.shares * lot.exit_price - lot.stake_usd, 4)
            lot.status, lot.closed_at = "CLOSED", now
            stats["closed"] += 1
        db.commit()


# ---- background runner (API service only) ----------------------------------------------------
_started = False
_start_lock = threading.Lock()


def enabled() -> bool:
    return os.getenv("RESEARCH_PAPER_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


def start_background(session_factory) -> bool:
    """Start the paper book loop once per process. Off with RESEARCH_PAPER_ENABLED=0."""
    global _started
    if not enabled():
        return False
    with _start_lock:
        if _started:
            return False
        _started = True

    def run():
        try:
            db = session_factory()
            seed_traders(db)
            db.close()
            book = ResearchBook(session_factory)
        except Exception:
            logger.warning("Research paper book could not start", exc_info=True)
            return
        while True:
            try:
                book.tick()
            except Exception:
                logger.warning("Research paper tick failed", exc_info=True)
            time.sleep(POLL_SECONDS)

    threading.Thread(target=run, daemon=True, name="research-paper-book").start()
    logger.info("Research paper book started (paper only, separate tables)")
    return True
