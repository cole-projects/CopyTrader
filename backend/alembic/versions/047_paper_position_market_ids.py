"""Store source market ids on paper positions so we can mark them live.

Revision ID: 047
Revises: 046
"""
from alembic import op
import sqlalchemy as sa

revision = "047"
down_revision = "046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("paper_positions")}
    if "condition_id" not in columns:
        op.add_column("paper_positions", sa.Column("condition_id", sa.String(255), nullable=True))
    if "slug" not in columns:
        op.add_column("paper_positions", sa.Column("slug", sa.String(255), nullable=True))


def downgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("paper_positions")}
    if "slug" in columns:
        op.drop_column("paper_positions", "slug")
    if "condition_id" in columns:
        op.drop_column("paper_positions", "condition_id")
