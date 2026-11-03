"""Separate paper-trading size limits from live limits

Revision ID: 045
Revises: 044
"""
from alembic import op
import sqlalchemy as sa

revision = "045"
down_revision = "044"
branch_labels = None
depends_on = None

COLUMNS = (
    ("paper_fixed_stake_usd", sa.Float(), "5.0"),
    ("paper_max_open_exposure_usd", sa.Float(), "50.0"),
    ("paper_max_price_difference_cents", sa.Float(), "5.0"),
    ("paper_max_signal_age_seconds", sa.Integer(), "180"),
)


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("strategy_settings")}
    for name, col_type, default in COLUMNS:
        if name not in columns:
            op.add_column(
                "strategy_settings",
                sa.Column(name, col_type, nullable=True, server_default=sa.text(default)),
            )


def downgrade() -> None:
    for name, _, _ in COLUMNS:
        op.drop_column("strategy_settings", name)
