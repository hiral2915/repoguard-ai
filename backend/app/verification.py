"""Deterministic snapshot verification and quality-gate evaluation."""
from collections import defaultdict
from pathlib import PurePosixPath
import re

from sqlalchemy import select

from .models import (AssistantResponse, IntelligenceRun, IsolatedTestRun, RepositoryFile, RequirementRevision,
                     ScanFinding, ScanJob, VerificationPolicy)
from .test_runner import supports

POLICY = {"require_scan": True, "require_requirements": True, "required_tools": [],
          "blocking_severities": ["critical", "high"]}
TEST_NAMES = re.compile(r"(?:^test(?:_|\.)|_test\.[^.]+$|[.-](?:test|spec)\.[^.]+$|"
                        r"(?:Tests?|Spec)\.(?:java|kt|cs|swift|php|rb)$)", re.I)


def is_test(path):
    parts = PurePosixPath(path).parts
    return bool(TEST_NAMES.search(parts[-1]) or
                set(part.lower() for part in parts[:-1]) & {"test", "tests", "__tests__", "spec", "specs"})


def location(file, start, end):
    return {"file": file, "start_line": start, "end_line": end}


def discovery(db, import_id):
    rows = db.execute(select(RepositoryFile.path, RepositoryFile.language, RepositoryFile.analysis)
                      .where(RepositoryFile.import_id == import_id).order_by(RepositoryFile.path))
    for file, language, analysis in rows:
        if not is_test(file):
            continue
        symbols = [symbol for symbol in analysis.get("symbols", [])
                   if re.match(r"(?i)^test", symbol["name"])]
        yield {"file": file, "language": language, "execution": "SUPPORTED" if supports(file) else "NOT_SUPPORTED",
               "locations": [{**location(file, symbol["start_line"], symbol["end_line"]), "name": symbol["name"]}
                             for symbol in symbols[:25]],
               "parse": analysis.get("parse", "UNVERIFIED")}


def active_revisions(db, import_id):
    rows = list(db.scalars(select(RequirementRevision).where(RequirementRevision.import_id == import_id)
                           .order_by(RequirementRevision.id)))
    superseded = {row.previous_id for row in rows}
    return rows, [row for row in rows if row.id not in superseded]


def run_view(run):
    return {"id": run.id, "criterion": run.criterion, "status": run.status, **run.payload,
            "created_at": run.created_at.isoformat(),
            "reviewed_at": run.reviewed_at.isoformat() if run.reviewed_at else None}


def requirement_view(row, runs):
    criteria = []
    for position, criterion in enumerate(row.payload["criteria"]):
        latest = next((run for run in runs if run.criterion == position), None)
        target = criterion.get("target")
        if target and target["status"] == "MISSING":
            implementation = "PARTIAL" if criterion["code"] else "MISSING"
        elif target and target["status"] == "UNVERIFIED":
            implementation = "UNVERIFIED"
        elif not criterion["code"]:
            implementation = "MISSING"
        elif not criterion["tests"]:
            implementation = "PARTIAL"
        else:
            implementation = "UNVERIFIED"
        status = "UNVERIFIED"
        if row.approved_at and latest and latest.reviewed_at:
            if latest.status == "FAILED":
                status = "FAILED"
            elif (latest.status == "PASSED" and criterion["code"] and criterion["tests"]
                  and (not target or target["status"] == "FOUND")):
                status, implementation = "PASSED", "VERIFIED"
        criteria.append({**criterion, "implementation": implementation, "status": status,
                         "latest_run": run_view(latest) if latest else None})
    coverage = {criterion["implementation"] for criterion in criteria}
    implementation = ("MISSING" if coverage == {"MISSING"} else
                      "PARTIAL" if coverage & {"MISSING", "PARTIAL"} else
                      "VERIFIED" if coverage == {"VERIFIED"} else "UNVERIFIED")
    return {"id": row.id, "previous_id": row.previous_id, "version": row.version, **row.payload,
            "approval_status": "APPROVED" if row.approved_at else "DRAFT",
            "approved_at": row.approved_at.isoformat() if row.approved_at else None,
            "criteria": criteria, "implementation": implementation,
            "runs": [run_view(run) for run in runs[:20]]}


def gate(requirements, policy, job, confirmed):
    failures, gaps = [], []
    if confirmed:
        failures.append(f"{len(confirmed)} confirmed blocking security findings")
    if policy["require_scan"] and not job:
        gaps.append("Completed scan required")
    if job and (job.status != "completed" or job.coverage.get("findings_limited")
                or job.coverage.get("ingest_skipped") or any(
                    (job.coverage.get(group) or {}).get(state)
                    for group in ("quality", "builtin_security") for state in ("ERROR", "UNVERIFIED")
                )):
        gaps.append("Scan or ingestion coverage is incomplete")
    for tool in policy["required_tools"]:
        if not job or job.coverage.get("tools", {}).get(tool) != "PASSED":
            gaps.append(f"Mandatory check {tool} lacks passing evidence")
    mandatory = [row for row in requirements if row["mandatory"]]
    if policy["require_requirements"] and not mandatory:
        gaps.append("At least one mandatory requirement is required")
    for row in requirements:
        for position, criterion in enumerate(row["criteria"], 1):
            name = " ".join(row["requirement"].split())
            name = name if len(name) <= 100 else name[:97] + "…"
            label = f"“{name}” (criterion {position})"
            latest = criterion["latest_run"]
            if criterion["status"] == "FAILED":
                failures.append(f"{label} has a reviewed regression failure")
            elif latest and latest["status"] == "FAILED":
                gaps.append(f"{label} has an assertion failure awaiting review")
            elif row["mandatory"] and criterion["status"] != "PASSED":
                gaps.append(f"{label} lacks approved passing evidence")
    if not policy["require_scan"] and not mandatory and not policy["required_tools"] and not job:
        gaps.append("No mandatory checks have evidence")
    return {"status": "FAIL" if failures else "REVIEW_REQUIRED" if gaps else "PASS",
            "failures": failures, "gaps": gaps, "scan_id": job.id if job else None}


