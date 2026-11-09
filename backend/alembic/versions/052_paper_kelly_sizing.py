"""Paper Kelly knobs, separate from the live book.

Revision ID: 052
Revises: 051
"""
from alembic import op
import sqlalchemy as sa

revision = "052"
down_revision = "051"
branch_labels = None
depends_on = None

COLUMNS = (
    ("paper_sizing_mode", sa.String(32), "'kelly'"),
    ("paper_kelly_fraction", sa.Float(), "0.25"),
    ("paper_kelly_bankroll_usd", sa.Float(), "50.0"),
    ("paper_kelly_probability_source", sa.String(32), "'manual'"),
    ("paper_kelly_edge", sa.Float(), "0.30"),
    ("paper_kelly_one_bet_per_game", sa.Boolean(), "true"),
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
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    if "paper_kelly_bankroll_usd" in columns and "paper_max_open_exposure_usd" in columns:
        op.execute(
            "UPDATE strategy_settings SET paper_kelly_bankroll_usd = paper_max_open_exposure_usd "
            "WHERE paper_max_open_exposure_usd IS NOT NULL"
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
