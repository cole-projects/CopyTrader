"""Per-wallet adaptive NBA/NFL models.

Revision ID: 050
Revises: 049
"""
from alembic import op
import sqlalchemy as sa

revision = "050"
down_revision = "049"
branch_labels = None
depends_on = None

BTB = "0xf0318c32136c2db7fec88b84869aee6a1106c80c"


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "adaptive_sport_models" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns("adaptive_sport_models")}
        if "source_wallet" not in cols:
            op.add_column(
                "adaptive_sport_models",
                sa.Column("source_wallet", sa.String(255), nullable=True),
            )
            op.execute(
                sa.text("UPDATE adaptive_sport_models SET source_wallet = :w").bindparams(w=BTB)
            )
            op.alter_column("adaptive_sport_models", "source_wallet", nullable=False)
            pk = sa.inspect(bind).get_pk_constraint("adaptive_sport_models")
            pk_name = pk.get("name") if pk else None
            if pk_name:
                op.drop_constraint(pk_name, "adaptive_sport_models", type_="primary")
            op.create_primary_key(
                "adaptive_sport_models_pkey",
                "adaptive_sport_models",
                ["source_wallet", "sport"],
            )

    if "adaptive_sync_state" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns("adaptive_sync_state")}
        pk = sa.inspect(bind).get_pk_constraint("adaptive_sync_state")
        pk_name = pk.get("name") if pk else None
        if "id" in cols:
            op.execute(
                sa.text(
                    "UPDATE adaptive_sync_state SET source_wallet = :w "
                    "WHERE source_wallet IS NULL OR source_wallet = '' OR id = 'btb'"
                ).bindparams(w=BTB)
            )
            if pk_name:
                op.drop_constraint(pk_name, "adaptive_sync_state", type_="primary")
            op.drop_column("adaptive_sync_state", "id")
            op.create_primary_key(
                "adaptive_sync_state_pkey",
                "adaptive_sync_state",
                ["source_wallet"],
            )


def downgrade() -> None:
    pass
