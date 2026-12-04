import calendar
import logging
import httpx
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from app.models.signal import SourceTradeEvent as SourceTradeEventModel
from app.models.trader import TraderCursor

logger = logging.getLogger(__name__)

# How far behind the newest trade seen to keep looking for late-indexed trades.
LOOKBACK_SECONDS = 120
MAX_PAGES = 5

POLYMARKET_DATA_API = "https://data-api.polymarket.com"


class SourceTradeMonitor:
    def __init__(self, db: Session):
        self.db = db
        self.client = httpx.Client()
        self.api_base = POLYMARKET_DATA_API

    def monitor_wallet(self, wallet_address: str, limit: int = 500) -> list[dict]:
        """
        Poll wallet activity from Polymarket Data API.
        Returns list of new trade events detected since last cursor.

        Re-reads the last LOOKBACK_SECONDS before the watermark: Polymarket can index a trade a few
        seconds after a newer one, and those used to be skipped for good. Events are stored by id,
        so a trade seen twice is only reported once. Pages through bursts larger than one page.
        """
        watermark = self._get_watermark(wallet_address)

        try:
            params = {
                "user": wallet_address,
                "limit": limit,
            }
            if watermark is not None:
                params["start"] = max(0, calendar.timegm(watermark.timetuple()) - LOOKBACK_SECONDS)

            logger.info(
                f"Polling {wallet_address} "
                f"({'since ' + watermark.isoformat(timespec='seconds') if watermark else 'setting start point'})"
            )

            response = self.client.get(
                f"{self.api_base}/v2/activity",
                params=params,
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
            activities = list(data.get("data", []))
            pages = 1
            while (
                watermark is not None
                and pages < MAX_PAGES
                and (data.get("pagination") or {}).get("has_more")
                and (data.get("pagination") or {}).get("next_cursor")
            ):
                response = self.client.get(
                    f"{self.api_base}/v2/activity",
                    params={**params, "cursor": data["pagination"]["next_cursor"]},
                    timeout=10.0,
                )
                response.raise_for_status()
                data = response.json()
                activities.extend(data.get("data", []))
                pages += 1

            # The feed is newest-first. The first poll only records where we started
            # so existing history is not treated as new trades.
            if watermark is None:
                newest = self._newest_timestamp(activities)
                self._save_watermark(wallet_address, newest or datetime.utcnow())
                logger.info(
                    f"Start point set for {wallet_address}. "
                    f"Existing trades ignored. Only later trades will be reported."
                )
                return []

            events = []
            newest_seen = watermark
            oldest_allowed = watermark - timedelta(seconds=LOOKBACK_SECONDS)
            # Oldest first, so trades are acted on in the order he made them.
            for activity in sorted(activities, key=lambda a: a.get("timestamp") or 0):
                if activity.get("type") != "TRADE":
                    continue
                event = self._parse_trade_activity(activity, wallet_address)
                if not event or event["source_timestamp"] < oldest_allowed:
                    continue
                if event["source_timestamp"] > newest_seen:
                    newest_seen = event["source_timestamp"]
                if self._persist_event(event):
                    events.append(event)

            if newest_seen > watermark:
                self._save_watermark(wallet_address, newest_seen)

            if events:
                logger.info(f"Detected {len(events)} new trade(s) from {wallet_address}")
            else:
                logger.info(f"No new trades from {wallet_address}")
            return events

        except httpx.HTTPError as e:
            logger.error(f"API error polling {wallet_address}: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error in monitor_wallet: {e}")
            return []

    def ingest_stream_rows(self, rows: list[dict], wallet_address: str) -> list[dict]:
        """Trades from the real-time stream, stored with the same id as the poller would use.

        Returns only trades not already stored, so whichever path sees a trade first acts on it and
        the other ignores it. The watermark is left to the poller.
        """
        events = []
        for row in sorted(rows, key=lambda r: r.get("timestamp") or 0):
            if row.get("type") != "TRADE" or not row.get("transaction_hash"):
                continue
            event = self._parse_trade_activity(row, wallet_address)
            if event is None:
                continue
            if row.get("detected_at"):
                event["detected_at"] = row["detected_at"]
            if self._persist_event(event):
                events.append(event)
        return events

    def _parse_trade_activity(self, activity: dict, wallet_address: str) -> dict | None:
        """Parse raw Polymarket activity into trade event."""
        try:
            return {
                "source_trader_wallet": wallet_address,
                "international_market_id": activity.get("condition_id"),
                "outcome": activity.get("outcome"),
                "side": activity.get("side"),  # BUY or SELL
                "quantity": float(activity.get("size", 0)),
                "price": float(activity.get("price", 0)),
                "source_timestamp": datetime.utcfromtimestamp(activity.get("timestamp", 0)),
                "transaction_hash": activity.get("transaction_hash"),
                "slug": activity.get("slug"),
                "title": activity.get("title"),
                "detected_at": datetime.utcnow(),
            }
        except (KeyError, ValueError, TypeError) as e:
            logger.warning(f"Failed to parse activity record: {e}")
            return None

    def _persist_event(self, event: dict) -> bool:
        """Store source trade event in database."""
        try:
            # Create a unique ID based on transaction hash and wallet
            unique_id = f"{event['transaction_hash']}_{event['source_trader_wallet']}"

            # Check if this event already exists (idempotency)
            existing = self.db.query(SourceTradeEventModel).filter_by(id=unique_id).first()
            if existing:
                return False

            db_event = SourceTradeEventModel()
            db_event.id = unique_id
            db_event.source_trader_wallet = event["source_trader_wallet"]
            db_event.international_market_id = event["international_market_id"]
            db_event.outcome = event["outcome"]
            db_event.side = event["side"]
            db_event.quantity = event["quantity"]
            db_event.price = event["price"]
            db_event.source_timestamp = event["source_timestamp"]

            self.db.add(db_event)
            self.db.commit()
            logger.debug(f"Persisted event {unique_id}")
            return True
        except Exception as e:
            logger.warning(f"Failed to persist event: {e}")
            self.db.rollback()
            return False

    def _newest_timestamp(self, activities: list) -> datetime | None:
        stamps = [
            datetime.utcfromtimestamp(item["timestamp"])
            for item in activities
            if isinstance(item.get("timestamp"), (int, float))
        ]
        return max(stamps) if stamps else None

    def _get_watermark(self, wallet_address: str) -> datetime | None:
        """Last trade time already seen for this wallet."""
        try:
            cursor_record = self.db.query(TraderCursor).filter_by(
                wallet_address=wallet_address
            ).first()
            return cursor_record.last_processed_timestamp if cursor_record else None
        except Exception as e:
            logger.warning(f"Failed to retrieve cursor: {e}")
            self.db.rollback()
            return None

    def _save_watermark(self, wallet_address: str, seen_at: datetime) -> None:
        """Remember the newest trade time so the next poll skips older activity."""
        try:
            cursor_record = self.db.query(TraderCursor).filter_by(
                wallet_address=wallet_address
            ).first()

            if cursor_record:
                cursor_record.last_processed_timestamp = seen_at
            else:
                cursor_record = TraderCursor(
                    wallet_address=wallet_address,
                    last_processed_timestamp=seen_at,
                )
                self.db.add(cursor_record)

            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to save cursor: {e}")
            self.db.rollback()

    def close(self) -> None:
        """Clean up HTTP client."""
        self.client.close()
