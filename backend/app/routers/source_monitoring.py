"""
Source wallet monitoring and trade detection.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import datetime
from uuid import uuid4
from typing import Optional
import logging

from app.database import get_db
from app.models.trader import TrackedTrader, TraderCursor
from app.models.signal import SourceTradeEvent
from app.adapters.polymarket_client import PolymarketClient
from app.services.adaptive import rates_for_wallet, seed_wallet_rates
from app.services.wallet_activity import normalize_wallet
from app.timefmt import iso_utc

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/source", tags=["source_monitoring"])


@router.post("/traders/add")
async def add_tracked_trader(
    wallet_address: str,
    nickname: Optional[str] = None,
    nba_win_rate: Optional[float] = None,
    nfl_win_rate: Optional[float] = None,
    db: Session = Depends(get_db),
):
    """Add a new trader to monitor and seed that wallet's NBA/NFL rates."""
    try:
        cleaned = normalize_wallet(wallet_address)
        if not cleaned:
            return {
                "status": "error",
                "message": "Enter a public wallet address that starts with 0x.",
            }
        try:
            rates = seed_wallet_rates(db, cleaned, nba_win_rate, nfl_win_rate)
        except ValueError as exc:
            return {"status": "error", "message": str(exc)}
        existing = db.query(TrackedTrader).filter_by(wallet_address=cleaned).first()
        if existing and existing.is_active:
            return {
                "status": "ok",
                "message": "Trader already tracked",
                "wallet": cleaned,
                "nba_win_rate": rates.get("nba"),
                "nfl_win_rate": rates.get("nfl"),
            }
        copy_sells = True
        if existing:
            copy_sells = existing.copy_sells is not False  # re-adding keeps the wallet's sell setting
            db.query(TraderCursor).filter_by(wallet_address=cleaned).delete()
            db.delete(existing)
            db.flush()

        trader = TrackedTrader(
            wallet_address=cleaned,
            nickname=nickname,
            platform="polymarket_international",
            is_active=True,
            copy_sells=copy_sells,
        )
        db.add(trader)

        cursor = TraderCursor(
            wallet_address=cleaned,
            last_processed_timestamp=None,
            cursor=None,
        )
        db.add(cursor)
        db.commit()

        logger.info(f"Added trader: {cleaned}")
        return {
            "status": "ok",
            "message": "Trader added and monitoring started",
            "wallet": cleaned,
            "nba_win_rate": rates.get("nba"),
            "nfl_win_rate": rates.get("nfl"),
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error adding trader: {e}")
        return {"status": "error", "message": str(e)}


@router.post("/traders/set")
async def set_tracked_trader(wallet_address: str, db: Session = Depends(get_db)):
    """Replace the live copy source with one wallet. Does not place an order."""
    cleaned = normalize_wallet(wallet_address)
    if not cleaned:
        return {
            "status": "error",
            "message": "Enter a public wallet address that starts with 0x.",
        }
    try:
        for trader in db.query(TrackedTrader).all():
            trader.is_active = False
        existing = db.query(TrackedTrader).filter_by(wallet_address=cleaned).first()
        if existing:
            existing.is_active = True
        else:
            db.add(
                TrackedTrader(
                    wallet_address=cleaned,
                    platform="polymarket_international",
                    is_active=True,
                )
            )
            db.add(TraderCursor(wallet_address=cleaned))
        db.commit()
        return {
            "status": "ok",
            "message": "Live copy wallet updated",
            "wallet": cleaned,
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error setting trader: {e}")
        return {"status": "error", "message": str(e)}


@router.get("/traders")
async def list_tracked_traders(
    active_only: bool = True,
    db: Session = Depends(get_db),
):
    """List all tracked traders."""
    query = db.query(TrackedTrader)
    if active_only:
        query = query.filter_by(is_active=True)

    traders = query.all()
    return {
        "count": len(traders),
        "traders": [
            {
                "wallet": t.wallet_address,
                "nickname": t.nickname,
                "is_active": t.is_active,
                "copy_sells": t.copy_sells is not False,
                "last_seen": iso_utc(t.last_seen_event_time),
                **{
                    "nba_win_rate": rates.get("nba"),
                    "nfl_win_rate": rates.get("nfl"),
                },
            }
            for t in traders
            for rates in [rates_for_wallet(db, t.wallet_address)]
        ],
    }


@router.post("/traders/{wallet_address}/copy-sells")
async def set_trader_copy_sells(wallet_address: str, enabled: bool, db: Session = Depends(get_db)):
    """Per-wallet sell handling. Off = hold this wallet's copies to settlement when he sells.

    Copying any sells also needs the global "Copy source exits" switch. Does not place an order.
    """
    cleaned = normalize_wallet(wallet_address)
    trader = db.query(TrackedTrader).filter_by(wallet_address=cleaned).first() if cleaned else None
    if trader is None:
        return {"status": "error", "message": "Wallet not found"}
    try:
        trader.copy_sells = bool(enabled)
        db.commit()
    except Exception as e:
        db.rollback()
        return {"status": "error", "message": str(e)}
    logger.info(f"copy_sells={trader.copy_sells} for {cleaned}")
    return {
        "status": "ok",
        "wallet": cleaned,
        "copy_sells": trader.copy_sells,
        "message": "His sells will be copied" if trader.copy_sells else "Held to the end of the game when he sells",
    }


@router.post("/traders/{wallet_address}/remove")
async def remove_tracked_trader(
    wallet_address: str,
    db: Session = Depends(get_db),
):
    """Stop monitoring a trader. Open positions copied from them stay open."""
    try:
        trader = db.query(TrackedTrader).filter_by(wallet_address=wallet_address).first()
        if not trader:
            return {"status": "error", "message": "Trader not found"}

        db.query(TraderCursor).filter_by(wallet_address=wallet_address).delete()
        db.delete(trader)
        db.commit()

        logger.info(f"Removed trader: {wallet_address}")
        return {"status": "ok", "message": "Wallet removed. It is no longer being watched."}
    except Exception as e:
        db.rollback()
        return {"status": "error", "message": str(e)}


@router.post("/detect-trades")
async def detect_new_trades(db: Session = Depends(get_db)):
    """
    Poll all tracked traders for new trades.
    This is called by the worker process.
    """
    client = PolymarketClient()
    detected_count = 0

    try:
        # Get all active traders
        traders = db.query(TrackedTrader).filter_by(is_active=True).all()

        for trader in traders:
            # Get cursor for this trader
            cursor_record = db.query(TraderCursor).filter_by(
                wallet_address=trader.wallet_address
            ).first()

            # Fetch new trades
            result = await client.get_wallet_trades(
                wallet_address=trader.wallet_address,
                limit=50,
                cursor=cursor_record.cursor if cursor_record else None,
            )

            trades = result.get("trades", [])
            next_cursor = result.get("next_cursor")

            # Process each trade
            for trade in trades:
                # Check if we already recorded this trade
                existing = db.query(SourceTradeEvent).filter_by(
                    source_trader_wallet=trader.wallet_address,
                    international_market_id=trade.get("market_id"),
                    source_timestamp=datetime.fromisoformat(trade.get("timestamp", "").replace("Z", "+00:00")),
                ).first()

                if existing:
                    continue

                # Create new source trade event
                event = SourceTradeEvent(
                    id=str(uuid4()),
                    source_trader_wallet=trader.wallet_address,
                    international_market_id=trade.get("market_id"),
                    outcome=f"outcome_{trade.get('outcome_index', 0)}",
                    side=trade.get("side", "BUY").upper(),
                    quantity=trade.get("quantity", 0),
                    price=trade.get("price", 0),
                    source_timestamp=datetime.fromisoformat(
                        trade.get("timestamp", "").replace("Z", "+00:00")
                    ),
                    first_detected_at=datetime.utcnow(),
                )
                db.add(event)
                detected_count += 1

                logger.info(
                    f"Detected trade from {trader.wallet_address}: "
                    f"{trade.get('side')} {trade.get('quantity')} @ {trade.get('price')}"
                )

            # Update cursor
            if cursor_record:
                cursor_record.cursor = next_cursor
                cursor_record.last_processed_timestamp = datetime.utcnow()
            else:
                cursor_record = TraderCursor(
                    wallet_address=trader.wallet_address,
                    cursor=next_cursor,
                    last_processed_timestamp=datetime.utcnow(),
                )
                db.add(cursor_record)

            # Update trader last seen
            if trades:
                trader.last_seen_event_time = datetime.utcnow()

            db.commit()

        return {
            "status": "ok",
            "traders_checked": len(traders),
            "new_trades_detected": detected_count,
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Error detecting trades: {e}")
        return {"status": "error", "message": str(e), "detected": 0}
    finally:
        client.close()


@router.get("/events")
async def get_source_events(
    wallet_address: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Get detected source trade events."""
    query = db.query(SourceTradeEvent)

    if wallet_address:
        query = query.filter_by(source_trader_wallet=wallet_address)

    events = query.order_by(SourceTradeEvent.source_timestamp.desc()).limit(limit).all()

    return {
        "count": len(events),
        "events": [
            {
                "id": e.id,
                "trader": e.source_trader_wallet,
                "market_id": e.international_market_id,
                "outcome": e.outcome,
                "side": e.side,
                "quantity": e.quantity,
                "price": e.price,
                "source_timestamp": iso_utc(e.source_timestamp),
                "detected_at": iso_utc(e.first_detected_at),
            }
            for e in events
        ],
    }
