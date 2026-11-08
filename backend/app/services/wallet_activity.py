"""Public Polymarket wallet activity for copy source and paper backtests."""

import re
from datetime import datetime, timezone

import httpx

DATA_API = "https://data-api.polymarket.com"
WALLET_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")


def normalize_wallet(value: str | None) -> str | None:
    text = (value or "").strip()
    if WALLET_RE.match(text):
        return text
    return None


def _ts(raw) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw, tz=timezone.utc).replace(tzinfo=None)
    text = str(raw).strip()
    if text.isdigit():
        return datetime.fromtimestamp(int(text), tz=timezone.utc).replace(tzinfo=None)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def parse_trade_activity(activity: dict, wallet: str) -> dict | None:
    kind = (activity.get("type") or activity.get("activityType") or "").upper()
    stamp = _ts(activity.get("timestamp") or activity.get("matchTime"))
    if stamp is None:
        return None
    market_id = (
        activity.get("conditionId")
        or activity.get("condition_id")
        or activity.get("international_market_id")
        or ""
    )
    title = (activity.get("title") or activity.get("slug") or market_id or "Unknown market").strip()
    if kind in {"REDEEM", "ACTIVITY_TYPE_REDEEM"}:
        try:
            quantity = float(activity.get("size") or activity.get("quantity") or 0)
            usdc = float(activity.get("usdc_size") or activity.get("usdcSize") or 0)
        except (TypeError, ValueError):
            return None
        if quantity <= 0:
            return None
        price = (usdc / quantity) if usdc > 0 else 0.0
        side = "SELL"
    elif kind in {"TRADE", "ACTIVITY_TYPE_TRADE"}:
        try:
            price = float(activity.get("price") or 0)
            quantity = float(activity.get("size") or activity.get("quantity") or 0)
        except (TypeError, ValueError):
            return None
        if price <= 0 or quantity <= 0:
            return None
        side = (activity.get("side") or "").upper()
        if side not in {"BUY", "SELL"}:
            return None
    else:
        return None
    return {
        "source_trader_wallet": wallet,
        "international_market_id": market_id,
        "outcome": activity.get("outcome") or "",
        "side": side,
        "quantity": quantity,
        "price": price,
        "source_timestamp": stamp,
        "transaction_hash": activity.get("transactionHash") or activity.get("transaction_hash") or "",
        "slug": activity.get("slug") or "",
        "event_slug": activity.get("eventSlug") or activity.get("event_slug") or "",
        "title": title,
    }


SPORTS_LEAGUES = {"nba", "nfl"}
_HTTP_HEADERS = {"User-Agent": "CopyTrader/paper"}


def _norm(value: str | None) -> str:
    return " ".join(str(value or "").split()).casefold()


def is_sports_trade(event: dict) -> bool:
    """True when an NBA/NFL token appears in the slug. Championship/totals included."""
    for value in (event.get("slug"), event.get("event_slug")):
        parts = re.split(r"[-_/]", (value or "").casefold())
        if any(part in SPORTS_LEAGUES for part in parts):
            return True
    return False


def is_copyable_sports_trade(event: dict) -> bool:
    """NBA/NFL full-game moneyline or spread — the same slice live copy will take."""
    slug = (event.get("slug") or "").casefold()
    parts = re.split(r"[-_/]", slug)
    if not any(part in SPORTS_LEAGUES for part in parts):
        return False
    if "total" in parts or "finals" in parts:
        return False
    return True


def trade_key(event: dict) -> tuple[str, str]:
    return (
        (event.get("international_market_id") or event.get("title") or "").strip(),
        (event.get("outcome") or "").strip(),
    )


