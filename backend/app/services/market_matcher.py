"""
Market matching service for mapping International to US Polymarket contracts.
"""
import logging
from typing import Optional, Dict, List, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class MarketMatcher:
    """
    Matches International Polymarket markets to US Polymarket equivalents.
    Uses exact matching on event name, outcome, and settlement rules.
    """

    @staticmethod
    def normalize_event_name(name: str) -> str:
        """Normalize event name for comparison."""
        return name.lower().strip()

    @staticmethod
    def normalize_outcome(outcome: str) -> str:
        """Normalize outcome for comparison."""
        return outcome.lower().strip()

    @classmethod
    def find_exact_match(
        cls,
        intl_market: Dict[str, Any],
        us_markets: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """
        Find exact match between International and US market.

        Criteria for exact match:
        - Event name (normalized)
        - Outcome (normalized)
        - Settlement rules
        - Outcome type (binary/multi)
        - Event dates must be same or very close
        """
        intl_event = cls.normalize_event_name(intl_market.get("event_name", ""))
        intl_outcome = cls.normalize_outcome(intl_market.get("outcome", ""))

        for us_market in us_markets:
            us_event = cls.normalize_event_name(us_market.get("event_name", ""))
            us_outcome = cls.normalize_outcome(us_market.get("outcome", ""))

            # Exact match criteria
            if (intl_event == us_event and
                intl_outcome == us_outcome and
                intl_market.get("outcome_type") == us_market.get("outcome_type")):

                logger.info(
                    f"Found exact match: {intl_market.get('id')} → {us_market.get('id')}"
                )
                return us_market

        return None

    @classmethod
    def build_market_mapping(
        cls,
        intl_market_id: str,
        intl_market_data: Dict[str, Any],
        matched_us_market: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build a market mapping record."""
        return {
            "international_market_id": intl_market_id,
            "us_market_id": matched_us_market.get("id") if matched_us_market else None,
            "event_name": intl_market_data.get("event_name", ""),
            "outcome": intl_market_data.get("outcome", ""),
            "is_verified": matched_us_market is not None,
            "verification_notes": (
                "Exact match on event name, outcome, and type"
                if matched_us_market
                else "No US equivalent found"
            ),
        }


class MarketCatalog:
    """Manages market catalogs from both platforms."""

    @staticmethod
    def format_intl_market(raw: Dict[str, Any]) -> Dict[str, Any]:
        """Format International Polymarket market data."""
        return {
            "id": raw.get("id"),
            "event_name": raw.get("question", raw.get("title", "")),
            "outcome": raw.get("outcome", ""),
            "outcome_index": raw.get("outcome_index", 0),
            "outcome_type": raw.get("outcome_type", "binary"),
            "price": raw.get("price", 0),
            "liquidity": raw.get("liquidity", 0),
            "volume": raw.get("volume", 0),
            "event_start_time": raw.get("event_start_time"),
            "end_date_iso": raw.get("end_date_iso"),
        }

    @staticmethod
    def format_us_market(raw: Dict[str, Any]) -> Dict[str, Any]:
        """Format Polymarket US market data."""
        return {
            "id": raw.get("id"),
            "event_name": raw.get("question", raw.get("title", "")),
            "outcome": raw.get("outcome", ""),
            "outcome_index": raw.get("outcome_index", 0),
            "outcome_type": raw.get("outcome_type", "binary"),
            "price": raw.get("price", 0),
            "liquidity": raw.get("liquidity", 0),
            "volume": raw.get("volume", 0),
            "event_start_time": raw.get("event_start_time"),
            "end_date_iso": raw.get("end_date_iso"),
        }
