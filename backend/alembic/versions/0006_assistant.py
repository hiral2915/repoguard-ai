"""Persist non-secret provider preferences and verified AI response envelopes."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table("assistant_settings", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("profile", sa.JSON, nullable=False))
    op.create_table(
        "assistant_responses",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), nullable=False),
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("scan_jobs.id")),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("approved", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_assistant_responses_scan", "assistant_responses", ["scan_id", "created_at"])


def downgrade():
    op.drop_table("assistant_responses")
    op.drop_table("assistant_settings")
