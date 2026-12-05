"""Copy new source trades onto the paper account with simulated money."""

from __future__ import annotations

import logging
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.models.paper_trading import PaperAccount, PaperOrder, PaperPosition
from app.models.settings import StrategySettings
from app.models.trader import TraderCursor
from app.services.close_number import assign_close_number
from app.services.fees import net_exit_value
from app.services.kelly import copy_stake, one_bet_per_game, same_game_already_open
from app.services.price_window import buy_quote_from_match, price_too_expensive, signal_age_seconds
from app.services.wallet_activity import (
    DATA_API,
    is_copyable_sports_trade,
    normalize_wallet,
    parse_trade_activity,
)

logger = logging.getLogger(__name__)
_TICK_LOCK = threading.Lock()
_LAST_TICK = 0.0
_TICK_EVERY = 7.0
_WORKER = Path(__file__).resolve().parents[3] / "worker"
_US_GATEWAY = "https://gateway.polymarket.us"


def _fetch_us_market(client: httpx.Client, slug: str | None) -> dict | None:
    cleaned = (slug or "").strip().strip("/")
    if not cleaned or "/" in cleaned or ".." in cleaned:
        return None
    try:
        response = client.get(f"{_US_GATEWAY}/v1/market/slug/{cleaned}", timeout=10.0)
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    payload = response.json()
    market = payload.get("market") if isinstance(payload, dict) else None
    return market if isinstance(market, dict) else None


def _sports_match(event: dict):
    if str(_WORKER) not in sys.path:
        sys.path.insert(0, str(_WORKER))
    from sports import SportsMatcher

    slug = event.get("slug") or ""
    client = httpx.Client(timeout=10.0, headers={"User-Agent": "CopyTrader/paper"})
    matcher = SportsMatcher(client)
    if not matcher.handles(slug):
        return None
    found = matcher.match(
        event.get("international_market_id") or "",
        slug,
        event.get("outcome") or "",
    )
    if found is None:
        return None
    listed, outcome = found
    quoted = _fetch_us_market(client, listed.get("slug") if isinstance(listed, dict) else None)
    return (quoted or listed), outcome


def _should_wait(source_price, us_price, max_cents) -> bool:
    if us_price is None:
        return True
    return price_too_expensive("BUY", source_price, us_price, max_cents)


def _paper_cursor_key(wallet: str) -> str:
    """Keep paper's start point off the live worker cursor for the same 0x."""
    return f"paper:{wallet}"


def _watermark(db: Session, wallet: str) -> datetime | None:
    row = db.query(TraderCursor).filter_by(wallet_address=_paper_cursor_key(wallet)).first()
    return row.last_processed_timestamp if row else None


def _save_watermark(db: Session, wallet: str, seen_at: datetime) -> None:
    key = _paper_cursor_key(wallet)
    row = db.query(TraderCursor).filter_by(wallet_address=key).first()
    if row:
        row.last_processed_timestamp = seen_at
    else:
        db.add(TraderCursor(wallet_address=key, last_processed_timestamp=seen_at))
    db.commit()


