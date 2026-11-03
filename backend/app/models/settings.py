from datetime import datetime
from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, Text
from app.database import Base


class StrategySettings(Base):
    __tablename__ = "strategy_settings"

    id = Column(String(36), primary_key=True, default="singleton")

    fixed_stake_usd = Column(Float, default=3.0)
    max_open_exposure_usd = Column(Float, default=15.0)
    max_price_difference_cents = Column(Float, default=2.0)
    max_signal_age_seconds = Column(Integer, default=120)

    paper_mode = Column(Boolean, default=True)
    live_trading_enabled = Column(Boolean, default=False)

    price_recovery_monitoring_enabled = Column(Boolean, default=True)
    copy_mode = Column(String(50), default="single_trader")
    copy_source_exits = Column(Boolean, default=True)
    automation_paused = Column(Boolean, default=True)

    active_trader_wallet = Column(String(255), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    notes = Column(Text, nullable=True)
