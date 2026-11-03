from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime, Integer, Text, Index, ForeignKey
from app.database import Base


class SourceTradeEvent(Base):
    __tablename__ = "source_trade_events"

    id = Column(String(255), primary_key=True)

    source_trader_wallet = Column(String(255))
    international_market_id = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float)
    price = Column(Float)
    source_timestamp = Column(DateTime)
    first_detected_at = Column(DateTime, default=datetime.utcnow)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_source_events_trader", "source_trader_wallet"),
        Index("ix_source_events_market", "international_market_id"),
        Index("ix_source_events_source_ts", "source_timestamp"),
    )


class CopyOpportunity(Base):
    __tablename__ = "copy_opportunities"

    id = Column(String(255), primary_key=True)

    source_trade_event_id = Column(String(255), ForeignKey("source_trade_events.id"))
    international_market_id = Column(String(255))
    us_market_id = Column(String(255), nullable=True)
    outcome = Column(String(255))

    side = Column(String(10))
    source_price = Column(Float)
    max_executable_price = Column(Float, nullable=True)

    status = Column(String(50), default="DETECTED")
    reason_code = Column(String(50), nullable=True)

    matched_at = Column(DateTime, nullable=True)
    eligibility_checked_at = Column(DateTime, nullable=True)
    price_monitored_until = Column(DateTime, nullable=True)
    ready_to_submit_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    first_fill_at = Column(DateTime, nullable=True)
    fully_filled_at = Column(DateTime, nullable=True)

    order_request_id = Column(String(255), nullable=True)

    state_history = Column(Text, nullable=True)
    diagnostic_log = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_copy_opp_source_event", "source_trade_event_id"),
        Index("ix_copy_opp_status", "status"),
        Index("ix_copy_opp_created", "created_at"),
    )
