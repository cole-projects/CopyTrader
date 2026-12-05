"""Adaptive NBA/NFL win rates from Break the Bank's full public trade history.

This does not use CopyTrader's copied fills. It polls the same Polymarket
Data API activity feed the worker already uses, records every NBA/NFL
fill, and updates after those markets resolve.

Update rule: Beta-Binomial with historical seeds
  NBA prior: 271 games at 42.1%  → α=114.091, β=156.909
  NFL prior: 283 games at 53.4%  → α=151.122, β=131.878
  After one observation y in [0, 1]: α += y, β += (1 − y), p = α / (α + β)
  Same-game fills inside SAME_GAME_WINDOW_SECONDS count as one observation.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.adaptive import (
    AdaptiveFill,
    AdaptiveObservation,
    AdaptiveSportModel,
    AdaptiveSyncState,
)
from app.services.kelly import clip_probability, game_key
from app.services.wallet_activity import (
    fetch_activity_page,
    is_sports_trade,
    parse_trade_activity,
)

logger = logging.getLogger(__name__)

BREAK_THE_BANK = "0xf0318c32136c2db7fec88b84869aee6a1106c80c"
SAME_GAME_WINDOW_SECONDS = 600
PAGES_PER_TICK = 3
ACTIVITY_PAGE_SIZE = 500
QUOTE_LIMIT_PER_TICK = 24
RESOLVED_PRICE_LOW = 0.05
RESOLVED_PRICE_HIGH = 0.95

SPORT_SEEDS = {
    "nba": {"games": 271, "rate": 0.421},
    "nfl": {"games": 283, "rate": 0.534},
}
USER_PRIOR_GAMES = 20


def sport_from_slug(slug: str | None) -> str | None:
    import re

    from app.services.kelly import GAME_SLUG

    found = GAME_SLUG.search(slug or "")
    if found:
        return found.group("league").casefold()
    parts = re.split(r"[-_/]", (slug or "").casefold())
    if "nba" in parts:
        return "nba"
    if "nfl" in parts:
        return "nfl"
    return None


def same_game_window_seconds() -> int:
    raw = os.environ.get("ADAPTIVE_SAME_GAME_WINDOW_SECONDS", "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return SAME_GAME_WINDOW_SECONDS


def _seed_alpha_beta(games: int, rate: float) -> tuple[float, float]:
    alpha = games * rate
    beta = games * (1.0 - rate)
    return alpha, beta


def _norm_wallet(wallet: str | None) -> str:
    from app.services.wallet_activity import normalize_wallet

    return (normalize_wallet(wallet) or BREAK_THE_BANK).casefold()


def parse_win_rate_percent(raw) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if 0 <= value <= 1:
        return value
    if 0 <= value <= 100:
        return value / 100.0
    return None


def ensure_seeded(db: Session, wallet: str | None = None) -> None:
    target = _norm_wallet(wallet or BREAK_THE_BANK)
    changed = False
    for sport, seed in SPORT_SEEDS.items():
        row = (
            db.query(AdaptiveSportModel)
            .filter_by(source_wallet=target, sport=sport)
            .first()
        )
        if row:
            continue
        if target != BREAK_THE_BANK:
            continue
        alpha, beta = _seed_alpha_beta(seed["games"], seed["rate"])
        db.add(
            AdaptiveSportModel(
                source_wallet=target,
                sport=sport,
                alpha=alpha,
                beta=beta,
                probability=seed["rate"],
                prior_games=seed["games"],
                updated_at=datetime.utcnow(),
            )
        )
        changed = True
    if changed:
        db.commit()


def seed_wallet_rates(db: Session, wallet: str, nba_percent, nfl_percent) -> dict:
    """Save typed NBA/NFL percents as this wallet's starting rates.

    Break the Bank keeps 42.1 / 53.4 (and any later updates). Other wallets
    get a modest prior so heartbeat history can move the estimate.
    """
    from app.services.wallet_activity import normalize_wallet

    cleaned = normalize_wallet(wallet)
    if not cleaned:
        raise ValueError("Enter a public wallet address that starts with 0x.")
    target = cleaned.casefold()
    nba = parse_win_rate_percent(nba_percent)
    nfl = parse_win_rate_percent(nfl_percent)
    if target == BREAK_THE_BANK:
        ensure_seeded(db, target)
        if nba is None or nfl is None:
            return rates_for_wallet(db, target)
    elif nba is None or nfl is None:
        raise ValueError("Enter NBA and NFL sports win rates before saving this wallet.")
    rates = {"nba": nba, "nfl": nfl}
    for sport, rate in rates.items():
        row = (
            db.query(AdaptiveSportModel)
            .filter_by(source_wallet=target, sport=sport)
            .first()
        )
        if row:
            continue
        if target == BREAK_THE_BANK:
            seed = SPORT_SEEDS[sport]
            games, p = seed["games"], seed["rate"]
        else:
            games, p = USER_PRIOR_GAMES, rate
        alpha, beta = _seed_alpha_beta(games, p)
        db.add(
            AdaptiveSportModel(
                source_wallet=target,
                sport=sport,
                alpha=alpha,
                beta=beta,
                probability=p,
                prior_games=games,
                updated_at=datetime.utcnow(),
            )
        )
    db.commit()
    return rates_for_wallet(db, target)


def rates_for_wallet(db: Session, wallet: str | None) -> dict[str, float]:
    target = _norm_wallet(wallet)
    ensure_seeded(db, target)
    out: dict[str, float] = {}
    for sport in SPORT_SEEDS:
        row = (
            db.query(AdaptiveSportModel)
            .filter_by(source_wallet=target, sport=sport)
            .first()
        )
        if row and row.probability is not None:
            out[sport] = round(float(row.probability) * 100, 1)
    return out


def current_probability(db: Session, sport: str, wallet: str | None = None) -> float | None:
    target = _norm_wallet(wallet)
    ensure_seeded(db, target)
    row = (
        db.query(AdaptiveSportModel)
        .filter_by(source_wallet=target, sport=sport)
        .first()
    )
    if row is None or row.probability is None:
        return None
    return clip_probability(row.probability)


def probability_for_market(
    db: Session, market_id: str | None, wallet: str | None = None
) -> float | None:
    sport = sport_from_slug(market_id)
    if not sport:
        return None
    return current_probability(db, sport, wallet)


def apply_observation(db: Session, sport: str, y: float, wallet: str | None = None) -> float:
    """One Beta-Binomial update. y is 1 for a win, 0 for a loss, or a group mean."""
    target = _norm_wallet(wallet)
    ensure_seeded(db, target)
    row = (
        db.query(AdaptiveSportModel)
        .filter_by(source_wallet=target, sport=sport)
        .first()
    )
    if row is None:
        raise ValueError(f"unknown sport {sport}")
    try:
        outcome = min(1.0, max(0.0, float(y)))
    except (TypeError, ValueError):
        raise ValueError("observation must be a number")
    row.alpha = float(row.alpha or 0) + outcome
    row.beta = float(row.beta or 0) + (1.0 - outcome)
    total = row.alpha + row.beta
    row.probability = clip_probability(row.alpha / total if total else 0.5)
    row.updated_at = datetime.utcnow()
    db.commit()
    return row.probability


def _fill_id(event: dict) -> str:
    tx = (event.get("transaction_hash") or "").strip()
    wallet = (event.get("source_trader_wallet") or "").strip()
    outcome = (event.get("outcome") or "").strip()
    if tx:
        return f"{tx}_{wallet}_{outcome}"[:255]
    stamp = event.get("source_timestamp") or datetime.utcnow()
    market = event.get("international_market_id") or event.get("slug") or ""
    return f"{market}_{stamp.isoformat()}_{outcome}"[:255]


def _group_key(sport: str, slug: str | None, market_id: str | None) -> str:
    key = game_key(slug) or game_key(market_id)
    if key:
        return key
    return f"{sport}:{(market_id or slug or 'unknown').strip()}"


def _sync_state(db: Session, wallet: str) -> AdaptiveSyncState:
    target = _norm_wallet(wallet)
    row = db.query(AdaptiveSyncState).filter_by(source_wallet=target).first()
    if row is None:
        row = AdaptiveSyncState(
            source_wallet=target,
            backfill_done=False,
        )
        db.add(row)
        db.commit()
    return row


def _looks_resolved(price: float | None) -> bool:
    if price is None:
        return False
    try:
        value = float(price)
    except (TypeError, ValueError):
        return False
    return value <= RESOLVED_PRICE_LOW or value >= RESOLVED_PRICE_HIGH


def settled_result_for(side: str | None, exit_price: float) -> float:
    price = float(exit_price)
    if (side or "BUY").upper() == "SELL":
        return 1.0 if price <= 0.5 else 0.0
    return 1.0 if price >= 0.5 else 0.0


def _attach_observation(
    db: Session,
    fill: AdaptiveFill,
    window_seconds: int,
) -> AdaptiveObservation:
    group_key = fill.game_key or _group_key(fill.sport, fill.slug, fill.market_id)
    fill.game_key = group_key
    open_obs = (
        db.query(AdaptiveObservation)
        .filter_by(
            source_wallet=fill.source_wallet,
            sport=fill.sport,
            game_key=group_key,
            applied=False,
        )
        .all()
    )
    for obs in open_obs:
        delta = abs((fill.filled_at - obs.first_filled_at).total_seconds())
        if delta <= window_seconds:
            fill.observation_id = obs.id
            if fill.filled_at > obs.last_filled_at:
                obs.last_filled_at = fill.filled_at
            return obs
    obs = AdaptiveObservation(
        id=str(uuid.uuid4()),
        sport=fill.sport,
        game_key=group_key,
        source_wallet=fill.source_wallet,
        estimated_probability=fill.estimated_probability,
        first_filled_at=fill.filled_at,
        last_filled_at=fill.filled_at,
        applied=False,
    )
    db.add(obs)
    db.flush()
    fill.observation_id = obs.id
    return obs


def record_fill(db: Session, event: dict, window_seconds: int | None = None) -> AdaptiveFill | None:
    """Snapshot current p onto a BTB sports fill. Idempotent on fill id."""
    if not is_sports_trade(event):
        return None
    slug = event.get("slug") or event.get("event_slug") or ""
    sport = sport_from_slug(slug) or sport_from_slug(event.get("title"))
    if not sport:
        return None
    side = (event.get("side") or "BUY").upper()
    stamp = event.get("source_timestamp") or datetime.utcnow()
    market_id = (event.get("international_market_id") or "").strip() or None
    if side != "BUY":
        _settle_open_fills(
            db,
            wallet=_norm_wallet(event.get("source_trader_wallet")),
            market_id=market_id,
            outcome=(event.get("outcome") or "").strip(),
            exit_price=event.get("price"),
            settled_at=stamp,
            require_resolved_price=True,
        )
        return None
    fill_id = _fill_id(event)
    existing = db.query(AdaptiveFill).filter_by(id=fill_id).first()
    if existing:
        return existing
    source_wallet = _norm_wallet(event.get("source_trader_wallet"))
    ensure_seeded(db, source_wallet)
    p = current_probability(db, sport, source_wallet)
    if p is None:
        return None
    fill = AdaptiveFill(
        id=fill_id,
        source_wallet=source_wallet,
        sport=sport,
        game_key=_group_key(sport, slug, market_id),
        market_id=market_id,
        slug=slug or None,
        outcome=(event.get("outcome") or "").strip() or None,
        side=side,
        quantity=float(event.get("quantity") or 0) or None,
        price=float(event.get("price") or 0) or None,
        estimated_probability=p,
        filled_at=stamp,
        transaction_hash=(event.get("transaction_hash") or "").strip() or None,
    )
    db.add(fill)
    db.flush()
    _attach_observation(db, fill, window_seconds or same_game_window_seconds())
    db.commit()
    return fill


def _settle_open_fills(
    db: Session,
    wallet: str,
    market_id: str | None,
    outcome: str,
    exit_price,
    settled_at: datetime,
    require_resolved_price: bool,
) -> int:
    if not _looks_resolved(exit_price) and require_resolved_price:
        return 0
    try:
        price = float(exit_price)
    except (TypeError, ValueError):
        return 0
    q = db.query(AdaptiveFill).filter(
        AdaptiveFill.source_wallet == wallet,
        AdaptiveFill.settled_result.is_(None),
    )
    if market_id:
        q = q.filter(AdaptiveFill.market_id == market_id)
    if outcome:
        q = q.filter(AdaptiveFill.outcome == outcome)
    rows = q.all()
    if not rows:
        return 0
    count = 0
    for fill in rows:
        fill.settled_at = settled_at
        fill.settled_result = settled_result_for(fill.side, price)
        count += 1
        if fill.observation_id:
            _maybe_apply_observation(db, fill.observation_id)
    if count:
        db.commit()
    return count


def _maybe_apply_observation(db: Session, observation_id: str) -> None:
    obs = db.query(AdaptiveObservation).filter_by(id=observation_id).first()
    if obs is None or obs.applied:
        return
    fills = db.query(AdaptiveFill).filter_by(observation_id=obs.id).all()
    if not fills or any(row.settled_result is None for row in fills):
        return
    y = sum(float(row.settled_result) for row in fills) / len(fills)
    obs.outcome = y
    obs.settled_at = max((row.settled_at or datetime.utcnow()) for row in fills)
    apply_observation(db, obs.sport, y, obs.source_wallet)
    obs.applied = True
    db.commit()
    logger.info(
        "Adaptive %s update: y=%.3f p=%.4f from %s fill(s) on %s",
        obs.sport,
        y,
        current_probability(db, obs.sport, obs.source_wallet) or 0,
        len(fills),
        obs.game_key,
    )


def settle_from_quotes(db: Session, quotes: dict[str, dict[str, dict]]) -> int:
    """Mark open fills settled when the CLOB market is closed at 0 or 1."""
    from app.services.paper_marks import _norm

    open_fills = db.query(AdaptiveFill).filter(AdaptiveFill.settled_result.is_(None)).all()
    settled = 0
    now = datetime.utcnow()
    for fill in open_fills:
        token_quotes = quotes.get(fill.market_id or "") or {}
        found = token_quotes.get(_norm(fill.outcome)) if fill.outcome else None
        if not found and len(token_quotes) == 1:
            found = next(iter(token_quotes.values()))
        if not found or not found.get("closed"):
            continue
        try:
            price = float(found["price"])
        except (TypeError, ValueError, KeyError):
            continue
        if not _looks_resolved(price):
            continue
        fill.settled_at = now
        fill.settled_result = settled_result_for(fill.side, price)
        settled += 1
        if fill.observation_id:
            _maybe_apply_observation(db, fill.observation_id)
    if settled:
        db.commit()
    return settled


def _as_event(row, wallet: str) -> dict | None:
    if not isinstance(row, dict):
        return None
    if row.get("source_timestamp") and (row.get("slug") or row.get("international_market_id")):
        event = dict(row)
        event.setdefault("source_trader_wallet", wallet)
        return event
    return parse_trade_activity(row, wallet)


def _ingest_rows(db: Session, rows: list, wallet: str, window_seconds: int) -> tuple[int, datetime | None]:
    ingested = 0
    newest = None
    for row in rows:
        event = _as_event(row, wallet)
        if not event:
            continue
        stamp = event.get("source_timestamp")
        if stamp is not None and (newest is None or stamp > newest):
            newest = stamp
        if record_fill(db, event, window_seconds=window_seconds):
            ingested += 1
    return ingested, newest


def _fetch_and_ingest(
    db: Session,
    wallet: str,
    cursor: str | None,
    window_seconds: int,
    head: datetime | None,
    stop_at_head: bool,
    page_budget: int,
) -> tuple[int, datetime | None, str | None, bool]:
    """Returns ingested, newest stamp, next cursor, reached_end_or_head."""
    ingested = 0
    newest = None
    next_cursor = cursor
    pages = 0
    reached = False
    while pages < page_budget:
        try:
            rows, pagination = fetch_activity_page(
                wallet, cursor=next_cursor, limit=ACTIVITY_PAGE_SIZE
            )
        except Exception:
            logger.warning("Adaptive activity fetch failed", exc_info=True)
            break
        pages += 1
        page_newest = None
        for row in rows:
            if not isinstance(row, dict):
                continue
            event = parse_trade_activity(row, wallet)
            if not event:
                continue
            stamp = event.get("source_timestamp")
            if stamp is not None and (page_newest is None or stamp > page_newest):
                page_newest = stamp
            if stop_at_head and head is not None and stamp is not None and stamp <= head:
                reached = True
                continue
            if record_fill(db, event, window_seconds=window_seconds):
                ingested += 1
        if page_newest is not None and (newest is None or page_newest > newest):
            newest = page_newest
        has_more = bool(pagination.get("has_more") and pagination.get("next_cursor"))
        next_cursor = pagination.get("next_cursor") if has_more else None
        if reached or not has_more:
            reached = True
            break
    return ingested, newest, next_cursor, reached


def _quotes_for_open_fills(db: Session, quotes: dict | None) -> dict:
    if quotes is not None:
        return quotes
    open_fills = (
        db.query(AdaptiveFill)
        .filter(AdaptiveFill.settled_result.is_(None))
        .all()
    )
    ids = []
    seen = set()
    for fill in open_fills:
        cid = (fill.market_id or "").strip()
        if cid and cid not in seen:
            seen.add(cid)
            ids.append(cid)
        if len(ids) >= QUOTE_LIMIT_PER_TICK:
            break
    if not ids:
        return {}
    from app.services.paper_marks import fetch_quotes

    try:
        return fetch_quotes(ids)
    except Exception:
        logger.warning("Adaptive quote fetch failed", exc_info=True)
        return {}


def sync_adaptive_model(
    db: Session,
    activities: list | None = None,
    quotes: dict | None = None,
    wallet: str = BREAK_THE_BANK,
    window_seconds: int | None = None,
) -> dict:
    """Ingest BTB NBA/NFL activity and apply resolved observations.

    `activities` and `quotes` let tests skip HTTP. Production uses the
    Data API feed the worker already polls.
    """
    ensure_seeded(db)
    window = window_seconds or same_game_window_seconds()
    ingested = 0
    if activities is not None:
        count, _ = _ingest_rows(db, activities, wallet, window)
        ingested += count
    else:
        state = _sync_state(db, wallet)
        new_count, newest, _, _ = _fetch_and_ingest(
            db,
            wallet,
            cursor=None,
            window_seconds=window,
            head=state.head_timestamp,
            stop_at_head=state.head_timestamp is not None,
            page_budget=PAGES_PER_TICK,
        )
        ingested += new_count
        if newest is not None and (
            state.head_timestamp is None or newest > state.head_timestamp
        ):
            state.head_timestamp = newest
        if not state.backfill_done:
            backfilled, _, next_cursor, reached = _fetch_and_ingest(
                db,
                wallet,
                cursor=state.backfill_cursor,
                window_seconds=window,
                head=None,
                stop_at_head=False,
                page_budget=PAGES_PER_TICK,
            )
            ingested += backfilled
            if reached and not next_cursor:
                state.backfill_done = True
                state.backfill_cursor = None
            else:
                state.backfill_cursor = next_cursor
        state.updated_at = datetime.utcnow()
        db.commit()

    closed = settle_from_quotes(db, _quotes_for_open_fills(db, quotes))
    return {"ingested": ingested, "settled": closed}


def _wallets_to_sync(db: Session) -> list[str]:
    from app.models.paper_trading import PaperAccount
    from app.models.trader import TrackedTrader

    # Only wallets we copy now (live or paper). BreakTheBank is no longer synced unless he is set again;
    # his stored fills and rates stay as they are.
    wallets: set[str] = set()
    for trader in db.query(TrackedTrader).filter_by(is_active=True).all():
        wallets.add(_norm_wallet(trader.wallet_address))
    account = db.query(PaperAccount).filter_by(id="singleton").first()
    if account and account.test_wallet:
        wallets.add(_norm_wallet(account.test_wallet))
    return sorted(wallets)


def kelly_in_use(strategy) -> bool:
    """The adaptive rates only feed Kelly sizing. Fixed-stake books don't need them."""
    if strategy is None:
        return False
    live = (strategy.sizing_mode or "").lower() == "kelly"
    paper = (strategy.paper_sizing_mode or "").lower() == "kelly" and not bool(strategy.paper_automation_paused)
    return live or paper


def sync_tracked_wallets(db: Session) -> dict:
    """Seed BTB if needed, then ingest every tracked live and paper wallet."""
    ensure_seeded(db)
    ingested = 0
    settled = 0
    wallets = _wallets_to_sync(db)
    for wallet in wallets:
        result = sync_adaptive_model(db, wallet=wallet)
        ingested += result.get("ingested") or 0
        settled += result.get("settled") or 0
    return {"ingested": ingested, "settled": settled, "wallets": len(wallets)}
