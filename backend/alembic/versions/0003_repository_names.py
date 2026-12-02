"""Persist display names for repository imports."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("repository_imports", sa.Column("name", sa.String(120), nullable=True))


def downgrade():
    op.drop_column("repository_imports", "name")
