"""Snapshot scan APIs and evidence-backed exports."""
from collections import Counter
import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .. import defect_risk, scan_jobs, verification
from ..config import get_settings
from ..dependency_checks import coordinates
from ..models import AssistantResponse, RepositoryFile, RepositoryImport, ScanFinding, ScanJob, ScanMetric
from ..report_exports import csv_report, pdf_report, priority
from ..qualityguard import DEFAULTS
from ..scan_views import metric_overview, security_overview, view_finding
from .repositories import local_only
from .intelligence import markdown_intelligence, report_data

router = APIRouter(prefix="/api/scans")
Category = Literal["security", "quality"]
Severity = Literal["critical", "high", "medium", "low", "info"]


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    dependency_lookup: bool = False
    thresholds: dict[str, int] = Field(default_factory=dict)


def get_job(db, scan_id):
    job = db.get(ScanJob, scan_id)
    if job is None:
        raise HTTPException(404, "Scan not found")
    return job


def summary(db, job):
    source = db.get(RepositoryImport, job.import_id)
    coverage = dict(job.coverage)
    dependency = coverage.get("dependency") or {}
    count_fields = ("osv_checked", "candidate_entries", "unsupported_entries", "registry_checked")
    recorded = (isinstance(dependency.get("reasons"), list)
                and type(dependency.get("opted_in")) is bool
                and all(type(dependency.get(field)) is int for field in count_fields))
    coverage["dependency_details"] = "RECORDED" if recorded else "UNVERIFIED"
    return {"id": job.id, "import_id": job.import_id, "repository": source.name,
            "source_kind": source.kind, "snapshot": job.snapshot, "status": job.status,
            "processed": job.processed, "total": job.total, "coverage": coverage,
            "cancel_requested": job.cancel_requested, "error": job.error,
            "options": job.options, "created_at": job.created_at.isoformat()}


def finding_views(db, job, payloads, manifest_cache):
    for payload in payloads:
        item = view_finding(payload, job.options["thresholds"])
        dependency = item.get("dependency")
        if dependency and item["detector"] == "osv" and item["start_line"] and not dependency.get("package"):
            path = item["file"]
            if path not in manifest_cache:
                source = db.get(RepositoryFile, (job.import_id, path))
                entries = coordinates(path, source.data)[0] if source else []
                manifest_cache[path] = {line: (ecosystem, name, version)
                                        for ecosystem, name, version, line in entries if line}
            if coordinate := manifest_cache[path].get(item["start_line"]):
                ecosystem, name, version = coordinate
                item["dependency"] = {**dependency, "package": name, "ecosystem": ecosystem,
                                      "installed_version": version}
        yield item


@router.post("", status_code=202)
def start(request: Request, body: ScanRequest, tasks: BackgroundTasks):
    local_only(request)
    for name, value in body.thresholds.items():
        if name not in DEFAULTS or not 0 <= value <= (100 if name == "comment_overlap" else 10000):
            raise HTTPException(422, "Invalid metric threshold")
    if not scan_jobs.slots.acquire(blocking=False):
        raise HTTPException(429, "A scan is already running")
    try:
        scan_id = scan_jobs.create(body.import_id, {
            "thresholds": {**DEFAULTS, **body.thresholds}, "dependency_lookup": body.dependency_lookup,
        })
        if scan_id is None:
            raise HTTPException(404, "Completed snapshot not found")
        tasks.add_task(scan_jobs.run, scan_id)
        return {"id": scan_id}
    except BaseException:
        scan_jobs.slots.release()
        raise


@router.get("")
def history(request: Request, import_id: str | None = None):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        query = select(ScanJob).order_by(ScanJob.created_at.desc(), ScanJob.id)
        if import_id:
            query = query.where(ScanJob.import_id == import_id)
        return [summary(db, job) for job in db.scalars(query.limit(50))]


@router.post("/{scan_id}/cancel")
def cancel(request: Request, scan_id: str):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        get_job(db, scan_id)
        result = db.execute(update(ScanJob).where(ScanJob.id == scan_id, ScanJob.status.in_(scan_jobs.ACTIVE))
                            .values(cancel_requested=True))
        db.commit()
        if not result.rowcount:
            raise HTTPException(409, "Scan is already finished")
    return {"cancel_requested": True}


