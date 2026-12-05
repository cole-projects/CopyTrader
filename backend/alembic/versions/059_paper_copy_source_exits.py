"""Paper book: optional hold-to-settlement when the paper wallet sells.

Additive only: strategy_settings.paper_copy_source_exits, defaulting to true (today's behaviour).

Revision ID: 059
Revises: 058
"""
from alembic import op
import sqlalchemy as sa

revision = "059"
down_revision = "058"
branch_labels = None
depends_on = None


def _columns(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "paper_copy_source_exits" not in _columns("strategy_settings"):
        op.add_column("strategy_settings",
                      sa.Column("paper_copy_source_exits", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    if "paper_copy_source_exits" in _columns("strategy_settings"):
        op.drop_column("strategy_settings", "paper_copy_source_exits")
