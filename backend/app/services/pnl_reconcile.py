"""Check every live copy's recorded P&L against Polymarket US's own records.

Polymarket is the authority. For each market we read our own fills (shares, price, commission) and
the settlement, and rebuild the result as cash in minus cash out. The result is written to
pnl_reconciliations beside the position. Positions, fills and orders are never changed here, so the
original (wrong) numbers stay on record as evidence and no live lot is opened, edited or closed.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.audit import PnlReconciliation
from app.models.order import Position
from app.services.clear_history import in_scoreboard
from app.services.position_closer import (
    DUST_QTY,
    _amount,
    exit_price_from_resolution,
    unwrap_resolution,
)

logger = logging.getLogger(__name__)

TOLERANCE = 0.02  # dollars; rounding on Polymarket's side is a cent per leg
BUY_ACTIONS = {"ORDER_ACTION_BUY"}
SELL_ACTIONS = {"ORDER_ACTION_SELL"}


def _with_retry(call, attempts: int = 4):
    """Polymarket rate-limits bursts; this is an offline check, so wait and try again."""
    for attempt in range(attempts):
        try:
            return call()
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.5 * 2**attempt)


def _all_activities(client, activity_type: str, slug: str, max_pages: int = 10) -> list[dict]:
    rows: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        payload = _with_retry(
            lambda: client.get_activities(types=activity_type, market_slug=slug, cursor=cursor, limit=50)
        )
        rows.extend(a for a in payload.get("activities") or [] if isinstance(a, dict))
        cursor = payload.get("nextCursor") or payload.get("cursor")
        if payload.get("eof", True) or not cursor:
            break
    return rows


def _our_execution(trade: dict) -> dict:
    """Our leg of a trade. The other leg is the counterparty (it can even show a maker rebate)."""
    leg = "aggressorExecution" if trade.get("isAggressor", True) else "passiveExecution"
    execution = trade.get(leg) or {}
    return execution if isinstance(execution, dict) else {}


def _outcome_px(yes_px: float, order: dict) -> float:
    intent = order.get("intent") or ""
    side = order.get("outcomeSide") or ""
    short = intent.endswith("_SHORT") or side == "OUTCOME_SIDE_NO"
    return round(1 - yes_px, 6) if short else yes_px


def exchange_ledger(client, slug: str) -> dict:
    """Cash flows for one market from Polymarket's own records."""
    ledger = {
        "buy_shares": 0.0, "buy_cost": 0.0, "buy_fee": 0.0,
        "sell_shares": 0.0, "sell_proceeds": 0.0, "sell_fee": 0.0,
        "payout": None, "settle_price": None, "settled": False,
    }
    seen: set = set()
    for activity in _all_activities(client, "ACTIVITY_TYPE_TRADE", slug):
        trade = activity.get("trade") or {}
        execution = _our_execution(trade)
        order = execution.get("order") or {}
        if order.get("marketSlug") not in (None, slug) or execution.get("id") in seen:
            continue
        seen.add(execution.get("id"))
        shares = _amount(execution.get("lastShares")) or 0.0
        yes_px = _amount(execution.get("lastPx"))
        if shares <= 0 or yes_px is None:
            continue
        px = _outcome_px(yes_px, order)
        fee = _amount(execution.get("commissionNotionalCollected")) or 0.0
        if order.get("action") in BUY_ACTIONS:
            ledger["buy_shares"] += shares
            ledger["buy_cost"] += shares * px
            ledger["buy_fee"] += fee
        elif order.get("action") in SELL_ACTIONS:
            ledger["sell_shares"] += shares
            ledger["sell_proceeds"] += shares * px
            ledger["sell_fee"] += fee
    held = ledger["buy_shares"] - ledger["sell_shares"]
    for activity in _all_activities(client, "ACTIVITY_TYPE_POSITION_RESOLUTION", slug):
        resolution = unwrap_resolution(activity)
        if resolution.get("marketSlug") not in (None, slug):
            continue
        before = resolution.get("beforePosition") or {}
        qty = abs(_amount(before.get("netPositionDecimal") or before.get("netPosition")) or held)
        price = exit_price_from_resolution(resolution, qty)
        if price is None:
            # Short side with no cash shown yet: realized excludes fees, so payout = realized + share cost.
            realized = _amount((resolution.get("afterPosition") or {}).get("realized"))
            avg = ledger["buy_cost"] / ledger["buy_shares"] if ledger["buy_shares"] else None
            if realized is None or avg is None:
                continue
            payout = realized + qty * avg
            price = payout / qty if qty else 0.0
        ledger["payout"] = (ledger["payout"] or 0.0) + qty * price
        ledger["settle_price"] = round(price, 4)
        ledger["settled"] = True
    return ledger


