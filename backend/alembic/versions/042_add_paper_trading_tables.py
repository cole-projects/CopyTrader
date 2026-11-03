"""Add paper trading tables

Revision ID: 042
Revises: e0e8ff2d1e14
Create Date: 2026-10-30 04:10:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '042'
down_revision = 'e0e8ff2d1e14'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create paper_positions table
    op.create_table(
        'paper_positions',
        sa.Column('id', sa.String(255), nullable=False),
        sa.Column('test_wallet', sa.String(255), nullable=True),
        sa.Column('market', sa.String(255), nullable=True),
        sa.Column('outcome', sa.String(255), nullable=True),
        sa.Column('side', sa.String(10), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=True),
        sa.Column('entry_price', sa.Float(), nullable=True),
        sa.Column('current_price', sa.Float(), nullable=True),
        sa.Column('entry_cost', sa.Float(), nullable=True),
        sa.Column('current_value', sa.Float(), nullable=True),
        sa.Column('unrealized_pnl', sa.Float(), nullable=True),
        sa.Column('status', sa.String(50), nullable=True),
        sa.Column('opened_at', sa.DateTime(), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_paper_positions_wallet', 'paper_positions', ['test_wallet'])
    op.create_index('ix_paper_positions_market', 'paper_positions', ['market'])
    op.create_index('ix_paper_positions_status', 'paper_positions', ['status'])

    # Create paper_orders table
    op.create_table(
        'paper_orders',
        sa.Column('id', sa.String(255), nullable=False),
        sa.Column('test_wallet', sa.String(255), nullable=True),
        sa.Column('market', sa.String(255), nullable=True),
        sa.Column('outcome', sa.String(255), nullable=True),
        sa.Column('side', sa.String(10), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=True),
        sa.Column('limit_price', sa.Float(), nullable=True),
        sa.Column('budget_usd', sa.Float(), nullable=True),
        sa.Column('status', sa.String(50), nullable=True),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
        sa.Column('filled_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_paper_orders_wallet', 'paper_orders', ['test_wallet'])
    op.create_index('ix_paper_orders_status', 'paper_orders', ['status'])

    # Create paper_fills table
    op.create_table(
        'paper_fills',
        sa.Column('id', sa.String(255), nullable=False),
        sa.Column('order_id', sa.String(255), nullable=True),
        sa.Column('market', sa.String(255), nullable=True),
        sa.Column('outcome', sa.String(255), nullable=True),
        sa.Column('side', sa.String(10), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=True),
        sa.Column('fill_price', sa.Float(), nullable=True),
        sa.Column('fill_amount', sa.Float(), nullable=True),
        sa.Column('filled_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_paper_fills_order', 'paper_fills', ['order_id'])
    op.create_index('ix_paper_fills_market', 'paper_fills', ['market'])

    # Create paper_accounts table
    op.create_table(
        'paper_accounts',
        sa.Column('id', sa.String(255), nullable=False),
        sa.Column('test_wallet', sa.String(255), nullable=True),
        sa.Column('initial_balance', sa.Float(), nullable=True),
        sa.Column('current_balance', sa.Float(), nullable=True),
        sa.Column('total_trades', sa.Integer(), nullable=True),
        sa.Column('realized_pnl', sa.Float(), nullable=True),
        sa.Column('unrealized_pnl', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('paper_accounts')
    op.drop_table('paper_fills')
    op.drop_table('paper_orders')
    op.drop_table('paper_positions')
