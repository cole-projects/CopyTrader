from datetime import datetime
from sqlalchemy import Column, DateTime, Float, String
from app.database import Base


class ClosingPrice(Base):
    """Polymarket (international) price of one outcome at game start. Only saved once the game has
    started, so a saved row never changes; the trader report reads these instead of re-fetching."""

    __tablename__ = "closing_prices"

    condition_id = Column(String(255), primary_key=True)
    outcome = Column(String(255), primary_key=True)
    token_id = Column(String(255), nullable=True)
    game_start = Column(DateTime, nullable=True)
    close_price = Column(Float, nullable=True)  # None: no price history before start (reported as skipped)
    fetched_at = Column(DateTime, default=datetime.utcnow)
