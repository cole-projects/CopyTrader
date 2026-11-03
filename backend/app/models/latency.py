from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime, Integer, Text, Index
from app.database import Base


class LatencyRecord(Base):
    __tablename__ = "latency_records"

    id = Column(String(255), primary_key=True)

    copy_opportunity_id = Column(String(255))
    source_trader_wallet = Column(String(255))
    us_market_id = Column(String(255))
    outcome = Column(String(255))

    source_trade_timestamp = Column(DateTime)
    first_detected_at = Column(DateTime)
    matched_at = Column(DateTime, nullable=True)
    decision_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    first_fill_at = Column(DateTime, nullable=True)
    fully_filled_at = Column(DateTime, nullable=True)

    detection_to_first_fill_ms = Column(Integer, nullable=True)
    detection_to_full_fill_ms = Column(Integer, nullable=True)

    status = Column(String(50))
    reason_code = Column(String(50), nullable=True)

    source_price = Column(Float)
    best_observed_executable_price = Column(Float, nullable=True)
    actual_fill_price = Column(Float, nullable=True)

    is_paper_trade = Column(String(10), default="no")
    is_live_fill = Column(String(10), default="no")

    config_snapshot = Column(Text, nullable=True)
    diagnostic_log = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_latency_trader", "source_trader_wallet"),
        Index("ix_latency_market", "us_market_id"),
        Index("ix_latency_status", "status"),
        Index("ix_latency_is_live", "is_live_fill"),
        Index("ix_latency_created", "created_at"),
    )
