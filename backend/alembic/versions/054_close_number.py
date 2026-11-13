"""Sequential close_number on live and paper positions.

Revision ID: 054
Revises: 053
"""
from alembic import op
import sqlalchemy as sa

revision = "054"
down_revision = "053"
branch_labels = None
depends_on = None


def _add_and_backfill(table: str) -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if table not in tables:
        return
    columns = {c["name"] for c in sa.inspect(bind).get_columns(table)}
    if "close_number" not in columns:
        op.add_column(table, sa.Column("close_number", sa.Integer(), nullable=True))
    # Number existing closed lots in close order so the UI starts from a clean series.
    op.execute(
        sa.text(
            f"""
            WITH ordered AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           ORDER BY closed_at NULLS LAST, opened_at NULLS LAST, id
                       ) AS n
                FROM {table}
                WHERE status = 'CLOSED'
            )
            UPDATE {table} AS p
            SET close_number = ordered.n
            FROM ordered
            WHERE p.id = ordered.id
              AND p.close_number IS NULL
            """
        )
    )


def upgrade() -> None:
    _add_and_backfill("positions")
    _add_and_backfill("paper_positions")


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in ("paper_positions", "positions"):
        if table not in tables:
            continue
        columns = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "close_number" in columns:
            op.drop_column(table, "close_number")
