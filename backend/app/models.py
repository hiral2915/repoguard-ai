from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, JSON, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class AppMeta(Base):
    """Key/value application metadata."""

    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class RepositoryImport(Base):
    __tablename__ = "repository_imports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12))
    indexed: Mapped[int]
    skipped: Mapped[int]
    reused: Mapped[int]
    languages: Mapped[dict | None] = mapped_column(JSON)
    snapshot: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RepositoryFile(Base):
    __tablename__ = "repository_files"
    __table_args__ = (Index("ix_repository_files_cache", "digest", "language"),)

    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"), primary_key=True)
    path: Mapped[str] = mapped_column(String(1024), primary_key=True)
    language: Mapped[str] = mapped_column(String(24))
    digest: Mapped[str] = mapped_column(String(64))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    analysis: Mapped[dict] = mapped_column(JSON)
