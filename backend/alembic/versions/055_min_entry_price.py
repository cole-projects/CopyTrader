"""Minimum entry price (cents) per book: skip his longshot buys. 0 = off.

Revision ID: 055
Revises: 054
"""
from alembic import op
import sqlalchemy as sa

revision = "055"
down_revision = "054"
branch_labels = None
depends_on = None

COLUMNS = (
    "min_entry_price_cents",
    "paper_min_entry_price_cents",
    "backtest_min_entry_price_cents",
)


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    for name in COLUMNS:
        if name not in columns:
            op.add_column(
                "strategy_settings",
                sa.Column(name, sa.Float(), nullable=True, server_default=sa.text("0")),
            )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    for name in COLUMNS:
        if name in columns:
            op.drop_column("strategy_settings", name)
