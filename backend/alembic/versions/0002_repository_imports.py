"""Repository import jobs and immutable snapshot files."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "repository_imports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("indexed", sa.Integer, nullable=False),
        sa.Column("skipped", sa.Integer, nullable=False),
        sa.Column("reused", sa.Integer, nullable=False),
        sa.Column("languages", sa.JSON),
        sa.Column("snapshot", sa.String(64)),
        sa.Column("error", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "repository_files",
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), primary_key=True),
        sa.Column("path", sa.String(1024), primary_key=True),
        sa.Column("language", sa.String(24), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.Column("analysis", sa.JSON, nullable=False),
    )
    op.create_index("ix_repository_files_cache", "repository_files", ["digest", "language"])


def downgrade():
    op.drop_table("repository_files")
    op.drop_table("repository_imports")