def _issues(lots: list[Position], ledger: dict, recorded_exit: float | None) -> list[str]:
    issues = []
    local_qty = sum(abs(p.quantity_held or 0) for p in lots)
    if ledger["buy_shares"] > DUST_QTY and local_qty <= DUST_QTY:
        issues.append("ZERO_SHARES")
    recorded_cost = sum(p.entry_cost_usd or 0 for p in lots)
    if ledger["buy_fee"] > 0.005 and recorded_cost + 0.005 < ledger["buy_cost"] + ledger["buy_fee"] - 0.005:
        issues.append("MISSING_BUY_FEE")
    if ledger["settled"] and recorded_exit is not None:
        entry = lots[0].entry_price or 0
        if ledger["settle_price"] >= 0.999 and abs(recorded_exit - entry) < 0.02:
            issues.append("WIN_AT_ENTRY_PRICE")
        elif ledger["settle_price"] <= 0.001 and recorded_exit > 0.001:
            issues.append("LOSS_ABOVE_ZERO")
        elif abs(recorded_exit - ledger["settle_price"]) > 0.02:
            issues.append("EXIT_PRICE_MISMATCH")
    return issues


def reconcile_live_pnl(db: Session, client=None, write: bool = True) -> dict:
    """Rebuild each closed live copy's P&L from Polymarket. Returns totals plus one row per market."""
    if client is None:
        from app.services.position_closer import _client

        client = _client()
    if client is None:
        return {"status": "no_client", "rows": []}

    lots_by_slug: dict[str, list[Position]] = defaultdict(list)
    for p in db.query(Position).filter(Position.is_live.is_(True)).all():
        if in_scoreboard(p.opened_at) and p.us_market_id:
            lots_by_slug[p.us_market_id].append(p)

    rows = []
    unreadable: list[str] = []
    now = datetime.utcnow()
    for slug, lots in sorted(lots_by_slug.items()):
        try:
            ledger = exchange_ledger(client, slug)
        except Exception:
            logger.warning("Could not read Polymarket records for %s", slug, exc_info=True)
            unreadable.append(slug)
            continue
        time.sleep(0.2)
        closed = [p for p in lots if p.status != "OPEN"]
        open_lots = [p for p in lots if p.status == "OPEN"]
        fees = ledger["buy_fee"] + ledger["sell_fee"]
        cash_in = ledger["sell_proceeds"] + (ledger["payout"] or 0.0)
        exchange_cost = ledger["buy_cost"]
        exchange_pnl = cash_in - exchange_cost - fees
        recorded_pnl = sum(p.pnl_usd or 0 for p in closed)
        recorded_exit = closed[0].current_price if closed else None
        remaining = ledger["buy_shares"] - ledger["sell_shares"]
        if not ledger["settled"] and remaining > DUST_QTY:
            status, exit_kind = "OPEN", "OPEN"
        elif ledger["buy_shares"] <= DUST_QTY:
            status, exit_kind = "NO_EXCHANGE_RECORD", None
        else:
            exit_kind = "SETTLED" if ledger["settled"] else "SOLD"
            status = "MATCHED" if open_lots == [] and abs(recorded_pnl - exchange_pnl) <= TOLERANCE else "CORRECTED"
            if open_lots:
                status = "PENDING"  # Polymarket says it's over, the bot still shows it open
        issues = _issues(lots, ledger, recorded_exit) if status in ("CORRECTED", "PENDING") else []
        if status == "CORRECTED" and not issues:
            issues = ["PNL_MISMATCH"]
        row = {
            "market": slug,
            "positions": [p.id for p in lots],
            "status": status,
            "issues": issues,
            "recorded_qty": round(sum(abs(p.quantity_held or 0) for p in lots), 4),
            "exchange_qty": round(ledger["buy_shares"], 4),
            "recorded_cost": round(sum(p.entry_cost_usd or 0 for p in lots), 4),
            "exchange_cost": round(exchange_cost, 4),
            "entry_fee": round(ledger["buy_fee"], 4),
            "exit_fee": round(ledger["sell_fee"], 4),
            "recorded_exit_price": recorded_exit,
            "exchange_exit_price": ledger["settle_price"] if ledger["settled"] else (
                round(ledger["sell_proceeds"] / ledger["sell_shares"], 4) if ledger["sell_shares"] else None
            ),
            "exit_kind": exit_kind,
            "recorded_pnl": round(recorded_pnl, 4),
            "exchange_pnl": round(exchange_pnl, 4) if status != "OPEN" else None,
        }
        row["difference"] = (
            round(row["exchange_pnl"] - row["recorded_pnl"], 4) if row["exchange_pnl"] is not None else None
        )
        rows.append(row)

    if write:
        for row in rows:
            # One reconciliation row per lot; a market's figures are split by share of quantity.
            lots = lots_by_slug[row["market"]]
            total = sum(abs(p.quantity_held or 0) for p in lots) or len(lots)
            for p in lots:
                share = (abs(p.quantity_held or 0) / total) if total and any(l.quantity_held for l in lots) else 1 / len(lots)
                rec = db.get(PnlReconciliation, p.id) or PnlReconciliation(position_id=p.id)
                rec.us_market_id = row["market"]
                rec.status = row["status"]
                rec.issues = ",".join(row["issues"]) or None
                rec.recorded_qty = abs(p.quantity_held or 0)
                rec.exchange_qty = row["exchange_qty"] * share
                rec.recorded_cost = p.entry_cost_usd
                rec.exchange_cost = row["exchange_cost"] * share
                rec.entry_fee = row["entry_fee"] * share
                rec.exit_fee = row["exit_fee"] * share
                rec.recorded_exit_price = p.current_price if p.status != "OPEN" else None
                rec.exchange_exit_price = row["exchange_exit_price"]
                rec.exit_kind = row["exit_kind"]
                rec.recorded_pnl = p.pnl_usd if p.status != "OPEN" else None
                rec.exchange_pnl = None if row["exchange_pnl"] is None else row["exchange_pnl"] * share
                rec.difference = None if row["difference"] is None else row["difference"] * share
                rec.checked_at = now
                db.merge(rec)
        db.commit()

    done = [r for r in rows if r["exchange_pnl"] is not None]
    return {
        "status": "ok",
        "checked_at": now.isoformat(),
        "markets": len(rows),
        "unreadable": unreadable,
        "matched": sum(r["status"] == "MATCHED" for r in rows),
        "corrected": sum(r["status"] == "CORRECTED" for r in rows),
        "pending": sum(r["status"] == "PENDING" for r in rows),
        "open": sum(r["status"] == "OPEN" for r in rows),
        "recorded_pnl": round(sum(r["recorded_pnl"] for r in done), 2),
        "exchange_pnl": round(sum(r["exchange_pnl"] for r in done), 2),
        "difference": round(sum(r["difference"] for r in done), 2),
        "entry_fees": round(sum(r["entry_fee"] for r in rows), 2),
        "exit_fees": round(sum(r["exit_fee"] for r in rows), 2),
        "rows": rows,
    }


