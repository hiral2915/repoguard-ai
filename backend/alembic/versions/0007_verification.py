"""Persist requirement revisions, gate policies and isolated execution evidence."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "requirement_revisions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), nullable=False),
        sa.Column("previous_id", sa.String(32), sa.ForeignKey("requirement_revisions.id"), unique=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_requirement_revisions_import_id", "requirement_revisions", ["import_id"])
    op.create_table(
        "verification_policies",
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), primary_key=True),
        sa.Column("payload", sa.JSON, nullable=False),
    )
    op.create_table(
        "isolated_test_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("requirement_id", sa.String(32), sa.ForeignKey("requirement_revisions.id"), nullable=False),
        sa.Column("criterion", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_isolated_test_runs_requirement_id", "isolated_test_runs", ["requirement_id"])


def downgrade():
    op.drop_table("isolated_test_runs")
    op.drop_table("verification_policies")
    op.drop_table("requirement_revisions")
