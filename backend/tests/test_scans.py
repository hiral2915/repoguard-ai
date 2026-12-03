from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.orm import Session

from app import context_jobs, dependency_checks, qualityguard, scan_jobs, tool_scans
from app.api import repositories
from app.db import Base, make_engine
from app.findings import finding
from app.main import app
from app.models import ScanFinding, ScanJob

from .test_ingestion import make_zip

FIXTURES = Path(__file__).parent / "fixtures" / "t03"
SCANS = "/api/scans"


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'scans.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(repositories, "engine", engine)
    monkeypatch.setattr(scan_jobs, "engine", engine)
    monkeypatch.setattr(context_jobs, "engine", engine)
    monkeypatch.setattr(tool_scans.shutil, "which", lambda _: None)

    async def loopback(scope, receive, send):
        await app(dict(scope, client=("127.0.0.1", 50000)), receive, send)

    with TestClient(loopback, base_url="http://127.0.0.1") as client:
        yield client
    engine.dispose()


def import_fixture(client, name):
    files = [(path.name, path.read_bytes()) for path in (FIXTURES / name).iterdir()]
    upload = client.post("/api/repositories/imports/zip", params={"filename": f"{name}.zip"},
                         headers={"Content-Type": "application/zip"}, content=make_zip(*files))
    assert upload.status_code == 202
    return upload.json()["id"]


def test_persisted_scan_filters_metrics_and_exports(client):
    import_id = import_fixture(client, "defects")
    started = client.post(SCANS, json={"import_id": import_id, "thresholds": {"cyclomatic": 2}})
    assert started.status_code == 202
    url = f"{SCANS}/{started.json()['id']}"
    detail = client.get(url).json()
    assert detail["status"] == "completed"
    assert detail["repository"] == "defects"
    assert detail["processed"] == detail["total"] == 3
    assert detail["coverage"]["tools"]["semgrep"] == "UNAVAILABLE"
    assert detail["coverage"]["tools"]["osv"] == "UNVERIFIED"
    assert detail["coverage"]["quality"] == {"PASSED": 2, "NOT_SUPPORTED": 1}
    assert {"credential-literal", "floating-latest", "shell-enabled",
            "cyclomatic", "swallowed-exception"} == {f["rule_id"] for f in detail["findings"]}
    assert len({f["id"] for f in detail["findings"]}) == len(detail["findings"])
    assert all(f["snapshot"] == detail["snapshot"] for f in detail["findings"])
    matches = client.get(url, params={"category": "security", "severity": "high", "q": "source.py"}).json()
    assert matches["matches"] == 2
    assert client.get(url, params={"q": "%"}).json()["matches"] == 0
    metrics = {f["file"]: f for f in client.get(url + "/metrics").json()["files"]}
    assert metrics["source.js"]["functions"][0]["cyclomatic"] == 4
    assert metrics["source.py"]["functions"][0]["cyclomatic"] == 4
    assert metrics["source.py"]["maintainability"] is not None
    for fmt in ("json", "markdown"):
        artifact = client.get(f"{url}/report/{fmt}")
        assert artifact.status_code == 200
        assert "attachment" in artifact.headers["Content-Disposition"]
        assert "synthetic-fixture-810473" not in artifact.text
        assert "REDACTED" in artifact.text
    assert client.get(SCANS, params={"import_id": import_id}).json()[0]["id"] == detail["id"]
    overview = client.get(url + "/metrics").json()["overview"]
    assert overview["mean_cyclomatic"] == 4 and overview["callables"] == 2
    assert overview["eligible"] == 1 and overview["documented"] == 0
    threshold = next(f for f in detail["findings"] if f["rule_id"] == "cyclomatic")
    assert threshold["measurement"] == {"value": 4, "threshold": 2, "unit": "count"}


def test_clean_fixture_and_unsupported_metrics(client):
    import_id = import_fixture(client, "clean")
    scan_id = client.post(SCANS, json={"import_id": import_id}).json()["id"]
    url = f"{SCANS}/{scan_id}"
    assert client.get(url).json()["findings"] == []
    metrics = {f["file"]: f for f in client.get(url + "/metrics").json()["files"]}
    assert metrics["source.py"]["documentation"] == {"eligible": 1, "documented": 1}
    assert "complexity" in metrics["Dockerfile"]["unsupported"]
    assert metrics["source.ts"]["functions"][0]["cyclomatic"] == 1


