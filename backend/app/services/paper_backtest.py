"""Replay a public wallet's closed sports trades with backtest-only copy settings."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.models.paper_trading import PaperAccount
from app.models.settings import StrategySettings
from app.services.fees import net_exit_value
from app.services.kelly import copy_stake, game_key, kelly_controls, one_bet_per_game
from app.services.paper_marks import fetch_clob_market
from app.services.price_window import buy_quote_from_match, price_too_expensive
from app.services.wallet_activity import fetch_wallet_trades, last_fetch_stats, normalize_wallet
from app.timefmt import iso_utc

logger = logging.getLogger(__name__)
_WORKER = Path(__file__).resolve().parents[3] / "worker"
_CLOB = "https://clob.polymarket.com"
_US_CLOB = "https://clob.polymarket.us"
_US_GATEWAY = "https://gateway.polymarket.us"
_HTTP = {"User-Agent": "CopyTrader/backtest"}
_MATCHER = None


class UsClobUnavailable(ValueError):
    """US CLOB is unreachable. Mixed-host backtests are refused unless fallback is allowed."""


def _allow_international_clob_fallback() -> bool:
    raw = os.environ.get("ALLOW_INTERNATIONAL_CLOB_FALLBACK", "")
    return raw.strip().strip('"').strip("'").lower() in {"1", "true", "yes", "on"}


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
    slug: str = ""


def _unix(stamp: datetime | None) -> int | None:
    if stamp is None:
        return None
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return int(stamp.replace(tzinfo=timezone.utc).timestamp())


def _sports_matcher():
    global _MATCHER
    if str(_WORKER) not in sys.path:
        sys.path.insert(0, str(_WORKER))
    from sports import SportsMatcher

    if _MATCHER is None:
        _MATCHER = SportsMatcher(httpx.Client(timeout=10.0, headers=_HTTP))
    return _MATCHER


def _intl_from_event(event: dict) -> dict | None:
    slug = event.get("slug") or ""
    cid = event.get("international_market_id") or ""
    if not slug or not cid:
        return None
    clob = fetch_clob_market(cid) or {}
    tokens = clob.get("tokens") if isinstance(clob, dict) else None
    outcomes = [row.get("outcome") for row in tokens or [] if isinstance(row, dict) and row.get("outcome")]
    if not outcomes:
        if event.get("outcome"):
            outcomes = [event.get("outcome")]
        else:
            return None
    kind = "spreads" if "spread" in slug.casefold() else "moneyline"
    question = (clob.get("question") if isinstance(clob, dict) else None) or event.get("title") or ""
    line = None
    if kind == "spreads":
        found = re.search(r"\(([+-]?\d+(?:\.\d+)?)\)", question)
        if not found:
            return None
        line = float(found.group(1))
    return {
        "slug": slug,
        "conditionId": cid,
        "outcomes": outcomes,
        "sportsMarketType": kind,
        "line": line,
        "gameStartTime": clob.get("game_start_time") if isinstance(clob, dict) else None,
        "question": question,
    }


def match_us_market(event: dict) -> tuple[dict, str] | None:
    """Identical US NBA/NFL contract live copy would buy, including settled games."""
    intl = _intl_from_event(event)
    if not intl:
        return None
    matcher = _sports_matcher()
    matcher._intl[intl["slug"]] = intl
    try:
        found = matcher.match(
            event.get("international_market_id") or "",
            intl["slug"],
            event.get("outcome") or "",
        )
    except Exception:
        logger.warning("Backtest US match failed", exc_info=True)
        return None
    if not found:
        return None
    listed, outcome = found
    quoted = _fetch_us_market(listed.get("slug") if isinstance(listed, dict) else None)
    market = quoted or listed
    if not isinstance(market, dict):
        return None
    return market, outcome


def us_market_exists(event: dict) -> bool:
    """True when live copy would find an identical US NBA/NFL contract, including settled games."""
    return match_us_market(event) is not None


def _fetch_us_market(slug: str | None) -> dict | None:
    cleaned = (slug or "").strip().strip("/")
    if not cleaned or "/" in cleaned or ".." in cleaned:
        return None
    try:
        response = httpx.get(
            f"{_US_GATEWAY}/v1/market/slug/{cleaned}",
            headers=_HTTP,
            timeout=10.0,
        )
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    payload = response.json()
    market = payload.get("market") if isinstance(payload, dict) else None
    return market if isinstance(market, dict) else None


def _token_id(value) -> str | None:
    if isinstance(value, dict):
        for key in ("token_id", "tokenId", "clobTokenId"):
            text = str(value.get(key) or "").strip()
            if text:
                return text
        return None
    text = str(value or "").strip()
    return text or None


def _us_token_for_outcome(market: dict | None, us_outcome: str | None) -> str | None:
    """CLOB token for the US Yes/No side live copy would buy. Not the international condition id."""
    if not isinstance(market, dict):
        return None
    wanted = (us_outcome or "Yes").strip().casefold()
    for token in market.get("tokens") or []:
        if not isinstance(token, dict):
            continue
        if (token.get("outcome") or "").strip().casefold() == wanted:
            found = _token_id(token)
            if found:
                return found
    ids = market.get("clobTokenIds")
    if isinstance(ids, str):
        try:
            ids = json.loads(ids)
        except ValueError:
            ids = []
    if isinstance(ids, list) and ids:
        outcomes = market.get("outcomes") or ["Yes", "No"]
        if isinstance(outcomes, str):
            try:
                outcomes = json.loads(outcomes)
            except ValueError:
                outcomes = ["Yes", "No"]
        for token, name in zip(ids, outcomes if isinstance(outcomes, list) else []):
            if str(name or "").strip().casefold() == wanted:
                found = _token_id(token)
                if found:
                    return found
    for side in market.get("marketSides") or []:
        if not isinstance(side, dict):
            continue
        name = "yes" if side.get("long") is True else "no"
        if name == wanted:
            found = _token_id(side)
            if found:
                return found
    return None


def _token_for_outcome(condition_id: str, outcome: str) -> str | None:
    """Tests patch this. Production fill uses _us_token_for_outcome on the US market."""
    market = fetch_clob_market(condition_id)
    return _us_token_for_outcome(market, outcome)


def _fetch_prices_history(base: str, token_id: str, start: int, end: int) -> tuple[list[dict] | None, str | None]:
    """Return (history, None) when the host answers 200, or (None, reason) on failure."""
    params = {"market": token_id, "startTs": start, "endTs": end, "fidelity": 1}
    try:
        response = httpx.get(
            f"{base}/prices-history",
            params=params,
            headers=_HTTP,
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        return None, f"error ({exc})"
    if response.status_code != 200:
        return None, f"HTTP {response.status_code}"
    payload = response.json()
    rows = payload.get("history") if isinstance(payload, dict) else None
    return [row for row in rows or [] if isinstance(row, dict)], None


def _price_history(
    token_id: str,
    start: int,
    end: int,
    allow_international_clob_fallback: bool | None = None,
) -> list[dict]:
    """US CLOB only. International host is used only when allow_international_clob_fallback is on."""
    if allow_international_clob_fallback is None:
        allow_international_clob_fallback = _allow_international_clob_fallback()
    history, failure = _fetch_prices_history(_US_CLOB, token_id, start, end)
    if failure is None:
        return history
    logger.error(
        "US CLOB unavailable (%s): tried %s. Refusing a silent switch to %s. "
        "Set allow_international_clob_fallback to use the international host.",
        failure,
        _US_CLOB,
        _CLOB,
    )
    if not allow_international_clob_fallback:
        raise UsClobUnavailable(
            f"US CLOB is unreachable ({failure}) at {_US_CLOB}. "
            f"Refusing to fall back to {_CLOB}. "
            "Set allow_international_clob_fallback to run a mixed-host backtest."
        )
    logger.warning(
        "allow_international_clob_fallback is on: using international CLOB %s after US CLOB %s failed (%s).",
        _CLOB,
        _US_CLOB,
        failure,
    )
    intl, intl_failure = _fetch_prices_history(_CLOB, token_id, start, end)
    if intl_failure is None:
        return intl
    logger.error("International CLOB also failed (%s) at %s.", intl_failure, _CLOB)
    return []


def _first_print_in_window(
    history: list[dict], source: float, start: int, max_cents: float, max_age: int
) -> float | None:
    at_open = None
    for point in history:
        try:
            when = int(point.get("t"))
            price = float(point.get("p"))
        except (TypeError, ValueError):
            continue
        if when <= start:
            at_open = price
        elif at_open is not None:
            break
    if at_open is not None and not price_too_expensive("BUY", source, at_open, max_cents):
        return at_open
    deadline = start + int(max_age)
    for point in history:
        try:
            when = int(point.get("t"))
            price = float(point.get("p"))
        except (TypeError, ValueError):
            continue
        if when < start or when > deadline:
            continue
        if not price_too_expensive("BUY", source, price, max_cents):
            return price
    return None


def fill_price_in_window(
    event: dict,
    max_cents: float,
    max_age: int,
    us_match: tuple[dict, str] | None = None,
) -> float | None:
    """First US executable print within max_age of his buy that is within max_cents. None = timeout."""
    try:
        source = float(event.get("price") or 0)
    except (TypeError, ValueError):
        return None
    if source <= 0:
        return None
    start = _unix(event.get("source_timestamp"))
    found = us_match if us_match is not None else match_us_market(event)
    token = _us_token_for_outcome(found[0], found[1]) if found else None
    if token is None and found is None:
        token = _token_for_outcome(
            event.get("international_market_id") or "", event.get("outcome") or ""
        )
    if start is None:
        if found:
            quote = buy_quote_from_match(found)
            if quote is not None and not price_too_expensive("BUY", source, quote, max_cents):
                return quote
        return None
    if token:
        history = _price_history(token, start - 30, start + int(max_age))
        picked = _first_print_in_window(history, source, start, max_cents, max_age)
        if picked is not None:
            return picked
    if found:
        quote = buy_quote_from_match(found)
        if quote is not None and not price_too_expensive("BUY", source, quote, max_cents):
            return quote
    return None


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
    stake, max_exposure, max_cents, max_age = (
        strategy.copy_limits(book="backtest") if strategy else (5.0, 50.0, 5.0, 180)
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
            exit_value = net_exit_value(lot.quantity * event["price"])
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
        if strategy and strategy.below_min_entry_price(event["price"], book="backtest"):
            skip("below_min_price")
            unopened.add(key)
            continue
        if not us_market_exists(event):
            skip("no_market_match")
            unopened.add(key)
            continue
        found = match_us_market(event)
        fill_price = fill_price_in_window(event, max_cents, max_age, us_match=found)
        if fill_price is None:
            skip("price_timeout")
            unopened.add(key)
            continue
        stake_now, kelly_skip = (
            copy_stake(
                strategy,
                event["price"],
                market_id=event.get("slug") or event.get("international_market_id"),
                db=db,
                us_ask=fill_price,
                max_price_diff_cents=max_cents,
                source_wallet=cleaned,
                book="backtest",
            )
            if strategy
            else (stake, None)
        )
        if kelly_skip:
            skip(kelly_skip.lower())
            unopened.add(key)
            continue
        this_game = game_key(event.get("slug"))
        if (
            strategy
            and one_bet_per_game(strategy, book="backtest")
            and this_game
            and any(game_key(lot.slug) == this_game for lot in by_market.values())
        ):
            skip("kelly_same_game")
            unopened.add(key)
            continue
        if open_cost + stake_now > max_exposure + 1e-9:
            skip("max_exposure")
            unopened.add(key)
            continue
        if cash < stake_now:
            skip("insufficient_paper_cash")
            unopened.add(key)
            continue

        quantity = stake_now / fill_price
        cost = quantity * fill_price
        by_market[key] = _Lot(
            title=event["title"],
            outcome=event["outcome"] or "Yes",
            quantity=quantity,
            entry_price=fill_price,
            entry_cost=cost,
            opened_at=event["source_timestamp"],
            current_price=fill_price,
            current_value=cost,
            slug=event.get("slug") or "",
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
    sizing_mode, _, fraction, bankroll, _, _ = (
        kelly_controls(strategy, book="backtest")
        if strategy
        else ("fixed", stake, None, None, "manual", 0.0)
    )
    copied_stakes = [lot.entry_cost for lot in closed_lots if lot.entry_cost]
    actual_stake = (
        sum(copied_stakes) / len(copied_stakes)
        if copied_stakes
        else (0.0 if sizing_mode == "kelly" else stake)
    )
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
        "stake_usd": actual_stake,
        "sizing_mode": sizing_mode,
        "kelly_fraction": 0.25 if fraction is None else fraction,
        "kelly_bankroll_usd": 50.0 if bankroll is None else bankroll,
        "max_exposure_usd": max_exposure,
        "max_price_difference_cents": max_cents,
        "max_signal_age_seconds": max_age,
        "min_entry_price_cents": strategy.min_entry_price(book="backtest") * 100 if strategy else 0.0,
        "using_live_rules": False,
        "using_backtest_rules": True,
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
