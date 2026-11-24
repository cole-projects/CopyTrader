"""Closing prices (price at game start) cached for the trader report.

Revision ID: 056
Revises: 055
"""
from alembic import op
import sqlalchemy as sa

revision = "056"
down_revision = "055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "closing_prices" in set(sa.inspect(bind).get_table_names()):
        return
    op.create_table(
        "closing_prices",
        sa.Column("condition_id", sa.String(255), primary_key=True),
        sa.Column("outcome", sa.String(255), primary_key=True),
        sa.Column("token_id", sa.String(255), nullable=True),
        sa.Column("game_start", sa.DateTime(), nullable=True),
        sa.Column("close_price", sa.Float(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if "closing_prices" in set(sa.inspect(bind).get_table_names()):
        op.drop_table("closing_prices")
