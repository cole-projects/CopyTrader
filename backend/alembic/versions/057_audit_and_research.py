"""Fee and partial-sale columns on positions; decision log, exchange reconciliation, research paper book.

Additive only: no existing column or row is changed.

Revision ID: 057
Revises: 056
"""
from alembic import op
import sqlalchemy as sa

revision = "057"
down_revision = "056"
branch_labels = None
depends_on = None


def _tables():
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    have = _columns("positions")
    for name in ("entry_fee_usd", "exit_fee_usd", "realized_pnl_usd"):
        if name not in have:
            op.add_column("positions", sa.Column(name, sa.Float(), nullable=True))

    tables = _tables()
    if "signal_decisions" not in tables:
        op.create_table(
            "signal_decisions",
            sa.Column("id", sa.String(255), primary_key=True),
            sa.Column("source_wallet", sa.String(255)),
            sa.Column("transaction_hash", sa.String(255)),
            sa.Column("condition_id", sa.String(255)),
            sa.Column("slug", sa.String(255)),
            sa.Column("event_slug", sa.String(255)),
            sa.Column("title", sa.Text()),
            sa.Column("sport", sa.String(16)),
            sa.Column("market_type", sa.String(16)),
            sa.Column("outcome", sa.String(255)),
            sa.Column("side", sa.String(10)),
            sa.Column("source_price", sa.Float()),
            sa.Column("source_quantity", sa.Float()),
            sa.Column("source_timestamp", sa.DateTime()),
            sa.Column("detected_at", sa.DateTime()),
            sa.Column("us_market_id", sa.String(255)),
            sa.Column("us_quote", sa.Float()),
            sa.Column("stake_usd", sa.Float()),
            sa.Column("exposure_at_detection", sa.Float()),
            sa.Column("decision", sa.String(32)),
            sa.Column("reason_code", sa.String(64)),
            sa.Column("details", sa.Text()),
            sa.Column("decided_at", sa.DateTime()),
            sa.Column("submitted_at", sa.DateTime()),
            sa.Column("filled_at", sa.DateTime()),
            sa.Column("fill_price", sa.Float()),
            sa.Column("position_id", sa.String(255)),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("updated_at", sa.DateTime()),
        )
        op.create_index("ix_signal_decisions_wallet_time", "signal_decisions", ["source_wallet", "source_timestamp"])
        op.create_index("ix_signal_decisions_decision", "signal_decisions", ["decision"])
    if "pnl_reconciliations" not in tables:
        op.create_table(
            "pnl_reconciliations",
            sa.Column("position_id", sa.String(255), primary_key=True),
            sa.Column("us_market_id", sa.String(255)),
            sa.Column("status", sa.String(32)),
            sa.Column("issues", sa.Text()),
            sa.Column("recorded_qty", sa.Float()),
            sa.Column("exchange_qty", sa.Float()),
            sa.Column("recorded_cost", sa.Float()),
            sa.Column("exchange_cost", sa.Float()),
            sa.Column("entry_fee", sa.Float()),
            sa.Column("exit_fee", sa.Float()),
            sa.Column("recorded_exit_price", sa.Float()),
            sa.Column("exchange_exit_price", sa.Float()),
            sa.Column("exit_kind", sa.String(16)),
            sa.Column("recorded_pnl", sa.Float()),
            sa.Column("exchange_pnl", sa.Float()),
            sa.Column("difference", sa.Float()),
            sa.Column("checked_at", sa.DateTime()),
        )
    if "research_traders" not in tables:
        op.create_table(
            "research_traders",
            sa.Column("wallet", sa.String(255), primary_key=True),
            sa.Column("nickname", sa.String(255)),
            sa.Column("is_benchmark", sa.Boolean()),
            sa.Column("active", sa.Boolean()),
            sa.Column("started_at", sa.DateTime()),
            sa.Column("watermark", sa.Integer()),
        )
    if "research_signals" not in tables:
        op.create_table(
            "research_signals",
            sa.Column("id", sa.String(255), primary_key=True),
            sa.Column("wallet", sa.String(255)),
            sa.Column("condition_id", sa.String(255)),
            sa.Column("slug", sa.String(255)),
            sa.Column("sport", sa.String(16)),
            sa.Column("market_type", sa.String(16)),
            sa.Column("outcome", sa.String(255)),
            sa.Column("side", sa.String(10)),
            sa.Column("source_price", sa.Float()),
            sa.Column("source_quantity", sa.Float()),
            sa.Column("source_timestamp", sa.DateTime()),
            sa.Column("detected_at", sa.DateTime()),
            sa.Column("us_market_id", sa.String(255)),
            sa.Column("us_quote", sa.Float()),
            sa.Column("decision", sa.String(32)),
            sa.Column("reason_code", sa.String(64)),
        )
        op.create_index("ix_research_signals_wallet_time", "research_signals", ["wallet", "source_timestamp"])
    if "research_positions" not in tables:
        op.create_table(
            "research_positions",
            sa.Column("id", sa.String(255), primary_key=True),
            sa.Column("wallet", sa.String(255)),
            sa.Column("condition_id", sa.String(255)),
            sa.Column("outcome", sa.String(255)),
            sa.Column("us_market_id", sa.String(255)),
            sa.Column("us_outcome", sa.String(16)),
            sa.Column("sport", sa.String(16)),
            sa.Column("market_type", sa.String(16)),
            sa.Column("stake_usd", sa.Float()),
            sa.Column("shares", sa.Float()),
            sa.Column("source_price", sa.Float()),
            sa.Column("entry_price", sa.Float()),
            sa.Column("entry_fee", sa.Float()),
            sa.Column("exit_price", sa.Float()),
            sa.Column("exit_fee", sa.Float()),
            sa.Column("exit_kind", sa.String(16)),
            sa.Column("pnl_usd", sa.Float()),
            sa.Column("status", sa.String(16)),
            sa.Column("opened_at", sa.DateTime()),
            sa.Column("closed_at", sa.DateTime()),
            sa.Column("game_start", sa.DateTime()),
        )
        op.create_index("ix_research_positions_wallet", "research_positions", ["wallet", "status"])


def downgrade() -> None:
    tables = _tables()
    for name in ("research_positions", "research_signals", "research_traders", "pnl_reconciliations", "signal_decisions"):
        if name in tables:
            op.drop_table(name)
    have = _columns("positions")
    for name in ("entry_fee_usd", "exit_fee_usd", "realized_pnl_usd"):
        if name in have:
            op.drop_column("positions", name)
