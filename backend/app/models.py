from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, JSON, LargeBinary, String, UniqueConstraint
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
    repository_key: Mapped[str | None] = mapped_column(String(64))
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


class ScanJob(Base):
    __tablename__ = "scan_jobs"
    __table_args__ = (Index("ix_scan_jobs_import", "import_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"))
    snapshot: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    processed: Mapped[int]
    total: Mapped[int]
    cancel_requested: Mapped[bool]
    options: Mapped[dict] = mapped_column(JSON)
    coverage: Mapped[dict] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ScanFinding(Base):
    __tablename__ = "scan_findings"
    __table_args__ = (Index("ix_scan_findings_filter", "scan_id", "category", "severity"),)

    scan_id: Mapped[str] = mapped_column(ForeignKey("scan_jobs.id"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(12))
    severity: Mapped[str] = mapped_column(String(12))
    file: Mapped[str] = mapped_column(String(1024))
    rule: Mapped[str] = mapped_column(String(150))
    payload: Mapped[dict] = mapped_column(JSON)


class ScanMetric(Base):
    __tablename__ = "scan_metrics"

    scan_id: Mapped[str] = mapped_column(ForeignKey("scan_jobs.id"), primary_key=True)
    file: Mapped[str] = mapped_column(String(1024), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class IntelligenceRun(Base):
    __tablename__ = "intelligence_runs"

    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    processed: Mapped[int]
    total: Mapped[int]
    result: Mapped[dict] = mapped_column(JSON)


class ContextSyntax(Base):
    __tablename__ = "context_syntax"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ContextBlock(Base):
    __tablename__ = "context_blocks"

    import_id: Mapped[str] = mapped_column(ForeignKey("intelligence_runs.import_id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    content_key: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)


class ContextEmbedding(Base):
    __tablename__ = "context_embeddings"

    content_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(64), primary_key=True)
    vector: Mapped[list] = mapped_column(JSON)


class AssistantSettings(Base):
    __tablename__ = "assistant_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile: Mapped[dict] = mapped_column(JSON)


class AssistantResponse(Base):
    __tablename__ = "assistant_responses"
    __table_args__ = (Index("ix_assistant_responses_scan", "scan_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"))
    scan_id: Mapped[str | None] = mapped_column(ForeignKey("scan_jobs.id"))
    payload: Mapped[dict] = mapped_column(JSON)
    approved: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RequirementRevision(Base):
    __tablename__ = "requirement_revisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"), index=True)
    previous_id: Mapped[str | None] = mapped_column(ForeignKey("requirement_revisions.id"), unique=True)
    version: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VerificationPolicy(Base):
    __tablename__ = "verification_policies"

    import_id: Mapped[str] = mapped_column(ForeignKey("repository_imports.id"), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class IsolatedTestRun(Base):
    __tablename__ = "isolated_test_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirement_revisions.id"), index=True)
    criterion: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ResearchExperiment(Base):
    __tablename__ = "research_experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResearchObservation(Base):
    __tablename__ = "research_observations"
    __table_args__ = (UniqueConstraint("experiment_id", "task", "cohort", name="uq_research_task_cohort"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("research_experiments.id"))
    task: Mapped[str] = mapped_column(String(64))
    cohort: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON)


class ResearchTelemetry(Base):
    __tablename__ = "research_telemetry"
    observation_id: Mapped[str] = mapped_column(ForeignKey("research_observations.id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(24), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
