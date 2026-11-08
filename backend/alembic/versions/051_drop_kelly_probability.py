"""Drop unused static Kelly win-probability field.

Revision ID: 051
Revises: 050
"""
from alembic import op
import sqlalchemy as sa

revision = "051"
down_revision = "050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    if "kelly_probability" in columns:
        op.drop_column("strategy_settings", "kelly_probability")


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "strategy_settings" not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns("strategy_settings")}
    if "kelly_probability" not in columns:
        op.add_column(
            "strategy_settings",
            sa.Column("kelly_probability", sa.Float(), server_default="0.54"),
        )
