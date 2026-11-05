"""Readable names for Polymarket US sports slugs."""

import re

from sqlalchemy.orm import Session

from app.models.market import MarketMapping

NBA_TEAMS = {
    "atl": "Hawks",
    "bos": "Celtics",
    "bkn": "Nets",
    "cha": "Hornets",
    "chi": "Bulls",
    "cle": "Cavaliers",
    "dal": "Mavericks",
    "den": "Nuggets",
    "det": "Pistons",
    "gs": "Warriors",
    "hou": "Rockets",
    "ind": "Pacers",
    "lac": "Clippers",
    "lal": "Lakers",
    "mem": "Grizzlies",
    "mia": "Heat",
    "mil": "Bucks",
    "min": "Timberwolves",
    "no": "Pelicans",
    "ny": "Knicks",
    "okc": "Thunder",
    "orl": "Magic",
    "phi": "76ers",
    "phx": "Suns",
    "por": "Trail Blazers",
    "sac": "Kings",
    "sa": "Spurs",
    "tor": "Raptors",
    "uta": "Jazz",
    "was": "Wizards",
}

NFL_TEAMS = {
    "ari": "Cardinals",
    "atl": "Falcons",
    "bal": "Ravens",
    "buf": "Bills",
    "car": "Panthers",
    "chi": "Bears",
    "cin": "Bengals",
    "cle": "Browns",
    "dal": "Cowboys",
    "den": "Broncos",
    "det": "Lions",
    "gb": "Packers",
    "hou": "Texans",
    "ind": "Colts",
    "jax": "Jaguars",
    "kc": "Chiefs",
    "lac": "Chargers",
    "lar": "Rams",
    "lv": "Raiders",
    "mia": "Dolphins",
    "min": "Vikings",
    "ne": "Patriots",
    "no": "Saints",
    "nyg": "Giants",
    "nyj": "Jets",
    "phi": "Eagles",
    "pit": "Steelers",
    "sea": "Seahawks",
    "sf": "49ers",
    "tb": "Buccaneers",
    "ten": "Titans",
    "was": "Commanders",
}

SLUG = re.compile(
    r"^(?:aec|asc)-(?P<league>nba|nfl)-(?P<a>[a-z]{2,3})-(?P<b>[a-z]{2,3})"
    r"-(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?:-(?P<sign>pos|neg)-(?P<pts>\d+)pt(?P<frac>\d))?$",
    re.I,
)


def _team(league: str, code: str) -> str:
    key = (code or "").casefold()
    table = NFL_TEAMS if league.casefold() == "nfl" else NBA_TEAMS
    return table.get(key) or code.upper()


def from_sports_slug(slug: str | None) -> str | None:
    match = SLUG.match((slug or "").strip())
    if not match:
        return None
    league = match.group("league")
    away = _team(league, match.group("a"))
    home = _team(league, match.group("b"))
    if not match.group("sign"):
        return f"{away} vs {home}"
    points = int(match.group("pts"))
    frac = int(match.group("frac"))
    line = points + frac / 10
    shown = f"+{line:g}" if match.group("sign") == "pos" else f"-{line:g}"
    return f"{away} {shown} vs {home}"


def labels_for_slugs(db: Session, slugs: list[str]) -> dict[str, str]:
    unique = [slug for slug in dict.fromkeys(slugs) if slug]
    labels: dict[str, str] = {}
    if unique:
        rows = (
            db.query(MarketMapping)
            .filter(MarketMapping.us_market_id.in_(unique))
            .all()
        )
        for row in rows:
            name = (row.event_name or "").strip()
            if row.us_market_id and name and row.us_market_id not in labels:
                labels[row.us_market_id] = name
    for slug in unique:
        if slug in labels:
            continue
        parsed = from_sports_slug(slug)
        if parsed:
            labels[slug] = parsed
    return labels
