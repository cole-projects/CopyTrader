"""Independent pause flag for paper monitoring

Revision ID: 046
Revises: 045
"""
from alembic import op
import sqlalchemy as sa

revision = "046"
down_revision = "045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("strategy_settings")}
    if "paper_automation_paused" not in columns:
        op.add_column(
            "strategy_settings",
            sa.Column(
                "paper_automation_paused",
                sa.Boolean(),
                nullable=True,
                server_default=sa.text("true"),
            ),
        )


def downgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("strategy_settings")}
    if "paper_automation_paused" in columns:
        op.drop_column("strategy_settings", "paper_automation_paused")
