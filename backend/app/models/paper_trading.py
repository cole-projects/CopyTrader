from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime, Integer, Text, Index
from app.database import Base


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    id = Column(String(255), primary_key=True)

    test_wallet = Column(String(255), nullable=True)
    market = Column(String(255))
    condition_id = Column(String(255), nullable=True)
    slug = Column(String(255), nullable=True)
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float, default=0.0)
    entry_price = Column(Float)
    current_price = Column(Float, nullable=True)
    entry_cost = Column(Float)
    current_value = Column(Float, nullable=True)
    unrealized_pnl = Column(Float, nullable=True)

    status = Column(String(50), default="OPEN")
    close_number = Column(Integer, nullable=True)

    opened_at = Column(DateTime)
    closed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_paper_positions_wallet", "test_wallet"),
        Index("ix_paper_positions_market", "market"),
        Index("ix_paper_positions_status", "status"),
    )


class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id = Column(String(255), primary_key=True)

    test_wallet = Column(String(255), nullable=True)
    market = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float)
    limit_price = Column(Float, nullable=True)
    budget_usd = Column(Float)

    status = Column(String(50), default="PENDING")

    submitted_at = Column(DateTime, nullable=True)
    filled_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_paper_orders_wallet", "test_wallet"),
        Index("ix_paper_orders_status", "status"),
    )


class PaperFill(Base):
    __tablename__ = "paper_fills"

    id = Column(String(255), primary_key=True)

    order_id = Column(String(255))
    market = Column(String(255))
    outcome = Column(String(255))

    side = Column(String(10))
    quantity = Column(Float)
    fill_price = Column(Float)
    fill_amount = Column(Float)

    filled_at = Column(DateTime)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_paper_fills_order", "order_id"),
        Index("ix_paper_fills_market", "market"),
    )


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id = Column(String(255), primary_key=True, default="singleton")

    test_wallet = Column(String(255), nullable=True)
    initial_balance = Column(Float, default=10000.0)
    current_balance = Column(Float, default=10000.0)

    total_trades = Column(Integer, default=0)
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
