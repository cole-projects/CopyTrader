"""Adaptive NBA/NFL win-rate model for Break the Bank.

Revision ID: 049
Revises: 048
"""
from alembic import op
import sqlalchemy as sa

revision = "049"
down_revision = "048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "adaptive_sport_models" not in tables:
        op.create_table(
            "adaptive_sport_models",
            sa.Column("sport", sa.String(8), primary_key=True),
            sa.Column("alpha", sa.Float(), nullable=False),
            sa.Column("beta", sa.Float(), nullable=False),
            sa.Column("probability", sa.Float(), nullable=False),
            sa.Column("prior_games", sa.Integer(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    if "adaptive_fills" not in tables:
        op.create_table(
            "adaptive_fills",
            sa.Column("id", sa.String(255), primary_key=True),
            sa.Column("source_wallet", sa.String(255), nullable=False),
            sa.Column("sport", sa.String(8), nullable=False),
            sa.Column("game_key", sa.String(255), nullable=True),
            sa.Column("market_id", sa.String(255), nullable=True),
            sa.Column("slug", sa.String(512), nullable=True),
            sa.Column("outcome", sa.String(255), nullable=True),
            sa.Column("side", sa.String(10), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=True),
            sa.Column("price", sa.Float(), nullable=True),
            sa.Column("estimated_probability", sa.Float(), nullable=False),
            sa.Column("filled_at", sa.DateTime(), nullable=False),
            sa.Column("observation_id", sa.String(255), nullable=True),
            sa.Column("settled_at", sa.DateTime(), nullable=True),
            sa.Column("settled_result", sa.Float(), nullable=True),
            sa.Column("transaction_hash", sa.String(255), nullable=True),
        )
        op.create_index("ix_adaptive_fills_wallet", "adaptive_fills", ["source_wallet"])
        op.create_index("ix_adaptive_fills_sport", "adaptive_fills", ["sport"])
        op.create_index("ix_adaptive_fills_observation", "adaptive_fills", ["observation_id"])
        op.create_index("ix_adaptive_fills_market", "adaptive_fills", ["market_id"])
        op.create_index("ix_adaptive_fills_settled", "adaptive_fills", ["settled_at"])
    if "adaptive_observations" not in tables:
        op.create_table(
            "adaptive_observations",
            sa.Column("id", sa.String(255), primary_key=True),
            sa.Column("sport", sa.String(8), nullable=False),
            sa.Column("game_key", sa.String(255), nullable=False),
            sa.Column("source_wallet", sa.String(255), nullable=False),
            sa.Column("estimated_probability", sa.Float(), nullable=False),
            sa.Column("first_filled_at", sa.DateTime(), nullable=False),
            sa.Column("last_filled_at", sa.DateTime(), nullable=False),
            sa.Column("settled_at", sa.DateTime(), nullable=True),
            sa.Column("outcome", sa.Float(), nullable=True),
            sa.Column("applied", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )
        op.create_index("ix_adaptive_obs_sport", "adaptive_observations", ["sport"])
        op.create_index("ix_adaptive_obs_game", "adaptive_observations", ["game_key"])
        op.create_index("ix_adaptive_obs_applied", "adaptive_observations", ["applied"])
    if "adaptive_sync_state" not in tables:
        op.create_table(
            "adaptive_sync_state",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("source_wallet", sa.String(255), nullable=False),
            sa.Column("head_timestamp", sa.DateTime(), nullable=True),
            sa.Column("backfill_cursor", sa.String(1024), nullable=True),
            sa.Column("backfill_done", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for name in (
        "adaptive_sync_state",
        "adaptive_observations",
        "adaptive_fills",
        "adaptive_sport_models",
    ):
        if name in tables:
            op.drop_table(name)
