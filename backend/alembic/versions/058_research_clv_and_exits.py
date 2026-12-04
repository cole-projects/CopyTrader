"""Closing price and follow-his-sells result on research lots; per-trader sell copying for live.

Additive only: new nullable columns, plus tracked_traders.copy_sells defaulting to true (today's behaviour).

Revision ID: 058
Revises: 057
"""
from alembic import op
import sqlalchemy as sa

revision = "058"
down_revision = "057"
branch_labels = None
depends_on = None

RESEARCH_COLUMNS = (
    ("close_price", sa.Float()),
    ("source_sell_price", sa.Float()),
    ("source_sold_at", sa.DateTime()),
    ("follow_exit_price", sa.Float()),
    ("pnl_follow_sells_usd", sa.Float()),
)


def _columns(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    have = _columns("research_positions")
    for name, kind in RESEARCH_COLUMNS:
        if name not in have:
            op.add_column("research_positions", sa.Column(name, kind, nullable=True))
    if "copy_sells" not in _columns("tracked_traders"):
        op.add_column("tracked_traders",
                      sa.Column("copy_sells", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    if "copy_sells" in _columns("tracked_traders"):
        op.drop_column("tracked_traders", "copy_sells")
    have = _columns("research_positions")
    for name, _ in reversed(RESEARCH_COLUMNS):
        if name in have:
            op.drop_column("research_positions", name)