@router.get("/{scan_id}")
def detail(request: Request, scan_id: str, category: Category | None = None,
           severity: Severity | None = None, q: str = Query("", max_length=160),
           offset: int = Query(0, ge=0)):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        job = get_job(db, scan_id)
        scope = [ScanFinding.scan_id == scan_id]
        if category:
            scope.append(ScanFinding.category == category)
        breakdown = dict(db.execute(select(ScanFinding.severity, func.count()).where(*scope)
                                    .group_by(ScanFinding.severity)).all())
        manifest_cache = {}
        security = None
        if category == "security":
            payloads = db.scalars(select(ScanFinding.payload).where(*scope)).all()
            security = security_overview(finding_views(db, job, payloads, manifest_cache))
        if severity:
            scope.append(ScanFinding.severity == severity)
        if q:
            scope.append(or_(*(func.lower(column).contains(q.lower(), autoescape=True)
                               for column in (ScanFinding.file, ScanFinding.rule))))
        count = db.scalar(select(func.count()).select_from(ScanFinding).where(*scope))
        findings = db.scalars(select(ScanFinding.payload).where(*scope)
                              .order_by(ScanFinding.file, ScanFinding.fingerprint).offset(offset).limit(40)).all()
        return {**summary(db, job), "breakdown": breakdown, "matches": count,
                "findings": list(finding_views(db, job, findings, manifest_cache)), "security": security}


@router.get("/{scan_id}/metrics")
def metrics(request: Request, scan_id: str, offset: int = Query(0, ge=0)):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        job = get_job(db, scan_id)
        query = select(ScanMetric.payload).where(ScanMetric.scan_id == scan_id)
        overview = metric_overview(db.scalars(query.execution_options(yield_per=20))) if offset == 0 else None
        return {"processed": job.processed, "metrics_version": "1", "overview": overview,
                "files": db.scalars(query.order_by(ScanMetric.file).offset(offset).limit(20)).all()}


def markdown_text(value):
    return "".join(f"&#{ord(char)};" if char in "<>&`*_~[]|\\#!@:" else char
                   for char in str(value).replace("\r", " ").replace("\n", " "))


