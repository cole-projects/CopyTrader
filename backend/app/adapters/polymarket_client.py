"""
Polymarket International API client for monitoring public wallet activity.
"""
import httpx
from typing import Optional, List, Dict, Any
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

POLYMARKET_API_BASE = "https://clob.polymarket.com"


class PolymarketClient:
    """Client for Polymarket International public API."""

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)

    async def get_wallet_trades(
        self,
        wallet_address: str,
        limit: int = 100,
        cursor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Fetch recent trades for a wallet address.

        Returns:
            {
                "trades": [
                    {
                        "id": "trade_id",
                        "market_id": "market_uuid",
                        "outcome_index": 0 or 1,
                        "side": "BUY" or "SELL",
                        "quantity": 10.5,
                        "price": 0.45,
                        "timestamp": "2024-10-30T12:34:56Z"
                    },
                    ...
                ],
                "next_cursor": "cursor_string_or_null"
            }
        """
        try:
            url = f"{POLYMARKET_API_BASE}/trades"
            params = {
                "address": wallet_address,
                "limit": limit,
            }

            if cursor:
                params["cursor"] = cursor

            response = self.client.get(url, params=params)
            response.raise_for_status()

            data = response.json()
            return {
                "trades": data.get("data", []),
                "next_cursor": data.get("cursor", None),
            }
        except Exception as e:
            logger.error(f"Error fetching trades for {wallet_address}: {e}")
            return {"trades": [], "next_cursor": None}

    async def get_market(self, market_id: str) -> Dict[str, Any]:
        """Fetch market details by ID."""
        try:
            url = f"{POLYMARKET_API_BASE}/markets/{market_id}"
            response = self.client.get(url)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching market {market_id}: {e}")
            return {}

    async def get_markets(self, outcome_type: str = "MULTI") -> List[Dict[str, Any]]:
        """Fetch all markets, optionally filtered by outcome type."""
        try:
            url = f"{POLYMARKET_API_BASE}/markets"
            params = {"outcome_type": outcome_type}
            response = self.client.get(url, params=params)
            response.raise_for_status()
            return response.json().get("data", [])
        except Exception as e:
            logger.error(f"Error fetching markets: {e}")
            return []

    def close(self):
        """Close the HTTP client."""
        self.client.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self.close()