# ---- background runner (API service) ---------------------------------------------------------
import threading  # noqa: E402

RECONCILE_EVERY_SECONDS = 3600
_state = {"running": False, "last": None, "error": None}
_state_lock = threading.Lock()
_loop_started = False


def run_once(session_factory) -> bool:
    """Run one reconciliation in a thread. False if one is already running."""
    with _state_lock:
        if _state["running"]:
            return False
        _state["running"] = True

    def work():
        db = session_factory()
        try:
            result = reconcile_live_pnl(db)
            _state["last"] = {k: v for k, v in result.items() if k != "rows"}
            _state["error"] = None
        except Exception as exc:
            db.rollback()
            _state["error"] = type(exc).__name__
            logger.warning("P&L reconciliation failed", exc_info=True)
        finally:
            db.close()
            _state["running"] = False

    threading.Thread(target=work, daemon=True, name="pnl-reconcile").start()
    return True


def status() -> dict:
    return dict(_state)


def start_background(session_factory) -> None:
    """Re-check against Polymarket every hour (read-only on positions)."""
    global _loop_started
    if _loop_started:
        return
    _loop_started = True

    def loop():
        while True:
            run_once(session_factory)
            time.sleep(RECONCILE_EVERY_SECONDS)

    threading.Thread(target=loop, daemon=True, name="pnl-reconcile-loop").start()
