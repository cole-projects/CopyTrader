"""Backtest Kelly knobs, separate from live and paper.

Revision ID: 053
Revises: 052
"""
from alembic import op
import sqlalchemy as sa

revision = "053"
down_revision = "052"
branch_labels = None
depends_on = None

COLUMNS = (
    ("backtest_fixed_stake_usd", sa.Float(), "5.0"),
    ("backtest_max_open_exposure_usd", sa.Float(), "50.0"),
    ("backtest_max_price_difference_cents", sa.Float(), "5.0"),
    ("backtest_max_signal_age_seconds", sa.Integer(), "180"),
    ("backtest_sizing_mode", sa.String(32), "'kelly'"),
    ("backtest_kelly_fraction", sa.Float(), "0.25"),
    ("backtest_kelly_bankroll_usd", sa.Float(), "50.0"),
    ("backtest_kelly_probability_source", sa.String(32), "'manual'"),
    ("backtest_kelly_edge", sa.Float(), "0.30"),
    ("backtest_kelly_one_bet_per_game", sa.Boolean(), "true"),
)


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    for name, col_type, default in COLUMNS:
        if name not in columns:
            op.add_column(
                "strategy_settings",
                sa.Column(name, col_type, nullable=True, server_default=sa.text(default)),
            )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    for name, _, _ in reversed(COLUMNS):
        if name in columns:
            op.drop_column("strategy_settings", name)
