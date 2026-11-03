import logging
from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session
from app.models.market import MarketMapping
from sports import SportsMatcher, us_outcome

logger = logging.getLogger(__name__)

US_GATEWAY = "https://gateway.polymarket.us"


def normalize_text(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def identity_text(market: dict) -> str:
    question = (market.get("question") or "").strip()
    if question:
        return question
    return (market.get("title") or "").strip()


def exact_identity_slugs(markets: list[dict], title: str) -> list[str]:
    """Slugs whose US question equals the international title. Similar titles are dropped."""
    wanted = normalize_text(title)
    if not wanted:
        return []
    slugs = []
    for market in markets:
        if normalize_text(identity_text(market)) != wanted:
            continue
        slug = (market.get("slug") or "").strip()
        if slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def choose_exact_slug(slugs: list[str]) -> str | None:
    if len(slugs) != 1:
        return None
    return slugs[0]


def iter_search_markets(payload: dict) -> list[dict]:
    markets = []
    if not isinstance(payload, dict):
        return markets
    for event in payload.get("events") or []:
        if not isinstance(event, dict):
            continue
        for market in event.get("markets") or []:
            if isinstance(market, dict):
                markets.append(market)
    for market in payload.get("markets") or []:
        if isinstance(market, dict):
            markets.append(market)
    return markets


def _amount(value) -> float | None:
    if isinstance(value, dict) and value.get("value") not in (None, ""):
        try:
            return float(value["value"])
        except (TypeError, ValueError):
            return None
    return None


def is_tradable(market: dict) -> bool:
    if market.get("closed") is True or market.get("archived") is True or market.get("active") is False:
        return False
    status = market.get("status") or ""
    if status and status not in {"MARKET_STATUS_OPEN", "OPEN"}:
        return False
    if not status and market.get("active") is not True:
        return False
    return True


@dataclass
class VerifiedMarket:
    us_market_id: str
    question: str
    tick_size: float
    minimum_qty: float | None
    best_bid: float | None
    best_ask: float | None
    outcome: str | None = None  # "Yes"/"No" on US when the source bet names a team


class MarketCatalog:
    """Fetches and caches market metadata from both Polymarket venues."""

    def __init__(self, db: Session):
        self.db = db
        self.client = httpx.Client()
        self.gamma_api = "https://gamma-api.polymarket.com"
        self.us_api = US_GATEWAY

    def sync_international_markets(self, limit: int = 100) -> list[dict]:
        """
        Fetch market metadata from international Polymarket.
        Returns list of {id, slug, title, outcomes, end_date_iso, ...}
        """
        try:
            logger.info("Syncing international markets...")

            markets = []
            offset = 0

            while True:
                response = self.client.get(
                    f"{self.gamma_api}/markets",
                    params={"limit": limit, "offset": offset},
                    timeout=10.0,
                )
                response.raise_for_status()
                data = response.json()

                batch = data.get("data", [])
                if not batch:
                    break

                for market in batch:
                    markets.append(
                        {
                            "id": market.get("id"),
                            "slug": market.get("slug"),
                            "title": market.get("title"),
                            "outcomes": market.get("outcomes", []),
                            "end_date_iso": market.get("endDateIso"),
                            "settlement_source": market.get("settlementSource"),
                            "platform": "international",
                        }
                    )

                offset += limit

            logger.info(f"Fetched {len(markets)} international markets")
            return markets

        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch international markets: {e}")
            return []

    def sync_us_markets(self, limit: int = 100) -> list[dict]:
        """
        Fetch market metadata from Polymarket US.
        Returns list of {slug, title, outcomes, ...}
        """
        try:
            logger.info("Syncing Polymarket US markets...")

            markets = []
            offset = 0

            while True:
                response = self.client.get(
                    f"{self.us_api}/markets",
                    params={"limit": limit, "offset": offset},
                    timeout=10.0,
                )
                response.raise_for_status()
                data = response.json()

                batch = data.get("data", [])
                if not batch:
                    break

                for market in batch:
                    markets.append(
                        {
                            "slug": market.get("slug"),
                            "title": market.get("title"),
                            "outcomes": market.get("outcomes", []),
                            "end_date": market.get("endDate"),
                            "min_price_tick": market.get("orderPriceMinTickSize"),
                            "min_qty": market.get("minimumTradeQty"),
                            "platform": "us",
                        }
                    )

                offset += limit

            logger.info(f"Fetched {len(markets)} US markets")
            return markets

        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch US markets: {e}")
            return []


class MarketMatcher:
    """Matches international markets to US equivalents."""

    def __init__(self, db: Session):
        self.db = db
        self.catalog = MarketCatalog(db)
        self.sports = SportsMatcher(self.catalog.client)

    def verify_and_map(
        self,
        intl_market_id: str,
        intl_title: str,
        intl_outcome: str,
        intl_slug: str | None = None,
    ) -> VerifiedMarket | None:
        """
        Return a US market only when its question is the same contract.
        A similar title or a search hit that is not unique is not a match.
        """
        if not intl_market_id:
            return None

        if self.sports.handles(intl_slug):
            return self._match_game(intl_market_id, intl_slug, intl_outcome)

        existing = self.db.query(MarketMapping).filter_by(
            international_market_id=intl_market_id,
            is_verified=True,
        ).first()
        if existing and existing.us_market_id:
            market = self._fetch_slug(existing.us_market_id)
            expected = existing.event_name or ""
            if market and is_tradable(market) and normalize_text(identity_text(market)) == normalize_text(expected):
                return self._to_verified(market)
            logger.info("Stored US mapping no longer matches that contract")
            return None

        title = (intl_title or "").strip()
        if not title or normalize_text(title) == "unknown":
            return None

        candidate = None
        if intl_slug:
            direct = self._fetch_slug(intl_slug)
            if (
                direct
                and is_tradable(direct)
                and normalize_text(identity_text(direct)) == normalize_text(title)
            ):
                candidate = direct

        if candidate is None:
            matches = self._search_exact(title)
            if len(matches) > 1:
                logger.info("More than one US market has this exact title; not copying")
                return None
            if matches:
                candidate = matches[0]

        if candidate is not None:
            self._save_candidate(intl_market_id, intl_outcome, candidate)
            logger.info(
                f"Same title on Polymarket US ({candidate.get('slug')}), but the settlement rules "
                f"have not been confirmed identical. Not copying until it is approved."
            )
        return None

    def _match_game(self, intl_market_id: str, intl_slug: str, intl_outcome: str) -> VerifiedMarket | None:
        found = self.sports.match(intl_market_id, intl_slug, intl_outcome)
        if found is None:
            return None
        listed, outcome = found
        market = self._fetch_slug(listed.get("slug"))
        if not market or not is_tradable(market) or us_outcome(market, intl_outcome) != outcome:
            return None
        verified = self._to_verified(market)
        verified.outcome = outcome
        return verified

    def _fetch_slug(self, slug: str) -> dict | None:
        cleaned = (slug or "").strip().strip("/")
        if not cleaned or "/" in cleaned or ".." in cleaned:
            return None
        try:
            response = self.catalog.client.get(
                f"{US_GATEWAY}/v1/market/slug/{cleaned}",
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            logger.warning(f"US market lookup failed: {exc}")
            return None
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            logger.info(f"US market lookup returned {response.status_code}")
            return None
        payload = response.json()
        market = payload.get("market") if isinstance(payload, dict) else None
        return market if isinstance(market, dict) else None

    def _search_exact(self, title: str) -> list[dict]:
        try:
            response = self.catalog.client.get(
                f"{US_GATEWAY}/v1/search",
                params={"query": title, "limit": 10},
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            logger.warning(f"US market search failed: {exc}")
            return []
        if response.status_code != 200:
            return []
        confirmed = []
        seen = set()
        for market in iter_search_markets(response.json()):
            if normalize_text(identity_text(market)) != normalize_text(title):
                continue
            slug = (market.get("slug") or "").strip()
            if not slug or slug in seen:
                continue
            full = self._fetch_slug(slug)
            if (
                not full
                or not is_tradable(full)
                or normalize_text(identity_text(full)) != normalize_text(title)
            ):
                continue
            seen.add(slug)
            confirmed.append(full)
        return confirmed

    def _save_candidate(self, intl_market_id: str, outcome: str, market: dict) -> None:
        existing = self.db.query(MarketMapping).filter_by(international_market_id=intl_market_id).first()
        if existing is not None:
            return
        record = MarketMapping()
        record.international_market_id = intl_market_id
        record.us_market_id = market.get("slug")
        record.event_name = identity_text(market)
        record.outcome = outcome
        record.is_verified = False
        record.verification_notes = "Same title only. Settlement rules not compared. Needs approval."
        self.db.add(record)
        self.db.commit()

    @staticmethod
    def _to_verified(market: dict) -> VerifiedMarket:
        tick = market.get("orderPriceMinTickSize")
        minimum = market.get("minimumTradeQty")
        return VerifiedMarket(
            us_market_id=market.get("slug") or "",
            question=identity_text(market),
            tick_size=float(tick) if tick else 0.01,
            minimum_qty=float(minimum) if minimum not in (None, "") else None,
            best_bid=_amount(market.get("bestBidQuote")),
            best_ask=_amount(market.get("bestAskQuote")),
        )

    def build_curated_mappings(
        self, manual_mappings: list[dict]
    ) -> None:
        """
        Store manually curated mappings.

        Example:
            [
                {
                    "international_market_id": "0xabc...",
                    "intl_title": "Will Trump win 2024?",
                    "outcome": "Yes",
                    "us_market_slug": "trump-2024-win",
                    "us_title": "Trump 2024 Presidential Election",
                }
            ]
        """
        for mapping in manual_mappings:
            record = MarketMapping()
            record.international_market_id = mapping["international_market_id"]
            record.us_market_id = mapping["us_market_slug"]
            record.event_name = mapping["us_title"]
            record.outcome = mapping["outcome"]
            record.is_verified = True
            record.verification_notes = "Manually curated"

            self.db.merge(record)
            self.db.commit()

            logger.info(
                f"Mapped {mapping['international_market_id']}/{mapping['outcome']} "
                f"→ {mapping['us_market_slug']}"
            )

    def auto_detect_mappings(
        self, intl_markets: list[dict], us_markets: list[dict]
    ) -> list[dict]:
        """
        Attempt to automatically match markets by title similarity.
        Returns list of candidate mappings (requires manual verification).

        Conservative approach: only suggest matches with high confidence.
        """
        candidates = []

        for intl in intl_markets:
            intl_title = intl.get("title", "").lower()
            intl_id = intl.get("id")
            intl_outcomes = intl.get("outcomes", [])

            for us in us_markets:
                us_title = us.get("title", "").lower()
                us_slug = us.get("slug")
                us_outcomes = us.get("outcomes", [])

                # Simple matching: exact title match or very similar
                if intl_title == us_title or self._titles_very_similar(
                    intl_title, us_title
                ):
                    # Only suggest if outcomes match exactly
                    if set(intl_outcomes) == set(us_outcomes):
                        candidates.append(
                            {
                                "international_market_id": intl_id,
                                "intl_title": intl.get("title"),
                                "outcomes": intl_outcomes,
                                "us_market_slug": us_slug,
                                "us_title": us.get("title"),
                                "confidence": "high",
                                "notes": "Title and outcomes match exactly",
                            }
                        )

        logger.info(f"Found {len(candidates)} candidate mappings")
        return candidates

    @staticmethod
    def _titles_very_similar(title1: str, title2: str) -> bool:
        """Check if two titles are very similar (for fuzzy matching)."""
        from difflib import SequenceMatcher

        ratio = SequenceMatcher(None, title1, title2).ratio()
        return ratio > 0.9

    def close(self) -> None:
        """Clean up HTTP client."""
        self.catalog.client.close()
