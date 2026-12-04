"""Numbers for the Live, Execution, Performance and Trader Comparison pages. Read-only."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.config import read_execution_mode
from app.models.audit import PnlReconciliation, ResearchPosition, ResearchSignal, ResearchTrader, SignalDecision
from app.models.latency import LatencyRecord
from app.models.order import OrderRequest, Position
from app.models.settings import StrategySettings
from app.models.trader import TrackedTrader
from app.services.clear_history import in_scoreboard, scoreboard_start_utc
from app.services.realized_pnl import Reconciliations, lot_result
from app.services.trader_report import bet_type, sport_of

LATENCY_STAGES = (
    # key, label, from field, to field, what it measures
    ("source_to_detected", "His trade → we see it", "source_trade_timestamp", "first_detected_at",
     "Polymarket indexing his trade plus our 7-second polling. Most of the delay."),
    ("detected_to_submitted", "We see it → order sent", "first_detected_at", "submitted_at",
     "US market match, price check, risk checks. Includes waits for the price to come back."),
    ("submitted_to_filled", "Order sent → filled", "submitted_at", "first_fill_at",
     "Polymarket US round trip for the order."),
    ("detected_to_filled", "We see it → filled (the ~400 ms figure)", "first_detected_at", "first_fill_at",
     "What the Latency Lab calls detection to fill. Starts after his trade is already ~13 s old."),
    ("source_to_filled", "His trade → filled (the ~14 s figure)", "source_trade_timestamp", "first_fill_at",
     "End to end: the delay that moves the price you get."),
)


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return ordered[rank]


def _summary(values: list[float], digits: int = 3) -> dict:
    if not values:
        return {"n": 0, "median": None, "p95": None, "p99": None, "max": None}
    return {
        "n": len(values),
        "median": round(_pct(values, 0.5), digits),
        "p95": round(_pct(values, 0.95), digits),
        "p99": round(_pct(values, 0.99), digits),
        "max": round(max(values), digits),
    }


def _has_table(db: Session, name: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(name)
    except Exception:
        return False


def _short(wallet: str | None) -> str:
    w = wallet or ""
    return f"{w[:6]}…{w[-4:]}" if len(w) > 12 else w


def sizing_label(strategy: StrategySettings | None) -> str:
    if strategy is None:
        return "Unknown"
    mode = (strategy.sizing_mode or "kelly").strip().lower()
    if mode == "kelly":
        fraction = strategy.kelly_fraction if strategy.kelly_fraction is not None else 0.25
        names = {0.25: "Quarter-Kelly", 0.5: "Half-Kelly", 1.0: "Full Kelly"}
        return names.get(float(fraction), f"Kelly × {fraction:g}")
    return f"Fixed Stake — ${float(strategy.fixed_stake_usd or 0):.2f}"


def _exposure(db: Session, wallets: list[str]) -> float:
    held = sum(
        p.entry_cost_usd or 0
        for p in db.query(Position).filter(Position.status == "OPEN", Position.is_live.is_(True)).all()
        if p.source_trader_wallet in wallets
    )
    pending = sum(
        o.budget_usd or 0 for o in db.query(OrderRequest).filter(OrderRequest.status.in_(["PENDING", "UNCERTAIN"])).all()
    )
    return round(held + pending, 2)


def _lot_row(p: Position, rec: PnlReconciliation | None = None) -> dict:
    result = None if p.status == "OPEN" else lot_result(p, rec)
    confirmed = bool(result and result.confirmed)
    return {
        "recorded_pnl": None if p.status == "OPEN" else round(p.pnl_usd or 0, 2),
        "confirmed": confirmed,
        "id": p.id,
        "market": p.us_market_id,
        "sport": sport_of(p.us_market_id),
        "type": bet_type(p.us_market_id),
        "opened_at": p.opened_at.isoformat() if p.opened_at else None,
        "closed_at": p.closed_at.isoformat() if p.closed_at else None,
        "entry_price": p.entry_price,
        "cost": round(p.entry_cost_usd or 0, 2),
        "entry_fee": None if p.entry_fee_usd is None else round(p.entry_fee_usd, 2),
        "status": p.status,
        # Polymarket's figure when the lot has been checked; the bot's own record otherwise.
        "pnl": None if result is None else round(result.pnl, 2),
    }


# ---- Live Trading ------------------------------------------------------------------------------
def live_overview(db: Session) -> dict:
    strategy = db.query(StrategySettings).filter_by(id="singleton").first()
    mode = read_execution_mode()
    traders = db.query(TrackedTrader).filter_by(is_active=True).all()
    wallets = [t.wallet_address for t in traders]
    stake, cap, tolerance, max_age = strategy.copy_limits(live=True) if strategy else (None, None, None, None)
    exposure = _exposure(db, wallets)
    lots = (
        db.query(Position).filter(Position.is_live.is_(True)).order_by(Position.opened_at.desc()).limit(15).all()
    )
    recs = {}
    if lots and _has_table(db, "pnl_reconciliations"):
        recs = {r.position_id: r for r in db.query(PnlReconciliation).filter(
            PnlReconciliation.position_id.in_([p.id for p in lots])).all()}
    failures = []
    if _has_table(db, "signal_decisions"):
        for row in (
            db.query(SignalDecision)
            .filter(SignalDecision.decision == "FAILED")
            .order_by(SignalDecision.decided_at.desc())
            .limit(15)
            .all()
        ):
            failures.append({
                "at": row.decided_at.isoformat() if row.decided_at else None,
                "market": row.us_market_id or row.slug,
                "reason": row.reason_code,
                "source_price": row.source_price,
                "us_quote": row.us_quote,
            })
    return {
        "trader": [{"name": t.nickname or _short(t.wallet_address), "wallet": _short(t.wallet_address)} for t in traders],
        "mode": "live" if mode.allows_live_orders else "paper",
        "mode_label": "Live — real money" if mode.allows_live_orders else "Paper — no real orders",
        "paused": bool(strategy.automation_paused) if strategy else True,
        "sizing_mode": (strategy.sizing_mode or "kelly") if strategy else None,
        "sizing_label": sizing_label(strategy),
        "stake_usd": stake,
        "exposure_usd": exposure,
        "max_exposure_usd": cap,
        "price_tolerance_cents": tolerance,
        "max_signal_age_seconds": max_age,
        "min_entry_price_cents": round(strategy.min_entry_price(live=True) * 100) if strategy else None,
        "copy_source_exits": bool(strategy.copy_source_exits) if strategy else None,
        "price_recovery": bool(strategy.price_recovery_monitoring_enabled) if strategy else None,
        "recent_executions": [_lot_row(p, recs.get(p.id)) for p in lots],
        "recent_failures": failures,
        "decision_log_ready": _has_table(db, "signal_decisions"),
    }


# ---- Execution Analytics -----------------------------------------------------------------------
def execution_analytics(db: Session, days: int = 14) -> dict:
    since = max(scoreboard_start_utc(), datetime.utcnow() - timedelta(days=days))
    records = [
        r for r in db.query(LatencyRecord).filter(LatencyRecord.created_at >= since).all()
        if (r.is_live_fill or "no") == "yes"
    ]
    stages = []
    for key, label, start, end, meaning in LATENCY_STAGES:
        values = [
            (getattr(r, end) - getattr(r, start)).total_seconds()
            for r in records
            if getattr(r, start) and getattr(r, end)
        ]
        stages.append({"key": key, "label": label, "meaning": meaning, "seconds": _summary(values)})

    slips = [
        100 * (r.actual_fill_price - r.source_price)
        for r in records
        if r.actual_fill_price is not None and r.source_price is not None
    ]
    slippage = {
        **_summary(slips, 2),
        "mean": round(sum(slips) / len(slips), 2) if slips else None,
        "same_or_better_pct": round(100 * sum(s <= 0.0001 for s in slips) / len(slips)) if slips else None,
    }

    decisions: dict = {"ready": _has_table(db, "signal_decisions"), "since": None}
    if decisions["ready"]:
        rows = db.query(SignalDecision).filter(SignalDecision.source_timestamp >= since).all()
        first = db.query(SignalDecision).order_by(SignalDecision.created_at.asc()).first()
        decisions["since"] = first.created_at.isoformat() if first and first.created_at else None
        buys = [r for r in rows if r.side == "BUY"]
        by_decision = Counter(r.decision for r in buys)
        executed, failed = by_decision.get("EXECUTED", 0), by_decision.get("FAILED", 0)
        reasons = Counter(
            r.reason_code or r.decision for r in buys if r.decision in ("SKIPPED", "EXPIRED", "FAILED", "WAITING")
        )
        eligible_markets = Counter(
            r.reason_code for r in buys if r.decision != "EXECUTED" and r.sport in ("nba", "nfl")
            and r.reason_code not in ("POSITION_ALREADY_OPEN", None)
        )
        decisions.update({
            "signals": len(rows),
            "buys": len(buys),
            "sells": sum(r.side == "SELL" for r in rows),
            "nba_nfl_buys": sum(r.sport in ("nba", "nfl") for r in buys),
            "by_decision": dict(by_decision),
            "fill_rate_pct": round(100 * executed / (executed + failed)) if executed + failed else None,
            "orders_sent": executed + failed,
            "skip_reasons": [{"reason": k, "count": v} for k, v in reasons.most_common()],
            "nba_nfl_skip_reasons": [{"reason": k, "count": v} for k, v in eligible_markets.most_common()],
            "recent": [
                {
                    "at": r.source_timestamp.isoformat() if r.source_timestamp else None,
                    "market": r.us_market_id or r.slug,
                    "sport": r.sport,
                    "type": r.market_type,
                    "side": r.side,
                    "his_price": r.source_price,
                    "us_quote": r.us_quote,
                    "fill_price": r.fill_price,
                    "stake": r.stake_usd,
                    "exposure": r.exposure_at_detection,
                    "decision": r.decision,
                    "reason": r.reason_code,
                    "detected_after_s": (
                        round((r.detected_at - r.source_timestamp).total_seconds(), 1)
                        if r.detected_at and r.source_timestamp else None
                    ),
                }
                for r in sorted(
                    (r for r in rows if r.sport in ("nba", "nfl") and r.reason_code != "POSITION_ALREADY_OPEN"),
                    key=lambda r: r.source_timestamp or datetime.min,
                    reverse=True,
                )[:40]
            ],
        })
    return {"since": since.isoformat(), "days": days, "fills": len(records), "latency": stages,
            "slippage_cents": slippage, "decisions": decisions}


# ---- Performance -------------------------------------------------------------------------------
def _totals(rows: list[dict]) -> dict:
    staked = sum(r["cost"] for r in rows)
    pnl = sum(r["pnl"] for r in rows)
    wins = sum(r["pnl"] > 0 for r in rows)
    return {
        "bets": len(rows),
        "wins": wins,
        "pnl": round(pnl, 2),
        "staked": round(staked, 2),
        "roi_pct": round(100 * pnl / staked, 1) if staked else None,
        "fees": round(sum(r["fees"] for r in rows), 2),
    }


def performance(db: Session) -> dict:
    lots = [p for p in db.query(Position).filter(Position.is_live.is_(True)).all() if in_scoreboard(p.opened_at)]
    recs = Reconciliations.load(db)
    checked_at = recs.checked_at
    recorded, corrected, corrections = [], [], []
    for p in lots:
        if p.status == "OPEN":
            continue
        rec = recs.get(p.id)
        base = {"sport": sport_of(p.us_market_id), "type": bet_type(p.us_market_id)}
        recorded.append({**base, "pnl": p.pnl_usd or 0, "cost": p.entry_cost_usd or 0,
                         "fees": (p.entry_fee_usd or 0) + (p.exit_fee_usd or 0)})
        result = lot_result(p, rec)  # the same figure every other page shows
        corrected.append({**base, "pnl": result.pnl, "cost": result.cost, "fees": result.fees,
                          **({} if result.confirmed else {"unconfirmed": True})})
        if result.confirmed:
            if rec.status == "CORRECTED":
                corrections.append({
                    "market": p.us_market_id, "issues": (rec.issues or "").split(","),
                    "recorded": round(p.pnl_usd or 0, 2), "exchange": round(rec.exchange_pnl, 2),
                    "difference": round(rec.difference or 0, 2),
                })

    def split(rows):
        return {
            "all": _totals(rows),
            "by_sport": {s: _totals([r for r in rows if r["sport"] == s]) for s in ("nba", "nfl")},
            "by_type": {
                f"{s}_{t}": _totals([r for r in rows if r["sport"] == s and r["type"] == t])
                for s in ("nba", "nfl") for t in ("moneyline", "spread")
            },
        }

    open_lots = [p for p in lots if p.status == "OPEN"]
    unrealized = sum((p.current_value_usd or 0) - (p.entry_cost_usd or 0) for p in open_lots)
    simulated = None
    if _has_table(db, "research_positions"):
        bench = db.query(ResearchTrader).filter_by(is_benchmark=True).first()
        if bench is not None:
            closed = db.query(ResearchPosition).filter_by(wallet=bench.wallet, status="CLOSED").all()
            simulated = {
                "label": "PAPER — same trader, $3, live rules, from the forward-test start",
                "since": bench.started_at.isoformat() if bench.started_at else None,
                **_totals([{"pnl": r.pnl_usd or 0, "cost": r.stake_usd or 0,
                            "fees": (r.entry_fee or 0) + (r.exit_fee or 0)} for r in closed]),
            }
    return {
        "since": scoreboard_start_utc().isoformat(),
        "reconciled_at": checked_at.isoformat() if checked_at else None,
        "confirmed_lots": sum(1 for r in corrected if not r.get("unconfirmed")),
        "closed_lots": len(recorded),
        "recorded": split(recorded),
        "corrected": split(corrected),
        "corrections": sorted(corrections, key=lambda c: c["difference"]),
        "realized_pnl": round(sum(r["pnl"] for r in corrected), 2),
        "unrealized_pnl": round(unrealized, 2),
        "open_lots": len(open_lots),
        "open_cost": round(sum(p.entry_cost_usd or 0 for p in open_lots), 2),
        "simulated": simulated,
    }


# ---- Trader Comparison (paper) -----------------------------------------------------------------
def _drawdown(closed: list[ResearchPosition]) -> float:
    peak = running = worst = 0.0
    for lot in sorted(closed, key=lambda r: r.closed_at or datetime.min):
        running += lot.pnl_usd or 0
        peak = max(peak, running)
        worst = max(worst, peak - running)
    return round(worst, 2)


def _roi_interval(closed: list[ResearchPosition]) -> tuple[float | None, float | None]:
    """90% interval for ROI from per-bet returns (normal approximation; wide with few bets)."""
    returns = [(r.pnl_usd or 0) / r.stake_usd for r in closed if r.stake_usd]
    if len(returns) < 10:
        return None, None
    mean = sum(returns) / len(returns)
    var = sum((x - mean) ** 2 for x in returns) / (len(returns) - 1)
    half = 1.645 * math.sqrt(var / len(returns))
    return round(100 * (mean - half), 1), round(100 * (mean + half), 1)


def _first_lots(lots: list[ResearchPosition]) -> list[ResearchPosition]:
    """One lot per trader, market and side. Before 2026-12-04 a burst of fills could open dozens of
    duplicate lots on one game; those rows are kept as evidence but counted once."""
    seen, out = set(), []
    for lot in sorted(lots, key=lambda r: (r.opened_at or datetime.min, r.id)):
        key = (lot.condition_id, (lot.outcome or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        out.append(lot)
    return out


def _game_key(slug: str | None, fallback: str) -> str:
    parts = (slug or "").split("-")
    return "-".join(parts[:6]) if len(parts) >= 6 else fallback


def _edge(lots: list[ResearchPosition], slugs: dict[str, str]) -> dict:
    """Average cents per share between the closing line and the price we would have paid.

    The 90% range resamples whole games, because lines on the same game win or lose together.
    """
    by_game: dict[str, list[tuple[float, float]]] = {}
    for lot in lots:
        if lot.close_price is None or lot.entry_price is None or not lot.shares:
            continue
        before = 100 * (lot.close_price - lot.entry_price)
        after = before - 100 * (lot.entry_fee or 0) / lot.shares
        by_game.setdefault(_game_key(slugs.get(lot.id), lot.condition_id or lot.id), []).append((before, after))
    values = [v for game in by_game.values() for v in game]
    if not values:
        return {"bets": 0, "games": 0, "before_fee_cents": None, "after_fee_cents": None,
                "low_cents": None, "high_cents": None}
    games = list(by_game.values())
    low = high = None
    if len(games) >= 5:
        rng = random.Random(0)
        means = []
        for _ in range(1000):
            sample = [v for _ in games for v in games[rng.randrange(len(games))]]
            means.append(sum(a for _, a in sample) / len(sample))
        means.sort()
        low, high = round(means[50], 2), round(means[949], 2)
    return {
        "bets": len(values),
        "games": len(games),
        "before_fee_cents": round(sum(b for b, _ in values) / len(values), 2),
        "after_fee_cents": round(sum(a for _, a in values) / len(values), 2),
        "low_cents": low,
        "high_cents": high,
    }


def _trader_block(db: Session, trader: ResearchTrader) -> dict:
    signals = db.query(ResearchSignal).filter_by(wallet=trader.wallet).all()
    all_lots = db.query(ResearchPosition).filter_by(wallet=trader.wallet).all()
    lots = _first_lots(all_lots)
    closed = [r for r in lots if r.status == "CLOSED"]
    open_lots = [r for r in lots if r.status == "OPEN"]
    entries = [
        r for r in signals
        if r.side == "BUY" and r.decision != "IGNORED_REPEAT" and r.reason_code != "UNSUPPORTED_MARKET_TYPE"
    ]
    skips = Counter(r.reason_code for r in entries if r.decision in ("SKIPPED", "WAITING"))
    slips = [100 * (r.entry_price - r.source_price) for r in lots if r.entry_price is not None and r.source_price]
    slugs = {f"rp|{r.id}": r.slug for r in signals}
    recent = datetime.utcnow() - timedelta(days=7)
    delays = [
        (r.detected_at - r.source_timestamp).total_seconds() for r in signals
        if r.detected_at and r.source_timestamp and r.detected_at >= recent
    ]
    follow = [r for r in closed if r.pnl_follow_sells_usd is not None]
    lo, hi = _roi_interval(closed)

    def block(rows):
        return _totals([{"pnl": r.pnl_usd or 0, "cost": r.stake_usd or 0,
                         "fees": (r.entry_fee or 0) + (r.exit_fee or 0)} for r in rows])

    return {
        "name": trader.nickname or _short(trader.wallet),
        "wallet": _short(trader.wallet),
        "benchmark": bool(trader.is_benchmark),
        "active": bool(trader.active),
        "started_at": trader.started_at.isoformat() if trader.started_at else None,
        "days": round((datetime.utcnow() - trader.started_at).total_seconds() / 86400, 1) if trader.started_at else 0,
        "signals": len(signals),
        "new_entries": len(entries),
        "paper_fills": len(lots),
        "duplicate_lots_ignored": len(all_lots) - len(lots),
        "copy_rate_pct": round(100 * len(lots) / len(entries)) if entries else None,
        "skip_reasons": [{"reason": k, "count": v} for k, v in skips.most_common()],
        "closed": block(closed),
        "by_sport": {s: block([r for r in closed if r.sport == s]) for s in ("nba", "nfl")},
        "by_type": {t: block([r for r in closed if r.market_type == t]) for t in ("moneyline", "spread")},
        "exits": dict(Counter(r.exit_kind for r in closed)),
        # Held lots where he sold first, plus older lots that were closed on his sell (before 2026-12-04).
        "sold_first": sum(1 for r in lots if r.source_sold_at is not None
                          or (r.exit_kind or "").startswith("SOURCE_SELL")),
        "follow_sells": {
            "bets": len(follow),
            "pnl": round(sum(r.pnl_follow_sells_usd for r in follow), 2),
            "hold_pnl": round(sum(r.pnl_usd or 0 for r in follow), 2),
        },
        "edge": _edge(lots, slugs),
        "detection_seconds": {"median": round(_pct(delays, 0.5), 1) if delays else None, "count": len(delays)},
        "open": len(open_lots),
        "open_exposure": round(sum(r.stake_usd or 0 for r in open_lots), 2),
        "max_drawdown": _drawdown(closed),
        "slippage_cents": {"median": round(_pct(slips, 0.5), 2) if slips else None,
                           "mean": round(sum(slips) / len(slips), 2) if slips else None},
        "roi_90_low": lo,
        "roi_90_high": hi,
        "enough_data": len(closed) >= 100,
    }


def trader_comparison(db: Session) -> dict:
    """Active paper traders side by side, plus archived traders whose rows are kept."""
    if not _has_table(db, "research_traders"):
        return {"ready": False, "traders": [], "archived": []}
    active, archived = [], []
    for trader in db.query(ResearchTrader).all():
        if trader.active:
            active.append(_trader_block(db, trader))
        elif db.query(ResearchPosition).filter_by(wallet=trader.wallet).first() is not None:
            archived.append(_trader_block(db, trader))
    active.sort(key=lambda t: -(t["closed"]["roi_pct"] if t["closed"]["roi_pct"] is not None else -999))
    return {"ready": True, "label": "PAPER — simulated copies, no real money", "traders": active,
            "archived": archived}
