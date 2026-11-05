"""Polymarket US client. Balance reads do not trade. create_order sends a real order."""

import base64
import time

import httpx
from cryptography.hazmat.primitives.asymmetric import ed25519

API_BASE = "https://api.polymarket.us"


class PolymarketUSError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class PolymarketUSClient:
    def __init__(self, key_id: str, secret_key: str):
        self.key_id = key_id.strip()
        secret = base64.b64decode(secret_key.strip(), validate=True)
        self._private_key = ed25519.Ed25519PrivateKey.from_private_bytes(secret[:32])

    def _headers(self, method: str, path: str) -> dict[str, str]:
        timestamp = str(int(time.time() * 1000))
        message = f"{timestamp}{method}{path}".encode()
        signature = base64.b64encode(self._private_key.sign(message)).decode()
        return {
            "X-PM-Access-Key": self.key_id,
            "X-PM-Timestamp": timestamp,
            "X-PM-Signature": signature,
            "Accept": "application/json",
        }

    def get_balances(self) -> dict:
        path = "/v1/account/balances"
        response = httpx.get(
            f"{API_BASE}{path}",
            headers=self._headers("GET", path),
            timeout=20.0,
        )
        if response.status_code != 200:
            detail = response.text.strip() or "Polymarket US rejected the request"
            raise PolymarketUSError(detail[:300], response.status_code)
        return response.json()

    def get_positions(
        self,
        market_slug: str | None = None,
        cursor: str | None = None,
    ) -> dict:
        path = "/v1/portfolio/positions"
        params = {}
        if market_slug:
            params["market"] = market_slug
        if cursor:
            params["cursor"] = cursor
        response = httpx.get(
            f"{API_BASE}{path}",
            headers=self._headers("GET", path),
            params=params or None,
            timeout=20.0,
        )
        if response.status_code != 200:
            detail = response.text.strip() or "Polymarket US rejected the request"
            raise PolymarketUSError(detail[:300], response.status_code)
        return response.json()

    def get_activities(
        self,
        types: str | None = None,
        market_slug: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict:
        path = "/v1/portfolio/activities"
        params = {"limit": limit}
        if types:
            params["types"] = types
        if market_slug:
            params["marketSlug"] = market_slug
        if cursor:
            params["cursor"] = cursor
        response = httpx.get(
            f"{API_BASE}{path}",
            headers=self._headers("GET", path),
            params=params,
            timeout=20.0,
        )
        if response.status_code != 200:
            detail = response.text.strip() or "Polymarket US rejected the request"
            raise PolymarketUSError(detail[:300], response.status_code)
        return response.json()

    def close_position(self, market_slug: str) -> dict:
        """POST /v1/order/close-position. Sells every contract held in that market."""
        path = "/v1/order/close-position"
        headers = self._headers("POST", path)
        headers["Content-Type"] = "application/json"
        response = httpx.post(
            f"{API_BASE}{path}",
            headers=headers,
            json={
                "marketSlug": market_slug,
                "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_MANUAL",
                "synchronousExecution": True,
                "maxBlockTime": "8",
            },
            timeout=20.0,
        )
        if response.status_code != 200:
            detail = response.text.strip() or "Polymarket US rejected the close order"
            raise PolymarketUSError(detail[:300], response.status_code)
        return response.json()

    def create_order(self, order: dict) -> dict:
        """POST /v1/orders. Caller must already have confirmed live trading is armed."""
        path = "/v1/orders"
        headers = self._headers("POST", path)
        headers["Content-Type"] = "application/json"
        response = httpx.post(
            f"{API_BASE}{path}",
            headers=headers,
            json=order,
            timeout=20.0,
        )
        if response.status_code != 200:
            detail = response.text.strip() or "Polymarket US rejected the order"
            raise PolymarketUSError(detail[:300], response.status_code)
        return response.json()