def closed_unique_keys(events: list[dict]) -> list[tuple[str, str]]:
    """Unique markets that were bought and fully exited, newest close first."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for event in events:
        key = trade_key(event)
        if not key[0]:
            continue
        groups.setdefault(key, []).append(event)

    closed: list[tuple[datetime, tuple[str, str]]] = []
    for key, rows in groups.items():
        rows = sorted(rows, key=lambda item: item.get("source_timestamp") or datetime.min)
        net = 0.0
        buys = 0
        sells = 0
        last_close = None
        for event in rows:
            qty = float(event.get("quantity") or 0)
            if event.get("side") == "BUY":
                net += qty
                buys += 1
            else:
                net -= qty
                sells += 1
                last_close = event.get("source_timestamp")
        if buys and sells and net <= 1e-6 and last_close is not None:
            closed.append((last_close, key))
    closed.sort(key=lambda item: item[0], reverse=True)
    return [key for _, key in closed]


def select_closed_unique_events(events: list[dict], limit: int = 50) -> list[dict]:
    """Most recent `limit` unique fully closed markets, oldest-first for replay.

    Scale-ins collapse to the first buy plus the closing sell.
    """
    wanted = closed_unique_keys(events)[: max(1, min(int(limit), 50))]
    groups: dict[tuple[str, str], list[dict]] = {}
    for event in events:
        key = trade_key(event)
        if key in wanted:
            groups.setdefault(key, []).append(event)
    selected: list[dict] = []
    for key in reversed(wanted):
        rows = sorted(groups.get(key) or [], key=lambda item: item.get("source_timestamp") or datetime.min)
        first_buy = next((row for row in rows if row.get("side") == "BUY"), None)
        last_sell = next((row for row in reversed(rows) if row.get("side") == "SELL"), None)
        if first_buy is None or last_sell is None:
            continue
        selected.append(first_buy)
        selected.append(last_sell)
    selected.sort(key=lambda item: item.get("source_timestamp") or datetime.min)
    return selected


def unique_buy_keys(events: list[dict]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for event in events:
        if event.get("side") != "BUY":
            continue
        key = trade_key(event)
        if key[0]:
            keys.add(key)
    return keys


def _net_and_counts(rows: list[dict]) -> tuple[float, int, int]:
    net = 0.0
    buys = 0
    sells = 0
    for event in rows:
        qty = float(event.get("quantity") or 0)
        if event.get("side") == "BUY":
            net += qty
            buys += 1
        else:
            net -= qty
            sells += 1
    return net, buys, sells


def settle_resolved_opens(events: list[dict]) -> list[dict]:
    """Turn held-to-resolution sports lots into sells at 0 or 1 so backtest can close them."""
    from app.services.paper_marks import fetch_quotes

    groups: dict[tuple[str, str], list[dict]] = {}
    for event in events:
        key = trade_key(event)
        if not key[0]:
            continue
        groups.setdefault(key, []).append(event)

    pending_ids: list[str] = []
    pending: list[tuple[tuple[str, str], list[dict], float]] = []
    for key, rows in groups.items():
        ordered = sorted(rows, key=lambda item: item.get("source_timestamp") or datetime.min)
        net, buys, sells = _net_and_counts(ordered)
        if not buys or (sells and net <= 1e-6):
            continue
        cid = key[0]
        if not str(cid).startswith("0x") or net <= 1e-9:
            continue
        pending_ids.append(cid)
        pending.append((key, ordered, net))
    if not pending:
        return events

    quotes = fetch_quotes(pending_ids)
    extra: list[dict] = []
    for key, rows, net in pending:
        found = (quotes.get(key[0]) or {}).get(_norm(key[1]))
        if not found or not found.get("closed"):
            continue
        try:
            price = float(found["price"])
        except (TypeError, ValueError, KeyError):
            continue
        last = rows[-1]
        stamp = last.get("source_timestamp") or datetime.utcnow()
        extra.append(
            {
                **last,
                "side": "SELL",
                "quantity": net,
                "price": price,
                "source_timestamp": stamp,
                "transaction_hash": f"resolved:{key[0]}:{key[1]}",
            }
        )
    return events + extra


def _activity_rows(payload) -> tuple[list, dict]:
    if isinstance(payload, list):
        return payload, {}
    if isinstance(payload, dict):
        rows = payload.get("data") or payload.get("activities") or []
        pagination = payload.get("pagination") or {}
        return rows if isinstance(rows, list) else [], pagination if isinstance(pagination, dict) else {}
    return [], {}


def fetch_activity_page(
    wallet: str, cursor: str | None = None, limit: int = 500
) -> tuple[list, dict]:
    """One page of public Polymarket activity. Newest first."""
    params = {"user": wallet, "limit": max(1, min(int(limit), 500))}
    if cursor:
        params["cursor"] = cursor
    response = httpx.get(
        f"{DATA_API}/v2/activity",
        params=params,
        headers=_HTTP_HEADERS,
        timeout=10.0,
    )
    response.raise_for_status()
    return _activity_rows(response.json())


last_fetch_stats: dict = {}


def fetch_wallet_trades(wallet: str, limit: int = 50, sports_only: bool = True) -> list[dict]:
    """Page public activity until we have `limit` unique fully closed trades."""
    unique_limit = max(1, min(int(limit), 50))
    newest: list[dict] = []
    parsed = 0
    sports = 0
    pages = 0
    cursor = None
    has_more = True
    for _ in range(150):
        params = {"user": wallet, "limit": 500}
        if cursor:
            params["cursor"] = cursor
        response = httpx.get(
            f"{DATA_API}/v2/activity",
            params=params,
            headers=_HTTP_HEADERS,
            timeout=20.0,
        )
        response.raise_for_status()
        rows, pagination = _activity_rows(response.json())
        pages += 1
        for row in rows:
            if not isinstance(row, dict):
                continue
            event = parse_trade_activity(row, wallet)
            if not event:
                continue
            parsed += 1
            copyable = is_copyable_sports_trade(event)
            if copyable:
                sports += 1
            if sports_only and not copyable:
                continue
            newest.append(event)
        has_more = bool(pagination.get("has_more") and pagination.get("next_cursor"))
        if sports_only:
            newest = settle_resolved_opens(newest)
        closed_count = len(closed_unique_keys(newest))
        if closed_count >= unique_limit or not has_more:
            break
        cursor = pagination.get("next_cursor")
        if not cursor:
            break
    selected = select_closed_unique_events(newest, unique_limit)
    last_fetch_stats.clear()
    last_fetch_stats.update(
        {
            "pages": pages,
            "parsed": parsed,
            "sports_trades": sports,
            "closed_unique": len(closed_unique_keys(newest)),
        }
    )
    return selected
