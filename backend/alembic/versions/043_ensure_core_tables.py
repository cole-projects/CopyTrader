"""Ensure core tables exist on databases created before the initial migration was filled in

Revision ID: 043
Revises: 042
"""
from alembic import op

revision = '043'
down_revision = '042'
branch_labels = None
depends_on = None

CORE_TABLES = [
    "copy_opportunities",
    "fills",
    "latency_records",
    "market_mappings",
    "order_requests",
    "positions",
    "source_trade_events",
    "strategy_settings",
    "tracked_traders",
    "trader_cursors",
]


def upgrade() -> None:
    from app.database import Base
    from app.models import latency, market, order, settings, signal, trader  # noqa: F401

    tables = [Base.metadata.tables[name] for name in CORE_TABLES]
    Base.metadata.create_all(bind=op.get_bind(), tables=tables, checkfirst=True)


def downgrade() -> None:
    pass
