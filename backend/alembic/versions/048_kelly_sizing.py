"""Kelly sizing knobs on strategy settings.

Revision ID: 048
Revises: 047
"""
from alembic import op
import sqlalchemy as sa

revision = "048"
down_revision = "047"
branch_labels = None
depends_on = None

COLUMNS = (
    ("sizing_mode", sa.String(32), "'kelly'"),
    ("kelly_fraction", sa.Float(), "0.25"),
    ("kelly_bankroll_usd", sa.Float(), "15.0"),
    ("kelly_probability_source", sa.String(32), "'manual'"),
    ("kelly_probability", sa.Float(), "0.54"),
    ("kelly_edge", sa.Float(), "0.30"),
    ("kelly_one_bet_per_game", sa.Boolean(), "true"),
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
    for name, _, _ in reversed(COLUMNS):
        op.drop_column("strategy_settings", name)