def test_cancellation_persists_and_recovery(client):
    import_id = import_fixture(client, "clean")
    options = {"thresholds": qualityguard.DEFAULTS, "dependency_lookup": False}
    scan_id = scan_jobs.create(import_id, options)
    assert client.post(f"{SCANS}/{scan_id}/cancel").status_code == 200
    assert scan_jobs.slots.acquire(blocking=False)
    scan_jobs.run(scan_id)
    assert client.get(f"{SCANS}/{scan_id}").json()["status"] == "cancelled"
    interrupted = scan_jobs.create(import_id, options)
    scan_jobs.recover()
    with Session(scan_jobs.engine) as db:
        assert db.get(ScanJob, interrupted).status == "failed"


def test_osv_confirmation_registry_outage_and_opt_in(monkeypatch):
    original = httpx.Client
    seen = []

    def respond(request):
        seen.append(request)
        if request.url.host == "api.osv.dev":
            if request.method == "POST":
                return httpx.Response(200, json={"results": [{"vulns": [{"id": "GHSA-fixture"}, {"id": "PYSEC-fixture"}]}]})
            return httpx.Response(200, json={
                "id": request.url.path.rsplit("/", 1)[-1], "aliases": ["CVE-fixture"],
                "database_specific": {"cwe_ids": ["CWE-20"], "severity": "HIGH"},
                "affected": [{"package": {"ecosystem": "PyPI", "name": "example-dependency"},
                              "ranges": [{"type": "ECOSYSTEM", "events": [{"fixed": "1.1"}]}]}],
            })
        return httpx.Response(503)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs))
    entries = [("PyPI", "example-dependency", "1.0", "requirements.txt", 1)]
    assert dependency_checks.scan(entries, False, 0, lambda: False)[0] == []
    assert seen == []
    findings, coverage = dependency_checks.scan(entries, True, 0, lambda: False)
    assert [(item["rule_id"], item["verification_status"]) for item in findings] == [
        ("osv:CVE-fixture", "CONFIRMED"),
    ]
    assert coverage == {"osv": "PASSED", "registry": "UNVERIFIED"}
    assert [r.url.host for r in seen] == ["api.osv.dev"] * 3 + ["pypi.org"]
    assert b"requirements.txt" not in seen[0].content
    assert findings[0]["dependency"]["fixed_versions"] == ["1.1"]
    assert findings[0]["dependency"]["cwe"] == ["CWE-20"]
    assert findings[0]["severity"] == "high"
    details = {}
    findings, coverage = dependency_checks.scan(entries, True, 2, lambda: False, details)
    assert findings[0]["verification_status"] == "CONFIRMED"
    assert coverage["osv"] == "UNVERIFIED"
    assert details["osv_checked"] == 1 and details["unsupported_entries"] == 2
    assert any("unsupported" in reason for reason in details["reasons"])


def test_legacy_dependency_location_and_report_contents(client):
    upload = client.post("/api/repositories/imports/zip", params={"filename": "legacy.zip"},
                         headers={"Content-Type": "application/zip"},
                         content=make_zip(("requirements.txt", "example-dependency==1.0\n")))
    scan_id = client.post(SCANS, json={"import_id": upload.json()["id"]}).json()["id"]
    legacy = finding("security", "osv:CVE-fixture", "requirements.txt", "dependency", 1, 1,
                     "Exact version matched", "Matched advisory", "Review impact", "Upgrade",
                     detector="osv", status="CONFIRMED")
    with Session(scan_jobs.engine) as db:
        db.add(ScanFinding(scan_id=scan_id, fingerprint=legacy["id"], category="security",
                           severity=legacy["severity"], file=legacy["file"], rule=legacy["rule_id"],
                           payload=legacy))
        db.commit()
    url = f"{SCANS}/{scan_id}"
    security = client.get(url, params={"category": "security"}).json()["security"]
    assert security["affected_dependencies"] == 1
    version = security["dependencies"][0]["dependency"]
    assert version["package"] == "example-dependency" and version["installed_version"] == "1.0"
    assert version["fixed_versions"] == []
    report = client.get(url + "/report/json").json()
    assert report["quality_metrics"]["files"] == 1
    assert report["security"]["confirmed"] == 1
    markdown = client.get(url + "/report/markdown").text
    assert "Installed version: 1.0" in markdown and "Advisory fixes: Unavailable" in markdown
    assert "Public dependency lookup was disabled" in markdown


