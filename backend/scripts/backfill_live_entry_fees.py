"""Backfill Polymarket's buy fee into closed live positions so Spent/P&L match Polymarket.

For each closed live lot: find its buy fill -> order request -> Polymarket order id, read the real
commission Polymarket charged on that order (portfolio activities), and set
    Spent = shares x entry price + fee share for this lot
P&L moves down by the same amount. Idempotent (recomputes from shares x price each run).
Lots adopted straight from the Polymarket portfolio (wallet "polymarket") already carry its cost.

Dry run by default. Apply with:  python scripts/backfill_live_entry_fees.py --apply
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal  # noqa: E402
from app.models.order import Fill, OrderRequest, Position  # noqa: E402
from app.services.position_marks import MANUAL_WALLET, _amount, _us_client  # noqa: E402


def buy_commissions(client) -> dict[str, tuple[float, float]]:
    """Polymarket order id -> (total buy commission $, filled shares), from portfolio activities."""
    fees: dict[str, float] = defaultdict(float)
    shares: dict[str, float] = {}
    seen: set[str] = set()
    cursor = None
    for _ in range(200):
        page = client.get_activities(cursor=cursor, limit=50)
        for act in page.get("activities") or []:
            trade = act.get("trade") or {}
            for leg in ("aggressorExecution", "passiveExecution"):
                ex = trade.get(leg) or {}
                order = ex.get("order") or {}
                oid = order.get("id")
                if not oid or ex.get("id") in seen:
                    continue
                if order.get("action") != "ORDER_ACTION_BUY":
                    continue
                seen.add(ex.get("id"))
                fees[oid] += _amount(ex.get("commissionNotionalCollected")) or 0.0
                # Partial fills repeat the order with a growing cumQuantity; keep the largest (full fill).
                shares[oid] = max(shares.get(oid, 0.0), float(order.get("cumQuantity") or 0))
        cursor = page.get("nextCursor") or page.get("cursor")
        if page.get("eof") or not cursor:
            break
    return {oid: (fees[oid], shares.get(oid, 0.0)) for oid in fees}


def main(apply: bool) -> None:
    db = SessionLocal()
    commissions = buy_commissions(_us_client())
    lots = (
        db.query(Position)
        .filter(Position.is_live.is_(True), Position.status != "OPEN")
        .order_by(Position.opened_at)
        .all()
    )
    changed = skipped = 0
    total_fee = 0.0
    for p in lots:
        if p.source_trader_wallet == MANUAL_WALLET:
            skipped += 1
            continue
        fill = (
            db.query(Fill)
            .filter(Fill.us_market_id == p.us_market_id, Fill.side == "BUY", Fill.filled_at == p.opened_at)
            .first()
        )
        order = db.query(OrderRequest).filter_by(id=fill.order_request_id).first() if fill else None
        oid = order.exchange_order_id if order else None
        if not oid or oid not in commissions:
            print(f"SKIP  #{p.close_number} {p.us_market_id}: no Polymarket order/fee found")
            skipped += 1
            continue
        fee_total, order_shares = commissions[oid]
        qty = abs(p.quantity_held or 0)
        fee = fee_total * (qty / order_shares) if order_shares else fee_total
        new_cost = round(qty * (p.entry_price or 0) + fee, 4)
        delta = new_cost - (p.entry_cost_usd or 0)
        if abs(delta) < 0.00005:
            continue
        print(
            f"{'FIX ' if apply else 'WOULD'} #{p.close_number} {p.us_market_id}: "
            f"spent ${p.entry_cost_usd:.4f} -> ${new_cost:.4f} (fee ${fee:.4f}); "
            f"P&L ${p.pnl_usd or 0:.4f} -> ${(p.pnl_usd or 0) - delta:.4f}"
        )
        if apply:
            p.entry_cost_usd = new_cost
            if p.pnl_usd is not None:
                p.pnl_usd = round(p.pnl_usd - delta, 6)
        changed += 1
        total_fee += delta
    if apply:
        db.commit()
    print(
        f"\n{'Updated' if apply else 'Would update'} {changed} closed live lots; skipped {skipped}. "
        f"Total P&L change: -${total_fee:.2f}"
    )


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
