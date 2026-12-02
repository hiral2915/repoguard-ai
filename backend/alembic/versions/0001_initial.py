"""initial: app_meta (+ pgvector extension on PostgreSQL when available)"""
revision = "0001"
down_revision = None
from alembic import op
import sqlalchemy as sa


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        try:
            with bind.begin_nested():
                op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        except Exception:  # pgvector optional; health reports status
            pass
    op.create_table(
        "app_meta",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.String(256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("app_meta")