@router.get("/{scan_id}/report/{format}")
def report(request: Request, scan_id: str, format: Literal["json", "markdown", "pdf", "csv"]):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        job = get_job(db, scan_id)
        if job.status in scan_jobs.ACTIVE:
            raise HTTPException(409, "Wait for the scan to finish before exporting")
        payloads = db.scalars(
            select(ScanFinding.payload).where(ScanFinding.scan_id == scan_id)
            .order_by(ScanFinding.category, ScanFinding.file, ScanFinding.fingerprint)).all()
        findings = sorted(finding_views(db, job, payloads, {}), key=priority)
        overview = metric_overview(db.scalars(select(ScanMetric.payload).where(
            ScanMetric.scan_id == scan_id).execution_options(yield_per=20)))
        history = db.execute(select(ScanJob.id, ScanJob.status, ScanJob.created_at).where(
            ScanJob.import_id == job.import_id).order_by(ScanJob.created_at.desc()).limit(10)).all()
        ai_rows = db.scalars(select(AssistantResponse).where(AssistantResponse.scan_id == job.id,
                             AssistantResponse.import_id == job.import_id)
                             .order_by(AssistantResponse.created_at.desc()).limit(50)).all()
        reviews = []
        for row in ai_rows:
            item = row.payload
            reviews.append({**{key: item[key] for key in ("answer", "root_causes", "remediation", "verification",
                                                         "provider", "model", "finding_id")},
                            "citations": [{key: ref[key] for key in ("file", "start_line", "end_line")}
                                          for ref in item["citations"]],
                            "patch_state": ("approved" if row.approved else "proposed") if item["patch"] else None})
        data = {"schema_version": 2, "scan": summary(db, job), "findings": findings, "ai_reviews": reviews,
                "history": [{"id": row.id, "status": row.status, "created_at": row.created_at.isoformat()} for row in history],
                "counts": dict(Counter(item["severity"] for item in findings)), "quality_metrics": overview,
                "security": security_overview(item for item in findings if item["category"] == "security")}
        if result := report_data(db, job.import_id):
            data["intelligence"] = result
        data["verification"] = verification.dossier(db, job.import_id, job, include_report=True)
        data["defect_risk"] = defect_risk.rankings(get_settings().defect_risk_dir, db.get(RepositoryImport, job.import_id))
    if format == "json":
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="repoguard-scan.json"'})
    if format == "csv":
        return csv_report(data)
    if format == "pdf":
        return pdf_report(data)
    scan = data["scan"]
    verification_data = data["verification"]
    lines = ["# RepoGuard scan", "", f"Repository: {markdown_text(scan['repository'] or scan['source_kind'])}",
             f"Status: {scan['status']}", f"Snapshot: {scan['snapshot']}",
             f"Files processed: {scan['processed']} / {scan['total']}",
             "Completion records processing progress. Coverage and findings determine what was verified.",
             "Findings by severity: " + (", ".join(f"{level} {count}" for level, count in data["counts"].items()) or "none"),
             "", "## Coverage", ""]
    lines.extend(f"- {tool}: {state}" for tool, state in sorted(scan["coverage"]["tools"].items()))
    for group in ("quality", "builtin_security"):
        lines.append(f"- {group.replace('_', ' ')}: {markdown_text(json.dumps(scan['coverage'][group], sort_keys=True))}")
    lines.extend([f"- Entries skipped by ingestion: {scan['coverage']['ingest_skipped']}",
                  f"- Finding limit reached: {scan['coverage']['findings_limited']}"])
    dependency_coverage = scan["coverage"].get("dependency") or {}
    if dependency_coverage.get("osv_checked") is not None and dependency_coverage.get("candidate_entries") is not None:
        lines.append(f"- OSV checked {dependency_coverage['osv_checked']} / {dependency_coverage['candidate_entries']} supported package versions.")
    lines.extend(f"- {markdown_text(reason)}" for reason in (dependency_coverage.get("reasons") or []))
    if scan["coverage"]["dependency_details"] == "UNVERIFIED":
        lines.append("- Dependency coverage details are incomplete or were not recorded (UNVERIFIED).")
    lines.extend(["", "## Requirements and testing", ""])
    for section, title, file, start, end, _, state, evidence, _, _ in verification.report_rows(verification_data):
        label = f"{section} / {title}"
        if file:
            label = f"{markdown_text(label)} ({markdown_text(file)}:{start or '?'}-{end or '?'})"
        else:
            label = markdown_text(label)
        lines.append(f"- {label} **`{state}`** {markdown_text(evidence)}".rstrip())
    lines.extend(["", "## Commit defect risk", ""])
    for section, title, _, _, _, _, state, evidence, _, _ in defect_risk.report_rows(data["defect_risk"]):
        label = f"{section} / {title}" if section != "Commit defect risk" else title
        lines.append(f"- {markdown_text(label)} **`{state}`** {markdown_text(evidence)}")
    lines.extend(["", "## Quality metrics", ""])
    lines.extend(f"- {key.replace('_', ' ')}: {value if value is not None else 'Unavailable'}"
                 for key, value in data["quality_metrics"].items())
    lines.extend(["", "## Findings", ""])
    if not findings:
        lines.append("No findings recorded for this scan.")
    for item in findings:
        lines.extend([f"### {markdown_text(item['title'])} ({item['severity']})",
                      f"{markdown_text(item['file'])} | lines {item['start_line'] or 'unknown'}-{item['end_line'] or 'unknown'}"
                      f" | {item['verification_status']} | {item['confidence']} confidence",
                      f"Rule: {markdown_text(item['rule_id'])}"])
        if measurement := item.get("measurement"):
            lines.append(f"Measurement: {measurement['value']} {measurement['unit']} (threshold: {measurement['threshold']})")
        if dependency := item.get("dependency"):
            lines.extend(f"{label}: {markdown_text(', '.join(value) if isinstance(value, list) else value or 'Unavailable')}"
                         for label, value in (("Dependency", dependency.get("package")),
                                              ("Installed version", dependency.get("installed_version")),
                                              ("Advisory fixes", dependency.get("fixed_versions") or None),
                                              ("Advisories", dependency.get("advisories") or None),
                                              ("Weaknesses", dependency.get("cwe") or None)))
        lines.extend(["", f"Evidence: {markdown_text(item['evidence'])}", "", markdown_text(item["explanation"]),
                      "", f"Impact: {markdown_text(item['impact'])}",
                      "", f"Remediation: {markdown_text(item['remediation'])}", ""])
    if result := data.get("intelligence"):
        lines.extend(markdown_intelligence(result))
    lines.extend(["", "## Snapshot scan history", ""])
    lines.extend(f"- {row['created_at']} | {row['status']} | {row['id']}" for row in data["history"])
    if reviews:
        lines.extend(["", "## Unverified AI reviews", ""])
        for item in reviews:
            lines.extend([f"### {markdown_text(item['finding_id'] or 'Repository review')}", "",
                          markdown_text(item["answer"]), ""])
            lines.extend(f"- Possible root cause: {markdown_text(text)}" for text in item["root_causes"])
            lines.extend(f"- Remediation {i}: {markdown_text(text)}" for i, text in enumerate(item["remediation"], 1))
            lines.extend(f"- Citation {markdown_text(ref['file'])}:{ref['start_line'] or '?'}-{ref['end_line'] or '?'}"
                         for ref in item["citations"])
    return PlainTextResponse("\n".join(lines), media_type="text/markdown",
                             headers={"Content-Disposition": 'attachment; filename="repoguard-scan.md"'})