def test_proposals(db, import_id):
    rows = db.scalars(select(AssistantResponse).where(
        AssistantResponse.import_id == import_id, AssistantResponse.scan_id.is_(None))
        .order_by(AssistantResponse.created_at.desc(), AssistantResponse.id).execution_options(yield_per=50))
    for row in rows:
        item = row.payload
        # Previously saved T06 proposals use the same cache table without a kind field.
        if not item.get("tests") or item.get("verification") != "UNVERIFIED_AI":
            continue
        yield {"id": row.id, "kind": "BEHAVIORAL_SCENARIO", "executable": False,
               "created_at": row.created_at.isoformat(),
               **{key: item[key] for key in ("tests", "verification", "provider", "model")},
               "citations": [{key: ref[key] for key in ("file", "start_line", "end_line")}
                             for ref in item["citations"]]}


def dossier(db, import_id, job=None, *, include_tests=False, include_report=False):
    rows, current = active_revisions(db, import_id)
    runs = defaultdict(list)
    run_revisions = rows if include_report else current
    if run_revisions:
        query = (select(IsolatedTestRun).where(IsolatedTestRun.requirement_id.in_([row.id for row in run_revisions]))
                 .order_by(IsolatedTestRun.created_at.desc(), IsolatedTestRun.id.desc()))
        for run in db.scalars(query):
            runs[run.requirement_id].append(run)
    requirements = [requirement_view(row, runs[row.id]) for row in current]
    policy_row = db.get(VerificationPolicy, import_id)
    policy = policy_row.payload if policy_row else POLICY
    if job is None:
        job = db.scalar(select(ScanJob).where(ScanJob.import_id == import_id)
                        .order_by(ScanJob.created_at.desc(), ScanJob.id.desc()).limit(1))
    confirmed = []
    if job:
        confirmed = [item for item in db.scalars(select(ScanFinding.payload).where(
            ScanFinding.scan_id == job.id, ScanFinding.category == "security",
            ScanFinding.severity.in_(policy["blocking_severities"]))) if item["verification_status"] == "CONFIRMED"]
    data = {"requirements": requirements, "policy": policy,
            "gate": gate(requirements, policy, job, confirmed),
            "coverage": "UNVERIFIED", "discovery": "HEURISTIC",
            "coverage_reason": "No instrumentation or independent reference coverage was recorded",
            "traceability_note": "Missing and partial reflect declared targets and recorded evidence"}
    if include_tests or include_report:
        data["revision_history"] = [requirement_view(row, runs[row.id]) for row in
                                    sorted(rows, key=lambda row: (row.version, row.id)) if row not in current]
    if include_report:
        data["test_proposals"] = list(test_proposals(db, import_id))
    if include_tests:
        tests = list(discovery(db, import_id))
        mapped = {link["file"] for row in requirements for criterion in row["criteria"] for link in criterion["tests"]}
        index = db.get(IntelligenceRun, import_id)
        data.update(tests=tests, unmapped_tests=sum(test["file"] not in mapped for test in tests),
                    retrieval_ready=bool(index and index.status == "completed"))
    return data


def report_rows(data):
    decision = data["gate"]
    yield ("Verification", "Quality gate", "", "", "", "", decision["status"], "", "", "")
    for key, state in (("failures", "FAIL"), ("gaps", "REVIEW_REQUIRED")):
        for reason in decision[key]:
            yield ("Verification", "Gate reason", "", "", "", "", state, reason, "", "")
    yield ("Testing", "Runtime coverage", "", "", "", "", data["coverage"], data["coverage_reason"], "", "")
    current_ids = {row["id"] for row in data["requirements"]}
    for row in data["requirements"] + data.get("revision_history", []):
        section = "Requirement" if row["id"] in current_ids else "Revision history"
        title = f"{row['requirement']} (v{row['version']})"
        yield (section, title, "", "", "", "", row["approval_status"],
               f"{row['implementation']} · {row['approved_at'] or 'Awaiting human approval'}", "", "")
        for number, criterion in enumerate(row["criteria"], 1):
            yield ("Criterion", f"{number}. {criterion['expected']}", "", "", "", "", criterion["status"],
                   criterion["implementation"], "", "")
            if target := criterion.get("target"):
                location = criterion.get("target_evidence") or {}
                yield ("Implementation target", target["symbol"], target["file"],
                       location.get("start_line", ""), location.get("end_line", ""), "", target["status"],
                       target["reason"], "", "")
            for key in ("code", "tests"):
                for link in criterion[key]:
                    yield ("Traceability", key, link["file"], link["start_line"], link["end_line"], "",
                           criterion["implementation"], link["snippet"], "", "")
            if run := criterion["latest_run"]:
                link = run["test"]
                yield ("Test run", run["id"], link["file"], link["start_line"], link["end_line"], "",
                       run["status"], run["actual"], "", "")
    for proposal in data.get("test_proposals", []):
        model = f"{proposal['provider']} / {proposal['model']}"
        yield ("AI test proposal", model, "", "", "", "", proposal["verification"],
               "Behavioral scenarios. Executable test: no.", "", "")
        for position, scenario in enumerate(proposal["tests"], 1):
            yield ("Behavioral scenario", f"{position}. {model}", "", "", "", "", proposal["verification"],
                   scenario, "", "")
        for ref in proposal["citations"]:
            yield ("Proposal citation", model, ref["file"], ref["start_line"], ref["end_line"],
                   "", proposal["verification"], "", "", "")
