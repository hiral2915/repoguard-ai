"""Persist snapshot intelligence, deduplicated syntax and embedding caches."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column("repository_imports", sa.Column("repository_key", sa.String(64), nullable=True))
    op.create_table(
        "intelligence_runs",
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("processed", sa.Integer, nullable=False),
        sa.Column("total", sa.Integer, nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
    )
    op.create_table(
        "context_syntax",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("payload", sa.JSON, nullable=False),
    )
    op.create_table(
        "context_blocks",
        sa.Column("import_id", sa.String(32), sa.ForeignKey("intelligence_runs.import_id"), primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("content_key", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
    )
    op.create_table(
        "context_embeddings",
        sa.Column("content_key", sa.String(64), primary_key=True),
        sa.Column("model", sa.String(64), primary_key=True),
        sa.Column("vector", sa.JSON, nullable=False),
    )


def downgrade():
    for table in ("context_blocks", "context_embeddings", "context_syntax", "intelligence_runs"):
        op.drop_table(table)
    op.drop_column("repository_imports", "repository_key")
