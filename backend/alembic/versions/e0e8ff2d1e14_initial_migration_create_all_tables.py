"""Initial migration: create all tables

Revision ID: e0e8ff2d1e14
Revises: 
Create Date: 2026-10-30 02:56:05.458452

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e0e8ff2d1e14'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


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


def _core_tables():
    from app.database import Base
    from app.models import latency, market, order, settings, signal, trader  # noqa: F401

    return [Base.metadata.tables[name] for name in CORE_TABLES]


def upgrade() -> None:
    from app.database import Base

    Base.metadata.create_all(bind=op.get_bind(), tables=_core_tables(), checkfirst=True)


def downgrade() -> None:
    from app.database import Base

    Base.metadata.drop_all(bind=op.get_bind(), tables=_core_tables(), checkfirst=True)
