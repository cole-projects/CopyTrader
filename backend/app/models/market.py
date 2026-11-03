from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean, Index
from app.database import Base


class MarketMapping(Base):
    __tablename__ = "market_mappings"

    international_market_id = Column(String(255), primary_key=True)
    us_market_id = Column(String(255), nullable=True)

    event_name = Column(String(500))
    outcome = Column(String(255))

    is_verified = Column(Boolean, default=False)
    verification_notes = Column(String(1000), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_market_mappings_verified", "is_verified"),
        Index("ix_market_mappings_us_market", "us_market_id"),
    )
