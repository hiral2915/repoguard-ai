"""Store consented research experiments, observations, and aggregate telemetry."""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"


def upgrade():
    op.create_table("research_experiments", sa.Column("id", sa.String(32), primary_key=True),
                    sa.Column("title", sa.String(160), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("research_observations", sa.Column("id", sa.String(32), primary_key=True),
                    sa.Column("experiment_id", sa.String(32), sa.ForeignKey("research_experiments.id"), nullable=False),
                    sa.Column("task", sa.String(64), nullable=False), sa.Column("cohort", sa.String(20), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("payload", sa.JSON, nullable=False),
                    sa.UniqueConstraint("experiment_id", "task", "cohort", name="uq_research_task_cohort"))
    op.create_table("research_telemetry",
                    sa.Column("observation_id", sa.String(32), sa.ForeignKey("research_observations.id"), primary_key=True),
                    sa.Column("source", sa.String(24), primary_key=True),
                    sa.Column("payload", sa.JSON, nullable=False))


def downgrade():
    op.drop_table("research_telemetry")
    op.drop_table("research_observations")
    op.drop_table("research_experiments")
