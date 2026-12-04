"""Local-only experiment management and privacy-preserving aggregate ingestion."""
from datetime import datetime, timezone
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import research, scan_jobs
from ..models import RepositoryImport, ResearchExperiment, ResearchObservation, ResearchTelemetry, ScanJob
from ..report_exports import csv_rows, pdf_rows
from .assistant import redacted
from .repositories import local_only
from .scans import markdown_text

router = APIRouter(prefix="/api/research")
DAY = 86400
MAX_OBSERVATIONS = 150


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Experiment(Input):
    title: str = Field(min_length=1, max_length=160)
    consent: Literal[True]


class Observation(Input):
    task: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    cohort: Literal["HUMAN_ONLY", "AI_ONLY", "AI_REPOGUARD"]
    import_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    scan_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    baseline_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    consent: Literal[True]


class Milestones(Input):
    first_edit: int | None = Field(None, ge=946684800)
    pr_open: int | None = Field(None, ge=946684800)
    ci_pass: int | None = Field(None, ge=946684800)
    merge: int | None = Field(None, ge=946684800)


class Dwell(Input):
    active_seconds: int = Field(ge=0, le=31 * DAY)
    observed_loc: int = Field(gt=0, le=10_000_000)


class EditRatio(Input):
    insertion_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    saved_revision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    original_chars: int = Field(gt=0, le=1_000_000)
    saved_chars: int = Field(ge=0, le=1_000_000)
    edit_distance: int = Field(ge=0, le=1_000_000)

    @model_validator(mode="after")
    def feasible(self):
        if not abs(self.saved_chars - self.original_chars) <= self.edit_distance <= max(self.saved_chars, self.original_chars):
            raise ValueError("Edit distance is inconsistent with the recorded lengths")
        return self


class Churn(Input):
    introduced_at: int = Field(ge=946684800)
    observed_through: int = Field(ge=946684800)
    introduced_lines: int = Field(gt=0, le=10_000_000)
    changed_within_14d: int = Field(ge=0, le=10_000_000)

    @model_validator(mode="after")
    def complete_window(self):
        if self.observed_through < self.introduced_at + 14 * DAY or self.changed_within_14d > self.introduced_lines:
            raise ValueError("Churn requires a closed 14-day window and valid line counts")
        return self


class ReferenceResults(Input):
    suite_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    independent: Literal[True]
    true_positives: int = Field(ge=0, le=100_000)
    false_positives: int = Field(ge=0, le=100_000)
    false_negatives: int = Field(ge=0, le=100_000)
    regression_cases: int = Field(ge=0, le=100_000)
    previously_passing_cases: int = Field(gt=0, le=100_000)

    @model_validator(mode="after")
    def valid_regressions(self):
        if self.regression_cases > self.previously_passing_cases:
            raise ValueError("Regressions must be a subset of previously passing cases")
        return self


class Telemetry(Input):
    consent: Literal[True]
    evidence_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    source: Literal["manual_aggregate", "editor_aggregate", "git_line_trace", "reference_suite"]
    milestones: Milestones | None = None
    dwell: Dwell | None = None
    paer: EditRatio | None = None
    churn: Churn | None = None
    reference: ReferenceResults | None = None
    rework_seconds: int | None = Field(None, ge=0, le=31 * DAY)

    @model_validator(mode="after")
    def validate_evidence(self):
        if not any((self.milestones, self.dwell, self.paer, self.churn, self.reference)) and self.rework_seconds is None:
            raise ValueError("Provide at least one aggregate measurement")
        now = datetime.now(timezone.utc).timestamp()
        if self.milestones:
            times = [value for value in self.milestones.model_dump().values() if value is not None]
            if not times or times != sorted(times) or times[-1] > now:
                raise ValueError("Supply chronological milestones at or before the present")
        if self.churn and (self.source != "git_line_trace" or self.churn.observed_through > now):
            raise ValueError("Churn requires an attested Git line trace with a completed observation window")
        if (self.dwell or self.paer) and self.source != "editor_aggregate":
            raise ValueError("Dwell and PAER require attested editor aggregates")
        if self.reference and self.source != "reference_suite":
            raise ValueError("Reference metrics require an attested independent suite")
        return self


def get_experiment(db, experiment_id):
    row = db.get(ResearchExperiment, experiment_id)
    if not row:
        raise HTTPException(404, "Experiment not found")
    return row


def header(row):
    return {"id": row.id, "title": row.title, "created_at": row.created_at.isoformat()}


def observation_view(row, telemetry=()):
    payload = {**row.payload, "metrics": {
        name: row.payload["metrics"].get(name) or research.record(name) for name in research.METRICS
    }}
    if telemetry:
        receipts = {}
        for receipt in telemetry:
            payload["metrics"].update(receipt.payload["metrics"])
            receipts[receipt.source] = receipt.payload["provenance"]
        payload["telemetry"] = {"verification": "CLIENT_ATTESTED", "receipts": receipts}
    return {"id": row.id, "task": row.task, "cohort": row.cohort, "created_at": row.created_at.isoformat(), **payload}