def poll_new_source_trades(db: Session, wallet: str) -> list[dict]:
    """New TRADE/REDEEM rows after the paper watermark. First poll only sets the start point."""
    watermark = _watermark(db, wallet)
    response = httpx.get(
        f"{DATA_API}/v2/activity",
        params={"user": wallet, "limit": 100},
        headers={"User-Agent": "CopyTrader/paper"},
        timeout=15.0,
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data") if isinstance(payload, dict) else payload
    rows = rows if isinstance(rows, list) else []
    parsed = [parse_trade_activity(row, wallet) for row in rows if isinstance(row, dict)]
    parsed = [event for event in parsed if event]
    if not parsed:
        if watermark is None:
            _save_watermark(db, wallet, datetime.utcnow())
        return []
    newest = max(event["source_timestamp"] for event in parsed)
    if watermark is None:
        _save_watermark(db, wallet, newest)
        logger.info("Paper monitor start point set for %s; older trades ignored", wallet)
        return []
    fresh = [event for event in parsed if event["source_timestamp"] > watermark]
    fresh.sort(key=lambda event: event["source_timestamp"] or datetime.min)
    if newest > watermark:
        _save_watermark(db, wallet, newest)
    return fresh


def _open_paper_lot(db: Session, event: dict, account: PaperAccount, stake: float) -> dict | None:
    price = float(event.get("price") or 0)
    if price <= 0:
        return None
    cost = stake
    qty = stake / price
    if (account.current_balance or 0) < cost:
        logger.info("Paper copy skipped: need $%.2f, have $%.2f", cost, account.current_balance or 0)
        return None
    now = datetime.utcnow()
    position = PaperPosition(
        id=str(uuid.uuid4()),
        test_wallet=event.get("source_trader_wallet"),
        market=event.get("title") or event.get("slug") or "Unknown market",
        condition_id=event.get("international_market_id") or None,
        slug=event.get("slug") or None,
        outcome=event.get("outcome") or "Yes",
        side="BUY",
        quantity=qty,
        entry_price=price,
        current_price=price,
        entry_cost=cost,
        current_value=cost,
        unrealized_pnl=0.0,
        status="OPEN",
        opened_at=event.get("source_timestamp") or now,
    )
    db.add(position)
    account.current_balance = (account.current_balance or 0) - cost
    account.total_trades = (account.total_trades or 0) + 1
    db.commit()
    return {"position_id": position.id, "entry_price": price, "entry_cost_usd": cost}


def _close_paper_lot(db: Session, event: dict, account: PaperAccount) -> int:
    cid = (event.get("international_market_id") or "").strip()
    outcome = (event.get("outcome") or "").strip()
    held = (
        db.query(PaperPosition)
        .filter_by(status="OPEN", condition_id=cid, outcome=outcome)
        .all()
    )
    if not held and event.get("title"):
        held = (
            db.query(PaperPosition)
            .filter_by(status="OPEN", market=event.get("title"), outcome=outcome)
            .all()
        )
    price = float(event.get("price") or 0)
    closed = 0
    for position in held:
        exit_value = net_exit_value((position.quantity or 0) * price)
        pnl = exit_value - (position.entry_cost or 0)
        position.current_price = price
        position.current_value = exit_value
        position.unrealized_pnl = pnl
        position.status = "CLOSED"
        position.closed_at = datetime.utcnow()
        assign_close_number(db, position)
        account.realized_pnl = (account.realized_pnl or 0) + pnl
        account.current_balance = (account.current_balance or 0) + exit_value
        closed += 1
    if closed:
        db.commit()
    return closed


def _wait_id(cid: str, outcome: str) -> str:
    return f"wait|{cid}|{outcome}"


def _parse_wait_id(order_id: str) -> tuple[str, str] | None:
    if not order_id.startswith("wait|"):
        return None
    parts = order_id.split("|", 2)
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def _cancel_price_wait(db: Session, cid: str, outcome: str) -> None:
    row = db.query(PaperOrder).filter_by(id=_wait_id(cid, outcome), status="WAITING_FOR_PRICE").first()
    if row:
        row.status = "CANCELLED"
        db.commit()


def _park_price_wait(db: Session, event: dict, account: PaperAccount, stake: float) -> None:
    cid = (event.get("international_market_id") or "").strip()
    outcome = (event.get("outcome") or "").strip()
    if not cid or not outcome:
        return
    wait_id = _wait_id(cid, outcome)
    existing = db.query(PaperOrder).filter_by(id=wait_id).first()
    if existing:
        if existing.status == "WAITING_FOR_PRICE":
            return
        existing.status = "WAITING_FOR_PRICE"
        existing.limit_price = float(event.get("price") or 0)
        existing.budget_usd = stake
        existing.submitted_at = event.get("source_timestamp")
        existing.market = event.get("slug") or event.get("title") or existing.market
        db.commit()
        return
    db.add(
        PaperOrder(
            id=wait_id,
            test_wallet=event.get("source_trader_wallet") or account.test_wallet,
            market=event.get("slug") or event.get("title") or cid,
            outcome=outcome,
            side="BUY",
            quantity=0,
            limit_price=float(event.get("price") or 0),
            budget_usd=stake,
            status="WAITING_FOR_PRICE",
            submitted_at=event.get("source_timestamp") or datetime.utcnow(),
        )
    )
    db.commit()
    logger.info(
        "Paper waiting for US price to return to $%.2f within the age window (%s)",
        float(event.get("price") or 0),
        event.get("title") or cid,
    )


def _paper_stake(db: Session, strategy: StrategySettings, event: dict, us_price, max_cents: float):
    """Paper Kelly stake at this US ask. Flat paper stake when Kelly is off."""
    return copy_stake(
        strategy,
        event.get("price"),
        market_id=event.get("slug") or event.get("international_market_id"),
        db=db,
        us_ask=us_price,
        max_price_diff_cents=max_cents,
        source_wallet=event.get("source_trader_wallet"),
        live=False,
    )


def _retry_price_waits(
    db: Session,
    account: PaperAccount,
    strategy: StrategySettings,
    max_exposure: float,
    max_age: int,
    max_cents: float,
    match_fn,
) -> tuple[int, int]:
    copied = 0
    skipped = 0
    waiting = db.query(PaperOrder).filter_by(status="WAITING_FOR_PRICE").all()
    for order in waiting:
        parsed = _parse_wait_id(order.id)
        if parsed is None:
            order.status = "CANCELLED"
            skipped += 1
            continue
        cid, outcome = parsed
        if strategy.below_min_entry_price(order.limit_price, live=False):
            order.status = "CANCELLED"
            skipped += 1
            logger.info("Paper copy skipped: BELOW_MIN_PRICE (%s)", order.market)
            continue
        age = signal_age_seconds(order.submitted_at)
        if age > max_age:
            order.status = "EXPIRED"
            skipped += 1
            logger.info("Paper PRICE_TIMEOUT after %.0fs for %s", age, order.market)
            continue
        event = {
            "source_trader_wallet": order.test_wallet,
            "international_market_id": cid,
            "outcome": outcome,
            "side": "BUY",
            "price": order.limit_price,
            "source_timestamp": order.submitted_at,
            "slug": order.market,
            "title": order.market,
        }
        try:
            found = match_fn(event)
        except Exception:
            logger.warning("Paper price-wait match failed", exc_info=True)
            continue
        if found is None:
            continue
        us_price = buy_quote_from_match(found)
        if _should_wait(order.limit_price, us_price, max_cents):
            continue
        existing = (
            db.query(PaperPosition).filter_by(status="OPEN", condition_id=cid, outcome=outcome).first()
        )
        if existing:
            order.status = "CANCELLED"
            skipped += 1
            continue
        stake, skip = _paper_stake(db, strategy, event, us_price, max_cents)
        if skip == "PRICE_TOLERANCE" or stake <= 0:
            if skip and skip != "PRICE_TOLERANCE":
                order.status = "CANCELLED"
                skipped += 1
                logger.info("Paper copy skipped: %s (%s)", skip, order.market)
            continue
        if one_bet_per_game(strategy, live=False) and same_game_already_open(db, event.get("slug"), paper=True):
            order.status = "CANCELLED"
            skipped += 1
            logger.info("Paper copy skipped: KELLY_SAME_GAME (%s)", order.market)
            continue
        open_cost = sum(pos.entry_cost or 0 for pos in db.query(PaperPosition).filter_by(status="OPEN").all())
        if open_cost + stake > max_exposure + 1e-9:
            continue
        event["price"] = us_price
        if _open_paper_lot(db, event, account, stake):
            order.status = "FILLED"
            order.filled_at = datetime.utcnow()
            copied += 1
        else:
            skipped += 1
    if waiting:
        db.commit()
    return copied, skipped


def copy_new_paper_trades(
    db: Session,
    events: list[dict] | None = None,
    match=None,
    force: bool = False,
) -> dict:
    """Pull new source trades into simulated paper lots. No live orders."""
    global _LAST_TICK
    now = time.monotonic()
    if not force and now - _LAST_TICK < _TICK_EVERY:
        return {"copied": 0, "closed": 0, "skipped": 0, "reason": "throttled"}
    if not _TICK_LOCK.acquire(blocking=False):
        return {"copied": 0, "closed": 0, "skipped": 0, "reason": "busy"}
    try:
        strategy = db.query(StrategySettings).filter_by(id="singleton").first()
        if strategy is None or bool(strategy.paper_automation_paused):
            return {"copied": 0, "closed": 0, "skipped": 0, "reason": "paused"}
        account = db.query(PaperAccount).filter_by(id="singleton").first()
        wallet = normalize_wallet(account.test_wallet if account else None)
        if not account or not wallet:
            return {"copied": 0, "closed": 0, "skipped": 0, "reason": "no_wallet"}
        _, max_exposure, max_cents, max_age = strategy.copy_limits(live=False)
        try:
            incoming = events if events is not None else poll_new_source_trades(db, wallet)
        except httpx.HTTPError as exc:
            logger.warning("Paper monitor poll failed: %s", exc)
            return {"copied": 0, "closed": 0, "skipped": 0, "reason": "poll_failed"}
        copied = 0
        closed = 0
        skipped = 0
        match_fn = match or _sports_match
        waited, wait_skipped = _retry_price_waits(
            db, account, strategy, max_exposure, max_age, max_cents, match_fn
        )
        copied += waited
        skipped += wait_skipped
        for event in incoming:
            cid = (event.get("international_market_id") or "").strip()
            outcome = (event.get("outcome") or "").strip()
            if event.get("side") == "SELL":
                _cancel_price_wait(db, cid, outcome)
                if strategy.paper_copy_source_exits is False:
                    logger.info("Paper: he sold %s; held to settlement (copy sells off)", event.get("title") or cid)
                    continue
                closed += _close_paper_lot(db, event, account)
                continue
            if not is_copyable_sports_trade(event):
                skipped += 1
                continue
            if strategy.below_min_entry_price(event.get("price"), live=False):
                skipped += 1
                logger.info(
                    "Paper copy skipped: BELOW_MIN_PRICE %.2f (%s)",
                    float(event.get("price") or 0),
                    event.get("title") or cid,
                )
                continue
            existing = (
                db.query(PaperPosition)
                .filter_by(status="OPEN", condition_id=cid, outcome=outcome)
                .first()
            )
            if existing:
                skipped += 1
                continue
            if signal_age_seconds(event.get("source_timestamp")) > max_age:
                skipped += 1
                continue
            try:
                found = match_fn(event)
            except Exception:
                logger.warning("Paper sports match failed", exc_info=True)
                skipped += 1
                continue
            if found is None:
                skipped += 1
                continue
            us_price = buy_quote_from_match(found)
            if _should_wait(event.get("price"), us_price, max_cents):
                _park_price_wait(db, event, account, 0)
                continue
            stake, skip = _paper_stake(db, strategy, event, us_price, max_cents)
            if skip or stake <= 0:
                if skip == "PRICE_TOLERANCE":
                    _park_price_wait(db, event, account, 0)
                else:
                    skipped += 1
                    logger.info("Paper copy skipped: %s (%s)", skip or "KELLY_NO_EDGE", event.get("title") or cid)
                continue
            if one_bet_per_game(strategy, live=False) and same_game_already_open(
                db, event.get("slug"), paper=True
            ):
                skipped += 1
                logger.info("Paper copy skipped: KELLY_SAME_GAME (%s)", event.get("title") or cid)
                continue
            open_cost = sum(
                pos.entry_cost or 0
                for pos in db.query(PaperPosition).filter_by(status="OPEN").all()
            )
            if open_cost + stake > max_exposure + 1e-9:
                skipped += 1
                continue
            fill_event = dict(event)
            fill_event["price"] = us_price
            if _open_paper_lot(db, fill_event, account, stake):
                copied += 1
            else:
                skipped += 1
        _LAST_TICK = time.monotonic()
        if copied or closed:
            logger.info("Paper monitor copied %s, closed %s, skipped %s", copied, closed, skipped)
        return {"copied": copied, "closed": closed, "skipped": skipped, "reason": None}
    finally:
        _TICK_LOCK.release()
