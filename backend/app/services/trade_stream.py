"""Real-time trade feed from Polymarket's public stream (RTDS), filtered to the wallets we follow.

Read-only: it only listens. The data-API pollers stay on as the fallback, and both paths dedupe by
the same ids, so a trade seen on the stream and again by the poller is acted on once.

Polymarket calls this stream "not fully supported", and it has been seen to go quiet, so a watchdog
reconnects when the firehose has been silent for SILENCE_SECONDS.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from datetime import datetime
from typing import Callable, Iterable

logger = logging.getLogger(__name__)

URL = "wss://ws-live-data.polymarket.com"
SUBSCRIBE = {"action": "subscribe", "subscriptions": [{"topic": "activity", "type": "trades"}]}
SILENCE_SECONDS = 30
WALLET_REFRESH_SECONDS = 60
MAX_BACKOFF_SECONDS = 60


def to_row(payload: dict, received_at: datetime | None = None) -> dict | None:
    """One stream trade in the same snake_case shape as a data-API /v2/activity row."""
    if not isinstance(payload, dict):
        return None
    wallet = str(payload.get("proxyWallet") or "").lower()
    tx = payload.get("transactionHash")
    if not wallet or not tx or payload.get("conditionId") is None:
        return None
    try:
        price, size, ts = float(payload.get("price")), float(payload.get("size")), int(payload.get("timestamp"))
    except (TypeError, ValueError):
        return None
    return {
        "type": "TRADE",
        "proxy_wallet": wallet,
        "transaction_hash": tx,
        "condition_id": payload.get("conditionId"),
        "outcome": payload.get("outcome"),
        "side": (payload.get("side") or "").upper(),
        "price": price,
        "size": size,
        "timestamp": ts,
        "slug": payload.get("slug"),
        "title": payload.get("title"),
        "event_slug": payload.get("eventSlug"),
        "detected_at": received_at or datetime.utcnow(),
        "via": "stream",
    }


class TradeStream:
    """Background listener. `wallets` returns the wallets to keep; everything else is dropped."""

    def __init__(self, wallets: Callable[[], Iterable[str]], name: str = "trade-stream", url: str = URL,
                 silence_seconds: float = SILENCE_SECONDS, refresh_seconds: float = WALLET_REFRESH_SECONDS):
        self._wallets_fn = wallets
        self.name = name
        self.url = url
        self.silence_seconds = silence_seconds
        self.refresh_seconds = refresh_seconds
        self._watched: set[str] = set()
        self._watched_at = 0.0
        self._queue: deque[dict] = deque(maxlen=5000)
        self._ready = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.last_message_at = 0.0
        self.reconnects = 0
        self.kept = 0

    # ---- consumer side ----------------------------------------------------------------------
    def drain(self) -> list[dict]:
        with self._ready:
            rows = list(self._queue)
            self._queue.clear()
        return rows

    def wait(self, timeout: float) -> list[dict]:
        """Block up to `timeout` seconds for kept trades, then drain them."""
        with self._ready:
            if not self._queue:
                self._ready.wait(timeout=max(0.0, timeout))
        return self.drain()

    # ---- listener side ----------------------------------------------------------------------
    def refresh_wallets(self, force: bool = False) -> None:
        if not force and time.time() - self._watched_at < self.refresh_seconds:
            return
        try:
            self._watched = {str(w).lower() for w in self._wallets_fn() if w}
        except Exception:
            logger.warning("%s: could not refresh wallets", self.name, exc_info=True)
        self._watched_at = time.time()

    def handle_message(self, raw) -> dict | None:
        """Parse one frame; queue and return it when it is a trade by a watched wallet."""
        self.last_message_at = time.time()
        if not raw:
            return None
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(message, dict) or message.get("topic") != "activity":
            return None
        row = to_row(message.get("payload"))
        if row is None or row["proxy_wallet"] not in self._watched:
            return None
        with self._ready:
            self._queue.append(row)
            self._ready.notify_all()
        self.kept += 1
        return row

    def silent_too_long(self, now: float | None = None) -> bool:
        return (now or time.time()) - self.last_message_at > self.silence_seconds

    def start(self) -> "TradeStream":
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True, name=self.name)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        from websockets.sync.client import connect

        failures = 0
        while not self._stop.is_set():
            try:
                self.refresh_wallets(force=True)
                with connect(self.url, open_timeout=10, ping_interval=10, ping_timeout=10,
                             max_size=2 ** 22) as ws:
                    ws.send(json.dumps(SUBSCRIBE))
                    self.connected, self.last_message_at, failures = True, time.time(), 0
                    logger.info("%s connected (%d wallets)", self.name, len(self._watched))
                    while not self._stop.is_set():
                        self.refresh_wallets()
                        try:
                            raw = ws.recv(timeout=1.0)
                        except TimeoutError:
                            raw = None
                        if raw is not None:
                            self.handle_message(raw)
                        if self.silent_too_long():
                            logger.warning("%s silent for %ss; reconnecting", self.name, self.silence_seconds)
                            break
            except Exception as exc:
                failures += 1
                logger.warning("%s disconnected: %s", self.name, exc)
            self.connected = False
            self.reconnects += 1
            if self._stop.wait(min(MAX_BACKOFF_SECONDS, 2 ** min(failures, 6))):
                break
