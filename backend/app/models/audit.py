"""Audit trail tables: every copy decision, exchange reconciliation, and the research paper book.

None of these tables is read by the live order path. They record what happened; they never decide it.
"""

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, Text

from app.database import Base


class SignalDecision(Base):
    """One row per detected source trade: what the live bot did with it and why."""

    __tablename__ = "signal_decisions"

    id = Column(String(255), primary_key=True)  # source event id (tx hash + wallet)
    source_wallet = Column(String(255))
    transaction_hash = Column(String(255), nullable=True)
    condition_id = Column(String(255), nullable=True)
    slug = Column(String(255), nullable=True)
    event_slug = Column(String(255), nullable=True)
    title = Column(Text, nullable=True)
    sport = Column(String(16), nullable=True)  # nba / nfl / other
    market_type = Column(String(16), nullable=True)  # moneyline / spread / total / other
    outcome = Column(String(255), nullable=True)
    side = Column(String(10), nullable=True)
    source_price = Column(Float, nullable=True)
    source_quantity = Column(Float, nullable=True)
    source_timestamp = Column(DateTime, nullable=True)
    detected_at = Column(DateTime, nullable=True)
    us_market_id = Column(String(255), nullable=True)
    us_quote = Column(Float, nullable=True)  # executable US price seen when deciding
    stake_usd = Column(Float, nullable=True)
    exposure_at_detection = Column(Float, nullable=True)
    # EXECUTED / SKIPPED / WAITING / EXPIRED / FAILED / SOURCE_EXIT
    decision = Column(String(32))
    reason_code = Column(String(64), nullable=True)
    details = Column(Text, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    filled_at = Column(DateTime, nullable=True)
    fill_price = Column(Float, nullable=True)
    position_id = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_signal_decisions_wallet_time", "source_wallet", "source_timestamp"),
        Index("ix_signal_decisions_decision", "decision"),
    )


class PnlReconciliation(Base):
    """Exchange-confirmed result for one live position. Positions are never rewritten; this sits beside them."""

    __tablename__ = "pnl_reconciliations"

    position_id = Column(String(255), primary_key=True)
    us_market_id = Column(String(255))
    status = Column(String(32))  # MATCHED / CORRECTED / PENDING / NO_EXCHANGE_RECORD
    issues = Column(Text, nullable=True)  # comma-separated codes
    recorded_qty = Column(Float, nullable=True)
    exchange_qty = Column(Float, nullable=True)
    recorded_cost = Column(Float, nullable=True)
    exchange_cost = Column(Float, nullable=True)  # shares x price, before fees
    entry_fee = Column(Float, nullable=True)
    exit_fee = Column(Float, nullable=True)
    recorded_exit_price = Column(Float, nullable=True)
    exchange_exit_price = Column(Float, nullable=True)
    exit_kind = Column(String(16), nullable=True)  # SETTLED / SOLD / OPEN
    recorded_pnl = Column(Float, nullable=True)
    exchange_pnl = Column(Float, nullable=True)
    difference = Column(Float, nullable=True)
    checked_at = Column(DateTime, default=datetime.utcnow)


class ResearchTrader(Base):
    """A wallet tracked on the research paper book only. Never copied with real money."""

    __tablename__ = "research_traders"

    wallet = Column(String(255), primary_key=True)
    nickname = Column(String(255))
    is_benchmark = Column(Boolean, default=False)
    active = Column(Boolean, default=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    watermark = Column(Integer, nullable=True)  # newest source timestamp (unix) already processed


class ResearchSignal(Base):
    """Every NBA/NFL trade a research wallet made, and what the paper rules decided."""

    __tablename__ = "research_signals"

    id = Column(String(255), primary_key=True)  # wallet|tx|condition|outcome|side|size
    wallet = Column(String(255))
    condition_id = Column(String(255))
    slug = Column(String(255), nullable=True)
    sport = Column(String(16), nullable=True)
    market_type = Column(String(16), nullable=True)
    outcome = Column(String(255), nullable=True)
    side = Column(String(10))
    source_price = Column(Float, nullable=True)
    source_quantity = Column(Float, nullable=True)
    source_timestamp = Column(DateTime, nullable=True)
    detected_at = Column(DateTime, nullable=True)
    us_market_id = Column(String(255), nullable=True)
    us_quote = Column(Float, nullable=True)
    decision = Column(String(32))  # PAPER_FILLED / SKIPPED / EXIT / IGNORED_REPEAT
    reason_code = Column(String(64), nullable=True)

    __table_args__ = (Index("ix_research_signals_wallet_time", "wallet", "source_timestamp"),)


class ResearchPosition(Base):
    """Simulated $3 copy on the research book. Labeled paper everywhere it is shown."""

    __tablename__ = "research_positions"

    id = Column(String(255), primary_key=True)
    wallet = Column(String(255))
    condition_id = Column(String(255))
    outcome = Column(String(255))
    us_market_id = Column(String(255))
    us_outcome = Column(String(16))
    sport = Column(String(16))
    market_type = Column(String(16))
    stake_usd = Column(Float)
    shares = Column(Float)
    source_price = Column(Float)
    entry_price = Column(Float)  # US ask we would have paid
    entry_fee = Column(Float)
    exit_price = Column(Float, nullable=True)
    exit_fee = Column(Float, nullable=True)
    exit_kind = Column(String(16), nullable=True)  # SOURCE_SELL / SETTLED
    pnl_usd = Column(Float, nullable=True)
    status = Column(String(16), default="OPEN")
    opened_at = Column(DateTime)
    closed_at = Column(DateTime, nullable=True)
    game_start = Column(DateTime, nullable=True)
    close_price = Column(Float, nullable=True)  # international price at game start (the closing line)
    source_sell_price = Column(Float, nullable=True)  # his price when he sold before settlement
    source_sold_at = Column(DateTime, nullable=True)
    follow_exit_price = Column(Float, nullable=True)  # US bid we would have sold at had we followed him
    pnl_follow_sells_usd = Column(Float, nullable=True)  # result had we followed his sells

    __table_args__ = (Index("ix_research_positions_wallet", "wallet", "status"),)
