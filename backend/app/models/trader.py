from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean, Index
from app.database import Base


class TrackedTrader(Base):
    __tablename__ = "tracked_traders"

    wallet_address = Column(String(255), primary_key=True)
    nickname = Column(String(255), nullable=True)
    platform = Column(String(50), default="polymarket_international")
    is_active = Column(Boolean, default=True)
    last_seen_event_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_tracked_traders_is_active", "is_active"),
        Index("ix_tracked_traders_last_seen", "last_seen_event_time"),
    )


class TraderCursor(Base):
    __tablename__ = "trader_cursors"

    wallet_address = Column(String(255), primary_key=True)
    last_processed_timestamp = Column(DateTime, nullable=True)
    cursor = Column(String(1024), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
