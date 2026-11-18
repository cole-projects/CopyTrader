"""Replace the estimated 2% exit fee on closed live positions with Polymarket's real sell fee.

CopyTrader closes every live lot as  P&L = shares x exit price x 0.98 - Spent,  including lots that
simply settled (Polymarket charges nothing at settlement). This recomputes
    exit value = shares x exit price - real sell commission for this lot
using the SELL commissions in Polymarket's portfolio activities (per market, spread over the shares
actually sold). Markets with no sells (settled) get no exit fee. Idempotent.

Dry run by default. Apply with:  python scripts/backfill_live_exit_fees.py --apply
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal  # noqa: E402
from app.models.order import Position  # noqa: E402
from app.services.position_closer import held_no_outcome  # noqa: E402
from app.services.position_marks import _amount, _us_client  # noqa: E402


def sell_commissions(client) -> dict[tuple[str, str], tuple[float, float]]:
    """(market slug, outcome side) -> (total sell commission $, shares sold), from portfolio activities.

    Keyed by side so a market traded on both sides (e.g. YES Buffaloes and NO Sun Devils) keeps
    each side's fees separate.
    """
    fee: dict[tuple[str, str], float] = defaultdict(float)
    sold: dict[tuple[str, str], float] = defaultdict(float)
    seen: set[str] = set()
    cursor = None
    for _ in range(200):
        page = client.get_activities(cursor=cursor, limit=50)
        for act in page.get("activities") or []:
            trade = act.get("trade") or {}
            for leg in ("aggressorExecution", "passiveExecution"):
                ex = trade.get(leg) or {}
                order = ex.get("order") or {}
                commission = _amount(ex.get("commissionNotionalCollected"))
                if not order.get("id") or ex.get("id") in seen or commission is None:
                    continue  # the counterparty's leg has no commission for us
                if order.get("action") != "ORDER_ACTION_SELL":
                    continue
                seen.add(ex.get("id"))
                slug = order.get("marketSlug") or (order.get("marketMetadata") or {}).get("slug")
                if not slug:
                    continue
                key = (slug, "NO" if order.get("outcomeSide") == "OUTCOME_SIDE_NO" else "YES")
                fee[key] += commission
                sold[key] += float(ex.get("lastShares") or 0)
        cursor = page.get("nextCursor") or page.get("cursor")
        if page.get("eof") or not cursor:
            break
    return {key: (fee[key], sold[key]) for key in fee}


def lot_key(p: Position) -> tuple[str, str]:
    return (p.us_market_id, "NO" if held_no_outcome(p.outcome, p.us_market_id) else "YES")


def main(apply: bool) -> None:
    db = SessionLocal()
    sells = sell_commissions(_us_client())
    lots = (
        db.query(Position)
        .filter(Position.is_live.is_(True), Position.status != "OPEN")
        .order_by(Position.opened_at)
        .all()
    )
    qty_by_market: dict[tuple[str, str], float] = defaultdict(float)
    for p in lots:
        qty_by_market[lot_key(p)] += abs(p.quantity_held or 0)

    changed = 0
    total = 0.0
    for p in lots:
        if p.current_price is None or p.pnl_usd is None:
            continue
        qty = abs(p.quantity_held or 0)
        gross = qty * p.current_price
        fee_total, sold = sells.get(lot_key(p), (0.0, 0.0))
        market_qty = qty_by_market[lot_key(p)] or qty
        # Spread the market's real sell fee over the shares that were actually sold.
        sold_share = min(1.0, sold / market_qty) if market_qty else 0.0
        lot_fee = (fee_total / sold * qty * sold_share) if sold else 0.0
        exit_value = round(gross - lot_fee, 6)
        new_pnl = round(exit_value - (p.entry_cost_usd or 0), 6)
        delta = new_pnl - p.pnl_usd
        if abs(delta) < 0.00005:
            continue
        kind = "sold" if sold else "settled"
        print(
            f"{'FIX ' if apply else 'WOULD'} #{p.close_number} {p.us_market_id} ({kind}): "
            f"exit fee ${gross - (p.current_value_usd or gross):.4f} -> ${lot_fee:.4f}; "
            f"P&L ${p.pnl_usd:.4f} -> ${new_pnl:.4f}"
        )
        if apply:
            p.current_value_usd = exit_value
            p.pnl_usd = new_pnl
        changed += 1
        total += delta
    if apply:
        db.commit()
    print(f"\n{'Updated' if apply else 'Would update'} {changed} closed live lots. Total P&L change: {total:+.2f}")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