def dossier(db, experiment_id):
    experiment = get_experiment(db, experiment_id)
    rows = db.execute(select(ResearchObservation, ResearchTelemetry).outerjoin(
        ResearchTelemetry, ResearchObservation.id == ResearchTelemetry.observation_id)
        .where(ResearchObservation.experiment_id == experiment_id)
        .order_by(ResearchObservation.task, ResearchObservation.cohort, ResearchTelemetry.source))
    grouped = {}
    for row, telemetry in rows:
        pair = grouped.setdefault(row.id, (row, []))
        if telemetry:
            pair[1].append(telemetry)
    observations = [observation_view(row, telemetry) for row, telemetry in grouped.values()]
    return {"experiment": header(experiment), "observations": observations,
            "comparisons": research.summarize(observations),
            "limitations": "Self-declared groups. Task pairing assumes independent comparable tasks. "
                           "Results are exploratory and do not establish causality or comprehension."}


@router.get("/experiments")
def experiments(request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        return [header(row) for row in db.scalars(select(ResearchExperiment)
                .order_by(ResearchExperiment.created_at.desc()).limit(100))]


@router.post("/experiments", status_code=201)
def create(body: Experiment, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        row = ResearchExperiment(id=uuid4().hex, title=redacted(body.title), created_at=datetime.now(timezone.utc))
        db.add(row)
        db.commit()
        return header(row)


@router.get("/experiments/{experiment_id}")
def detail(experiment_id: str, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        return dossier(db, experiment_id)


@router.post("/experiments/{experiment_id}/observations", status_code=201)
def observe(experiment_id: str, body: Observation, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        get_experiment(db, experiment_id)
        repo = db.get(RepositoryImport, body.import_id)
        if not repo or repo.status != "completed":
            raise HTTPException(404, "Completed snapshot not found")
        scan = db.get(ScanJob, body.scan_id) if body.scan_id else db.scalar(select(ScanJob).where(
            ScanJob.import_id == repo.id, ScanJob.status == "completed").order_by(ScanJob.created_at.desc()).limit(1))
        if body.scan_id and (not scan or scan.import_id != repo.id or scan.status != "completed"):
            raise HTTPException(422, "Scan must be completed and belong to this snapshot")
        baseline = db.get(RepositoryImport, body.baseline_id) if body.baseline_id else None
        if body.baseline_id and (not baseline or baseline.status != "completed"
                                 or (baseline.repository_key or baseline.id) != (repo.repository_key or repo.id)
                                 or baseline.created_at >= repo.created_at):
            raise HTTPException(422, "Baseline must be an earlier completed snapshot of the same repository")
        if db.scalar(select(func.count()).select_from(ResearchObservation).where(
                ResearchObservation.experiment_id == experiment_id)) >= MAX_OBSERVATIONS:
            raise HTTPException(409, "Experiment observation limit reached")
        payload = research.capture(db, repo, scan, baseline)
        if baseline:
            base_scan = db.scalar(select(ScanJob).where(ScanJob.import_id == baseline.id, ScanJob.status == "completed")
                                  .order_by(ScanJob.created_at.desc()).limit(1))
            old = research.capture(db, baseline, base_scan, None)
            payload["snapshot_comparison"] = {"provenance": old["provenance"],
                                              "metrics": research.snapshot_deltas(old, payload)}
        row = ResearchObservation(id=uuid4().hex, experiment_id=experiment_id, task=body.task, cohort=body.cohort,
                                  created_at=datetime.now(timezone.utc), payload=payload)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "This task already has an observation in that group") from None
        return observation_view(row)


def get_observation(db, experiment_id, observation_id):
    row = db.get(ResearchObservation, observation_id)
    if not row or row.experiment_id != experiment_id:
        raise HTTPException(404, "Observation not found")
    return row


@router.post("/experiments/{experiment_id}/observations/{observation_id}/telemetry", status_code=201)
def ingest(experiment_id: str, observation_id: str, body: Telemetry, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        row = get_observation(db, experiment_id, observation_id)
        if body.paer and row.cohort == "HUMAN_ONLY":
            raise HTTPException(422, "PAER requires a declared AI insertion")
        values = {}

        def add(name, value, denominator=None):
            values[name] = research.record(name, value, denominator=denominator,
                                           source=body.source, coverage="ATTESTED")

        if event := body.milestones:
            for metric, start, end in (("edit_to_pr", event.first_edit, event.pr_open),
                                       ("pr_to_ci", event.pr_open, event.ci_pass),
                                       ("pr_to_merge", event.pr_open, event.merge),
                                       ("edit_to_merge", event.first_edit, event.merge)):
                if start is not None and end is not None:
                    add(metric, end - start)
        if event := body.dwell:
            add("dwell", 100 * event.active_seconds / event.observed_loc, event.observed_loc)
        if event := body.paer:
            add("paer", event.edit_distance / event.original_chars, event.original_chars)
        if event := body.churn:
            add("churn_14d", event.changed_within_14d / event.introduced_lines, event.introduced_lines)
        if event := body.reference:
            tp = event.true_positives
            for name, count in (("reference_precision", tp + event.false_positives),
                                ("reference_recall", tp + event.false_negatives)):
                if count:
                    add(name, tp / count, count)
                else:
                    values[name] = research.record(name, reason="Reference evaluation denominator is zero",
                                                   denominator=0, source=body.source)
            add("reference_regressions", event.regression_cases, event.previously_passing_cases)
        if body.rework_seconds is not None:
            add("rework", body.rework_seconds)
        existing = list(db.scalars(select(ResearchTelemetry).where(ResearchTelemetry.observation_id == row.id)))
        if any(set(values) & receipt.payload["metrics"].keys() for receipt in existing):
            raise HTTPException(409, "A telemetry receipt already supplies one or more of these measures")
        telemetry = ResearchTelemetry(observation_id=row.id, source=body.source, payload={
            "metrics": values, "provenance": {**body.model_dump(exclude_none=True),
            "verification": "CLIENT_ATTESTED", "recorded_at": datetime.now(timezone.utc).isoformat()}})
        db.add(telemetry)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "This evidence source already has a receipt for the observation") from None
        return observation_view(row, [*existing, telemetry])


@router.post("/experiments/{experiment_id}/observations/{observation_id}/delete")
@router.post("/experiments/{experiment_id}/observations/{observation_id}/telemetry/delete")
def delete_observation(experiment_id: str, observation_id: str, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        row = get_observation(db, experiment_id, observation_id)
        db.execute(delete(ResearchTelemetry).where(ResearchTelemetry.observation_id == row.id))
        if not request.url.path.endswith("/telemetry/delete"):
            db.execute(delete(ResearchObservation).where(ResearchObservation.id == row.id))
        db.commit()
    return {"deleted": True}


@router.post("/experiments/{experiment_id}/delete")
def delete_experiment(experiment_id: str, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        row = get_experiment(db, experiment_id)
        db.execute(delete(ResearchTelemetry).where(ResearchTelemetry.observation_id.in_(
            select(ResearchObservation.id).where(ResearchObservation.experiment_id == row.id))))
        db.execute(delete(ResearchObservation).where(ResearchObservation.experiment_id == row.id))
        db.delete(row)
        db.commit()
    return {"deleted": True}


def export_rows(data):
    def line(section, label, state, evidence):
        return (section, label, "", "", "", "", state, evidence, "", "")

    yield line("Experiment", data["experiment"]["title"], "OPT_IN", data["limitations"])
    for row in data["observations"]:
        label = f"{row['task']} / {row['cohort']}"
        yield line("Observation", label, row["authorship"], json.dumps(row["provenance"], ensure_ascii=False))
        if telemetry := row.get("telemetry"):
            yield line("Telemetry", label, "CLIENT_ATTESTED", json.dumps(telemetry, ensure_ascii=False))
        for name, metric in row["metrics"].items():
            yield line("Metric", f"{label} / {name}", metric["kind"],
                       json.dumps(metric, ensure_ascii=False))
        if comparison := row.get("snapshot_comparison"):
            yield line("Snapshot baseline", label, "RECORDED", json.dumps(comparison["provenance"], ensure_ascii=False))
            for name, delta in comparison["metrics"].items():
                yield line("Snapshot delta", f"{label} / {name}", "COMPARABLE" if delta["delta"] is not None else "UNAVAILABLE",
                           json.dumps(delta, ensure_ascii=False))
    for name, comparison in data["comparisons"].items():
        for cohort, stats in comparison["groups"].items():
            label = f"{name} / {cohort}"
            yield line("Distribution", label, "DESCRIPTIVE",
                       json.dumps({key: value for key, value in stats.items() if key != "values"}, ensure_ascii=False))
            for offset in range(0, len(stats["values"]), 20):
                yield line("Distribution values", label, "DESCRIPTIVE", json.dumps(stats["values"][offset:offset + 20]))
        for pair in comparison["pairs"]:
            yield line("Paired contrast", name, "EXPLORATORY", json.dumps(pair, ensure_ascii=False))


@router.get("/experiments/{experiment_id}/report/{format}")
def export(experiment_id: str, format: Literal["json", "csv", "markdown", "pdf"], request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        data = dossier(db, experiment_id)
    if format == "json":
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="repoguard-research.json"'})
    if format == "csv":
        return csv_rows(export_rows(data), "repoguard-research.csv")
    if format == "pdf":
        return pdf_rows(export_rows(data), "RepoGuard research report", "repoguard-research.pdf")
    lines = ["# RepoGuard research report", ""]
    for section, title, _, _, _, _, state, evidence, _, _ in export_rows(data):
        lines.append(f"- {markdown_text(section)} / {markdown_text(title)} **{markdown_text(state)}** {markdown_text(evidence)}")
    return PlainTextResponse("\n".join(lines), headers={"Content-Disposition": 'attachment; filename="repoguard-research.md"'})
