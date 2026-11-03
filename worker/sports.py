import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)

GAMMA_API = "https://gamma-api.polymarket.com"
US_GATEWAY = "https://gateway.polymarket.us"

# Leagues whose international and US game rules were compared side by side.
SUPPORTED_LEAGUES = {"nba", "nfl"}


@dataclass(frozen=True)
class GameBet:
    league: str
    kind: str  # "moneyline" or "spread"
    teams: tuple[str, str]
    start: datetime
    spread_team: str | None = None
    spread_line: float | None = None


def _norm(value) -> str:
    return " ".join(str(value or "").split()).casefold()


def _list(value) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def parse_time(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    if text.endswith("+00"):
        text += ":00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def league_of(slug: str | None) -> str | None:
    prefix = (slug or "").split("-", 1)[0].casefold()
    return prefix if prefix in SUPPORTED_LEAGUES else None


def parse_international_game(market: dict) -> GameBet | None:
    """A full-game moneyline or spread from international Polymarket. Anything else returns None."""
    league = league_of(market.get("slug"))
    if league is None:
        return None
    teams = [str(t).strip() for t in _list(market.get("outcomes"))]
    start = parse_time(market.get("gameStartTime"))
    if len(teams) != 2 or not all(teams) or _norm(teams[0]) == _norm(teams[1]) or start is None:
        return None
    kind = market.get("sportsMarketType")
    if kind == "moneyline":
        return GameBet(league, "moneyline", (teams[0], teams[1]), start)
    if kind == "spreads":
        try:
            line = float(market.get("line"))
        except (TypeError, ValueError):
            return None
        question = _norm(market.get("question"))
        if not question.startswith(f"spread: {_norm(teams[0])} ("):
            return None
        return GameBet(league, "spread", (teams[0], teams[1]), start, teams[0], line)
    return None


def team_names(side: dict) -> set[str]:
    team = side.get("team") or {}
    names = {_norm(team.get(k)) for k in ("safeName", "name", "alias")}
    names.discard("")
    return names


def side_for_team(market: dict, team: str) -> dict | None:
    wanted = _norm(team)
    sides = [s for s in market.get("marketSides") or [] if wanted in team_names(s)]
    return sides[0] if len(sides) == 1 else None


def is_full_game_winner(market: dict) -> bool:
    return (
        market.get("sportsMarketTypeV2") == "SPORTS_MARKET_TYPE_MONEYLINE"
        and str(market.get("sportsMarketType") or "").endswith("_team_full_game_winner")
    )


def is_full_game_spread(market: dict) -> bool:
    return (
        market.get("sportsMarketTypeV2") == "SPORTS_MARKET_TYPE_SPREAD"
        and str(market.get("sportsMarketType") or "").endswith("_team_full_game_spread")
    )


def same_game(bet: GameBet, event: dict) -> dict | None:
    """The US moneyline market when this US event is the same league, teams and start time."""
    if not str(event.get("slug") or "").startswith(f"{bet.league}-"):
        return None
    winners = [m for m in event.get("markets") or [] if is_full_game_winner(m)]
    if len(winners) != 1:
        return None
    winner = winners[0]
    if parse_time(winner.get("gameStartTime")) != bet.start:
        return None
    sides = winner.get("marketSides") or []
    if len(sides) != 2:
        return None
    a, b = side_for_team(winner, bet.teams[0]), side_for_team(winner, bet.teams[1])
    if a is None or b is None or a is b:
        return None
    return winner


def _line(side: dict) -> float | None:
    try:
        return float(str(side.get("description") or "").strip())
    except ValueError:
        return None


def pick_market(bet: GameBet, event: dict) -> dict | None:
    """The one US market in this game that settles the same way as the international bet."""
    if bet.kind == "moneyline":
        return same_game(bet, event)
    matches = []
    for market in event.get("markets") or []:
        if not is_full_game_spread(market) or len(market.get("marketSides") or []) != 2:
            continue
        side = side_for_team(market, bet.spread_team)
        if side is not None and _line(side) == bet.spread_line:
            matches.append(market)
    return matches[0] if len(matches) == 1 else None


def us_outcome(market: dict, team: str) -> str | None:
    """Buying a team's side on US: the long side is Yes, the other side is No."""
    side = side_for_team(market, team)
    if side is None:
        return None
    return "Yes" if side.get("long") is True else "No"


class SportsMatcher:
    """Finds the identical US game market for an international NBA or NFL moneyline or spread."""

    def __init__(self, client: httpx.Client):
        self.client = client
        self._intl: dict[str, dict | None] = {}
        self._events: dict[GameBet, str | None] = {}

    def handles(self, intl_slug: str | None) -> bool:
        return league_of(intl_slug) is not None

    def match(self, intl_market_id: str, intl_slug: str, intl_outcome: str) -> tuple[dict, str] | None:
        """Returns (US market, "Yes"/"No") or None when there is no identical US bet."""
        intl = self._international(intl_slug)
        if not intl or (intl.get("conditionId") or "").lower() != (intl_market_id or "").lower():
            return None
        bet = parse_international_game(intl)
        if bet is None:
            logger.info(f"{intl_slug} is not a full-game moneyline or spread; not copying")
            return None
        if _norm(intl_outcome) not in {_norm(t) for t in bet.teams}:
            return None

        event = self._us_event(bet)
        if event is None:
            logger.info(f"No US game with the same teams and start time as {intl_slug}")
            return None
        market = pick_market(bet, event)
        if market is None:
            logger.info(f"US game found for {intl_slug}, but not the same bet")
            return None
        outcome = us_outcome(market, intl_outcome)
        if outcome is None:
            return None
        return market, outcome

    def _international(self, slug: str) -> dict | None:
        if slug in self._intl:
            return self._intl[slug]
        try:
            response = self.client.get(f"{GAMMA_API}/markets", params={"slug": slug}, timeout=10.0)
            response.raise_for_status()
            rows = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(f"International market lookup failed: {exc}")
            return None
        market = rows[0] if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) else None
        self._intl[slug] = market
        return market

    def _us_event(self, bet: GameBet) -> dict | None:
        if bet not in self._events:
            self._events[bet] = self._find_event_slug(bet)
        slug = self._events[bet]
        if not slug:
            return None
        event = self._get_json(f"{US_GATEWAY}/v1/events/slug/{slug}")
        event = event.get("event", event) if isinstance(event, dict) else None
        return event if isinstance(event, dict) and same_game(bet, event) else None

    def _find_event_slug(self, bet: GameBet) -> str | None:
        payload = self._get_json(
            f"{US_GATEWAY}/v1/search", params={"query": f"{bet.teams[0]} {bet.teams[1]}", "limit": 20}
        )
        found = set()
        for event in (payload or {}).get("events") or []:
            if isinstance(event, dict) and same_game(bet, event):
                found.add(event.get("slug"))
        return found.pop() if len(found) == 1 else None

    def _get_json(self, url: str, params: dict | None = None):
        try:
            response = self.client.get(url, params=params, timeout=10.0)
        except httpx.HTTPError as exc:
            logger.warning(f"US lookup failed: {exc}")
            return None
        if response.status_code != 200:
            return None
        try:
            return response.json()
        except ValueError:
            return None
