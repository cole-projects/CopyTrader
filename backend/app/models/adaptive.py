from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String

from app.database import Base


class AdaptiveSportModel(Base):
    """Running NBA/NFL win-rate prior per tracked wallet. Kelly reads `probability`."""

    __tablename__ = "adaptive_sport_models"

    source_wallet = Column(String(255), primary_key=True)
    sport = Column(String(8), primary_key=True)
    alpha = Column(Float, nullable=False)
    beta = Column(Float, nullable=False)
    probability = Column(Float, nullable=False)
    prior_games = Column(Integer, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AdaptiveFill(Base):
    """One Break the Bank sports fill, with the p that was in effect at fill time."""

    __tablename__ = "adaptive_fills"

    id = Column(String(255), primary_key=True)
    source_wallet = Column(String(255), nullable=False)
    sport = Column(String(8), nullable=False)
    game_key = Column(String(255), nullable=True)
    market_id = Column(String(255), nullable=True)
    slug = Column(String(512), nullable=True)
    outcome = Column(String(255), nullable=True)
    side = Column(String(10), nullable=False, default="BUY")
    quantity = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    estimated_probability = Column(Float, nullable=False)
    filled_at = Column(DateTime, nullable=False)
    observation_id = Column(String(255), nullable=True)
    settled_at = Column(DateTime, nullable=True)
    settled_result = Column(Float, nullable=True)
    transaction_hash = Column(String(255), nullable=True)

    __table_args__ = (
        Index("ix_adaptive_fills_wallet", "source_wallet"),
        Index("ix_adaptive_fills_sport", "sport"),
        Index("ix_adaptive_fills_observation", "observation_id"),
        Index("ix_adaptive_fills_market", "market_id"),
        Index("ix_adaptive_fills_settled", "settled_at"),
    )


class AdaptiveObservation(Base):
    """Same-game fills inside the window collapse to one model update."""

    __tablename__ = "adaptive_observations"

    id = Column(String(255), primary_key=True)
    sport = Column(String(8), nullable=False)
    game_key = Column(String(255), nullable=False)
    source_wallet = Column(String(255), nullable=False)
    estimated_probability = Column(Float, nullable=False)
    first_filled_at = Column(DateTime, nullable=False)
    last_filled_at = Column(DateTime, nullable=False)
    settled_at = Column(DateTime, nullable=True)
    outcome = Column(Float, nullable=True)
    applied = Column(Boolean, default=False, nullable=False)

    __table_args__ = (
        Index("ix_adaptive_obs_sport", "sport"),
        Index("ix_adaptive_obs_game", "game_key"),
        Index("ix_adaptive_obs_applied", "applied"),
    )


class AdaptiveSyncState(Base):
    """Independent of the copy-trade watermark so history can backfill."""

    __tablename__ = "adaptive_sync_state"

    source_wallet = Column(String(255), primary_key=True)
    head_timestamp = Column(DateTime, nullable=True)
    backfill_cursor = Column(String(1024), nullable=True)
    backfill_done = Column(Boolean, default=False, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
