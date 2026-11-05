"""Replay a public wallet's closed sports trades at paper size, without touching monitoring."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.paper_trading import PaperAccount
from app.models.settings import StrategySettings
from app.services.wallet_activity import fetch_wallet_trades, last_fetch_stats, normalize_wallet
from app.timefmt import iso_utc


def _account(db: Session) -> PaperAccount:
    account = db.query(PaperAccount).filter_by(id="singleton").first()
    if not account:
        account = PaperAccount(id="singleton")
        db.add(account)
        db.flush()
    return account


def set_paper_source(db: Session, wallet: str) -> PaperAccount:
    cleaned = normalize_wallet(wallet)
    if not cleaned:
        raise ValueError("Enter a public wallet address that starts with 0x.")
    account = _account(db)
    account.test_wallet = cleaned
    db.commit()
    db.refresh(account)
    return account


def clear_paper_source(db: Session) -> PaperAccount:
    account = _account(db)
    account.test_wallet = None
    db.commit()
    db.refresh(account)
    return account


def _open_key(title: str, outcome: str, market_id: str) -> tuple[str, str]:
    return ((market_id or title or "").strip(), (outcome or "").strip())


@dataclass
class _Lot:
    title: str
    outcome: str
    quantity: float
    entry_price: float
    entry_cost: float
    opened_at: datetime
    current_price: float = 0.0
    current_value: float = 0.0
    pnl: float = 0.0
    closed_at: datetime | None = None


def _closed_row(lot: _Lot) -> dict:
    return {
        "title": lot.title,
        "outcome": lot.outcome,
        "side": "SELL",
        "price": lot.current_price,
        "entry_price": lot.entry_price,
        "exit_price": lot.current_price,
        "current_price": lot.current_price,
        "at": iso_utc(lot.closed_at),
        "qty": lot.quantity,
        "spent": lot.entry_cost,
        "pnl": lot.pnl,
        "status": "closed",
        "skip_reason": None,
    }


def run_paper_backtest(db: Session, wallet: str, limit: int = 50, sports_only: bool = True) -> dict:
    cleaned = normalize_wallet(wallet)
    if not cleaned:
        raise ValueError("Enter a public wallet address that starts with 0x.")

    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    stake, max_exposure, _, _ = (
        strategy.copy_limits(live=False) if strategy else (5.0, 50.0, 5.0, 180)
    )
    account = db.query(PaperAccount).filter_by(id="singleton").first()
    cash = (account.initial_balance if account else None) or 10000.0

    trades = fetch_wallet_trades(cleaned, limit=limit, sports_only=sports_only)
    trades = sorted(
        trades,
        key=lambda event: (
            event.get("source_timestamp") or datetime.min,
            0 if event.get("side") == "BUY" else 1,
        ),
    )
    scan = dict(last_fetch_stats)
    candidates = len(
        {
            _open_key(event["title"], event["outcome"], event["international_market_id"])
            for event in trades
            if event.get("side") == "BUY"
        }
    )
    copied = 0
    closed = 0
    skipped = 0
    skip_reasons: dict[str, int] = {}
    open_cost = 0.0
    realized = 0.0
    by_market: dict[tuple[str, str], _Lot] = {}
    closed_lots: list[_Lot] = []
    unopened: set[tuple[str, str]] = set()

    def skip(reason: str) -> None:
        nonlocal skipped
        skipped += 1
        skip_reasons[reason] = skip_reasons.get(reason, 0) + 1

    for event in trades:
        key = _open_key(event["title"], event["outcome"], event["international_market_id"])
        if event["side"] == "SELL":
            lot = by_market.pop(key, None)
            if lot is None:
                if key not in unopened:
                    skip("no_open_position")
                continue
            exit_value = lot.quantity * event["price"]
            lot.current_price = event["price"]
            lot.current_value = exit_value
            lot.pnl = exit_value - lot.entry_cost
            lot.closed_at = event["source_timestamp"]
            realized += lot.pnl
            cash += exit_value
            open_cost = max(0.0, open_cost - lot.entry_cost)
            closed += 1
            closed_lots.append(lot)
            continue

        if event["price"] <= 0:
            skip("bad_price")
            unopened.add(key)
            continue
        if key in by_market:
            skip("already_open")
            continue
        # Same rule as paper/live copy: skip if this stake would exceed max open exposure.
        if open_cost + stake > max_exposure + 1e-9:
            skip("max_exposure")
            unopened.add(key)
            continue
        if cash < stake:
            skip("insufficient_paper_cash")
            unopened.add(key)
            continue

        quantity = stake / event["price"]
        cost = quantity * event["price"]
        by_market[key] = _Lot(
            title=event["title"],
            outcome=event["outcome"] or "Yes",
            quantity=quantity,
            entry_price=event["price"],
            entry_cost=cost,
            opened_at=event["source_timestamp"],
            current_price=event["price"],
            current_value=cost,
        )
        cash -= cost
        open_cost += cost
        copied += 1

    for _lot in by_market.values():
        skip("still_open")
        copied = max(0, copied - 1)
        cash += _lot.entry_cost
    by_market.clear()

    closed_lots.sort(key=lambda lot: lot.closed_at or lot.opened_at, reverse=True)
    trade_log = [_closed_row(lot) for lot in closed_lots]
    return {
        "status": "ok",
        "wallet": cleaned,
        "trades_seen": len(trades),
        "candidates": candidates,
        "unique_trades": len(trade_log),
        "copied": copied,
        "closed": closed,
        "skipped": skipped,
        "skip_reasons": skip_reasons,
        "open_positions": 0,
        "paper_balance": cash,
        "realized_pnl": realized,
        "unrealized_pnl": 0.0,
        "total_pnl": realized,
        "stake_usd": stake,
        "max_exposure_usd": max_exposure,
        "sports_only": sports_only,
        "scan": scan,
        "empty_reason": (
            None
            if trade_log
            else (
                "no_closed_sports"
                if skip_reasons.get("still_open") or scan.get("sports_trades")
                else "no_sports"
            )
        ),
        "trade_log": trade_log,
        "recent_trades": trade_log[:12],
    }
