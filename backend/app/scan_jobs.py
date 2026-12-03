"""Single-worker local scanning job. Reads only persisted T02 snapshot bytes."""
from collections import Counter
from pathlib import PurePosixPath
from threading import BoundedSemaphore
from time import monotonic
from uuid import uuid4

from sqlalchemy import case, inspect, select, update
from sqlalchemy.orm import Session

from . import dependency_checks, qualityguard, secureguard, tool_scans
from .config import get_settings
from .db import engine
from .models import RepositoryFile, RepositoryImport, ScanFinding, ScanJob, ScanMetric

slots = BoundedSemaphore(1)
ACTIVE = ("queued", "running")
MAX_FINDINGS = 5000


def recover():
    if inspect(engine).has_table(ScanJob.__tablename__):
        with Session(engine) as db:
            db.execute(update(ScanJob).where(ScanJob.status.in_(ACTIVE)).values(
                status="failed", error="Scan was interrupted. Start a new scan.",
            ))
            db.commit()


def create(import_id, options):
    with Session(engine) as db:
        source = db.get(RepositoryImport, import_id)
        if not source or source.status != "completed" or not source.snapshot:
            return None
        scan_id = uuid4().hex
        db.add(ScanJob(id=scan_id, import_id=source.id, snapshot=source.snapshot, status="queued",
                       processed=0, total=source.indexed, cancel_requested=False, options=options,
                       coverage={"quality": {}, "builtin_security": {}, "tools": {},
                                 "findings_limited": False, "ingest_skipped": source.skipped}))
        db.commit()
        return scan_id


def run(scan_id):
    deadline = monotonic() + 180
    seen = set()
    quality, security = Counter(), Counter()
    tools = dict.fromkeys(("semgrep", "gitleaks", "trivy", "osv", "registry"), "UNVERIFIED")
    dependency_coverage = {}
    limited = False
    no_more_findings = False

    def cancelled():
        with Session(engine) as db:
            return bool(db.scalar(select(ScanJob.cancel_requested).where(ScanJob.id == scan_id)))

    def stop():
        return monotonic() >= deadline or cancelled()

    def save(db, snapshot, findings):
        nonlocal limited, no_more_findings
        if no_more_findings:
            return
        for item in findings:
            fingerprint = item["id"]
            if fingerprint in seen:
                continue
            if len(seen) >= MAX_FINDINGS:
                limited = no_more_findings = True
                break
            seen.add(fingerprint)
            item["snapshot"] = snapshot
            db.add(ScanFinding(scan_id=scan_id, fingerprint=fingerprint, category=item["category"],
                               severity=item["severity"], file=item["file"], rule=item["rule_id"],
                               payload=item))

    def source_rows(import_id, after):
        query = select(RepositoryFile.path, RepositoryFile.language, RepositoryFile.data,
                       RepositoryFile.analysis).where(RepositoryFile.import_id == import_id)
        if after is not None:
            query = query.where(RepositoryFile.path > after)
        with Session(engine) as db:
            return db.execute(query.order_by(RepositoryFile.path).limit(12)).all()

    def coverage(initial):
        return {**initial, "quality": dict(quality), "builtin_security": dict(security),
                "tools": tools.copy(), "findings_limited": limited, "dependency": dependency_coverage.copy()}

    try:
        with Session(engine) as db:
            job = db.get(ScanJob, scan_id)
            job.status = "running"
            db.commit()
            import_id, snapshot, options, initial = job.import_id, job.snapshot, job.options, job.coverage
        processed, after = 0, None
        entries, unsupported = [], 0
        npm_manifests, npm_locks = set(), set()
        settings = get_settings()
        images = {tool: getattr(settings, f"{tool}_image") for tool in tool_scans.COMMANDS}
        staged = []
        while not stop():
            rows = source_rows(import_id, after)
            if not rows:
                break
            with Session(engine) as db:
                for path, lang, data, index in rows:
                    metrics, hints, quality_status = qualityguard.analyze(path, lang, data, index, options["thresholds"])
                    risks, security_status = secureguard.analyze(path, lang, data)
                    quality[quality_status] += 1
                    security[security_status] += 1
                    db.add(ScanMetric(scan_id=scan_id, file=path, payload=metrics))
                    save(db, snapshot, hints)
                    save(db, snapshot, risks)
                    coordinates, missing = dependency_checks.coordinates(path, data)
                    manifest = PurePosixPath(path)
                    if manifest.name == "package.json":
                        npm_manifests.add(manifest.parent)
                        missing = 0
                    if manifest.name in {"package-lock.json", "npm-shrinkwrap.json"} and (coordinates or not missing):
                        npm_locks.add(manifest.parent)
                    available = max(0, 500 - len(entries))
                    entries.extend((*item[:3], path, item[3]) for item in coordinates[:available])
                    unsupported += missing + max(0, len(coordinates) - available)
                    if any(images.values()):
                        staged.append((path, data))
                    processed += 1
                    after = path
                    if monotonic() >= deadline:
                        break
                db.execute(update(ScanJob).where(ScanJob.id == scan_id).values(
                    processed=processed, coverage=coverage(initial)))
                db.commit()
        if not stop():
            unsupported += len(npm_manifests - npm_locks)
            external, status = dependency_checks.scan(
                entries, options["dependency_lookup"], unsupported, stop, dependency_coverage)
            tools.update(status)
            with Session(engine) as db:
                save(db, snapshot, external)
                db.commit()
        if not stop():
            external, status = tool_scans.scan(scan_id, staged, images, settings.semgrep_rules, stop)
            tools.update(status)
            with Session(engine) as db:
                save(db, snapshot, external)
                db.commit()
        with Session(engine) as db:
            timed_out = monotonic() >= deadline
            db.execute(update(ScanJob).where(ScanJob.id == scan_id).values(
                status=case((ScanJob.cancel_requested, "cancelled"), else_="failed" if timed_out else "completed"),
                error=case((ScanJob.cancel_requested, None), else_="Scan exceeded the time limit.") if timed_out else None,
                coverage=coverage(initial),
            ))
            db.commit()
    except Exception:
        with Session(engine) as db:
            db.execute(update(ScanJob).where(ScanJob.id == scan_id).values(
                status="failed", error="Scan failed. Persisted results may be partial.",
            ))
            db.commit()
    finally:
        slots.release()
