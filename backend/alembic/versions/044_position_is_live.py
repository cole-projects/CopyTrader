"""Mark positions that hold real Polymarket US contracts

Revision ID: 044
Revises: 043
"""
from alembic import op
import sqlalchemy as sa

revision = '044'
down_revision = '043'
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("positions")}
    if "is_live" not in columns:
        op.add_column(
            "positions",
            sa.Column("is_live", sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    op.drop_column("positions", "is_live")