@pytest.mark.parametrize("legacy", [{}, {"dependency": None}, {"dependency": {"osv_checked": 1}},
                                   {"dependency": {"osv_checked": 1, "candidate_entries": 2, "reasons": None}}])
def test_legacy_dependency_coverage_in_dashboards_and_exports(client, legacy):
    upload = client.post("/api/repositories/imports/zip", headers={"Content-Type": "application/zip"},
                         content=make_zip(("source.py", "def add_one(x):\n    return x + 1\n")))
    scan_id = client.post(SCANS, json={"import_id": upload.json()["id"]}).json()["id"]
    with Session(scan_jobs.engine) as db:
        job = db.get(ScanJob, scan_id)
        job.coverage = {key: value for key, value in job.coverage.items() if key != "dependency"}
        job.coverage = {**job.coverage, **legacy, "tools": {**job.coverage["tools"], "osv": "PASSED"}}
        db.commit()
    url = f"{SCANS}/{scan_id}"
    for category in ("security", "quality"):
        coverage = client.get(url, params={"category": category}).json()["coverage"]
        assert coverage["dependency_details"] == "UNVERIFIED"
        assert coverage["tools"]["osv"] == "PASSED"
    report = client.get(url + "/report/json").json()
    assert report["scan"]["coverage"]["dependency_details"] == "UNVERIFIED"
    markdown = client.get(url + "/report/markdown")
    assert markdown.is_success and "Dependency coverage details are incomplete" in markdown.text
    assert ("OSV checked 1 / 2" in markdown.text) == ("candidate_entries" in (legacy.get("dependency") or {}))
    csv = client.get(url + "/report/csv")
    assert csv.is_success and "dependency_details" in csv.text and "UNVERIFIED" in csv.text
    pdf = client.get(url + "/report/pdf")
    assert pdf.is_success and pdf.content.startswith(b"%PDF-")


def test_dependency_coverage_counts_unpaired_manifests(client):
    upload = client.post("/api/repositories/imports/zip", headers={"Content-Type": "application/zip"},
                         content=make_zip(("app/package.json", "{}"),
                                          ("app/package-lock.json", '{"packages": {}}'),
                                          ("another/package.json", "{}")))
    scan_id = client.post(SCANS, json={"import_id": upload.json()["id"]}).json()["id"]
    coverage = client.get(f"{SCANS}/{scan_id}").json()["coverage"]
    assert coverage["dependency_details"] == "RECORDED"
    assert coverage["dependency"]["unsupported_entries"] == 1


def test_tool_evidence_omits_detector_output_secrets():
    payload = [{"File": "/snapshot/src.py", "RuleID": "generic-api-key", "StartLine": 2,
                "EndLine": 2, "Secret": "fixture-secret", "Match": "entire matching line"}]
    finding = tool_scans.translate("gitleaks", payload, {"src.py": 4})[0]
    assert finding["start_line"] == 2
    assert "REDACTED" in finding["evidence"]
    assert "fixture-secret" not in str(finding)
    assert tool_scans.translate("gitleaks", payload, {"other.py": 4}) == []


def test_semgrep_and_trivy_normalization():
    semgrep = {"results": [{"path": "/snapshot/src.py", "check_id": "reviewed-rule",
                            "start": {"line": 2}, "end": {"line": 3},
                            "extra": {"lines": "private source"}}]}
    result = tool_scans.translate("semgrep", semgrep, {"src.py": 3})[0]
    assert result["verification_status"] == "UNVERIFIED"
    assert result["end_line"] == 3 and "private source" not in str(result)
    trivy = {"Results": [{"Target": "package-lock.json",
                          "Vulnerabilities": [{"VulnerabilityID": "CVE-fixture"}],
                          "Misconfigurations": [{"ID": "CONFIG-fixture"}]}]}
    results = tool_scans.translate("trivy", trivy, {"package-lock.json": 3})
    assert [item["verification_status"] for item in results] == ["CONFIRMED", "UNVERIFIED"]


def test_subprocess_output_and_timeout_bounds(monkeypatch):
    monkeypatch.setattr(tool_scans, "MAX_OUTPUT", 1024)
    for source, timeout in (("print('x' * 4096)", 5), ("import time; time.sleep(5)", 0.1)):
        with pytest.raises(ValueError, match="timed out, or exceeded"):
            tool_scans.capture([sys.executable, "-c", source], lambda: False, timeout)
