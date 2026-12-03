"""Persist snapshot scans, findings and per-file metrics."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "scan_jobs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("import_id", sa.String(32), sa.ForeignKey("repository_imports.id"), nullable=False),
        sa.Column("snapshot", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("processed", sa.Integer, nullable=False),
        sa.Column("total", sa.Integer, nullable=False),
        sa.Column("cancel_requested", sa.Boolean, nullable=False),
        sa.Column("options", sa.JSON, nullable=False),
        sa.Column("coverage", sa.JSON, nullable=False),
        sa.Column("error", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_scan_jobs_import", "scan_jobs", ["import_id", "created_at"])
    op.create_table(
        "scan_findings",
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("scan_jobs.id"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False),
        sa.Column("file", sa.String(1024), nullable=False),
        sa.Column("rule", sa.String(150), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
    )
    op.create_index("ix_scan_findings_filter", "scan_findings", ["scan_id", "category", "severity"])
    op.create_table(
        "scan_metrics",
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("scan_jobs.id"), primary_key=True),
        sa.Column("file", sa.String(1024), primary_key=True),
        sa.Column("payload", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("scan_metrics")
    op.drop_table("scan_findings")
    op.drop_table("scan_jobs")
