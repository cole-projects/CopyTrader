from datetime import datetime
from sqlalchemy import Boolean, Column, String, Float, DateTime, Integer, Text, Index
from app.database import Base


class OrderRequest(Base):
    __tablename__ = "order_requests"

    id = Column(String(255), primary_key=True)

    copy_opportunity_id = Column(String(255))
    us_market_id = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float)
    limit_price = Column(Float, nullable=True)
    budget_usd = Column(Float)

    status = Column(String(50), default="PENDING")
    exchange_order_id = Column(String(255), nullable=True)

    submitted_at = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_orders_copy_opp", "copy_opportunity_id"),
        Index("ix_orders_status", "status"),
    )


class Fill(Base):
    __tablename__ = "fills"

    id = Column(String(255), primary_key=True)

    order_request_id = Column(String(255))
    us_market_id = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float)
    fill_price = Column(Float)
    fill_amount_usd = Column(Float)

    is_partial = Column(String(10), default="no")
    filled_at = Column(DateTime)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_fills_order", "order_request_id"),
        Index("ix_fills_market", "us_market_id"),
    )


class Position(Base):
    __tablename__ = "positions"

    id = Column(String(255), primary_key=True)

    source_trader_wallet = Column(String(255))
    us_market_id = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity_held = Column(Float, default=0.0)
    entry_price = Column(Float)
    current_price = Column(Float, nullable=True)
    entry_cost_usd = Column(Float)
    current_value_usd = Column(Float, nullable=True)
    pnl_usd = Column(Float, nullable=True)
    # Polymarket's buy and sell commissions, and P&L already booked by partial sells.
    entry_fee_usd = Column(Float, nullable=True)
    exit_fee_usd = Column(Float, nullable=True)
    realized_pnl_usd = Column(Float, nullable=True)

    status = Column(String(50), default="OPEN")
    is_live = Column(Boolean, default=False, nullable=False, server_default="false")
    close_number = Column(Integer, nullable=True)

    opened_at = Column(DateTime)
    closed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_positions_trader", "source_trader_wallet"),
        Index("ix_positions_market", "us_market_id"),
        Index("ix_positions_status", "status"),
    )
