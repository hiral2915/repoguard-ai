import os
import re
from base64 import a85decode
from html import unescape
from zlib import decompress

import pytest

from app import test_runner
from app import verification
from app import llm_providers
from app.api import assistant
from app.api import verification as verification_api
from app.db import engine
from app import context_jobs
from app.models import AssistantResponse
from sqlalchemy.orm import Session
from app.config import get_settings
from .test_context import client, start, upload

SOURCE = "def increment(value):\n    return value + 1\n"
UNIT = """import unittest
from logic import increment

class IncrementTest(unittest.TestCase):
    def test_increment(self):
        self.assertEqual(increment(2), 3)
"""
CODE = {"file": "logic.py", "start_line": 1, "end_line": 2}
TEST = {"file": "tests/test_logic.py", "start_line": 5, "end_line": 6}
APPROVE = {"approve": True}
DIVISION_REQUIREMENT = ("The calculator must handle division by zero gracefully and provide a meaningful "
                        "error message instead of crashing.")


def test_gemini_proposal_mode_schemas_and_invalid_output():
    criteria = verification_api.CriteriaDraft
    tests = verification_api.TestDraft
    validate = verification_api.validate_proposal
    assert set(verification_api.proposal_schema(criteria, 0)["required"]) == {"criteria", "ambiguities"}
    schema = verification_api.proposal_schema(tests, 2)
    assert schema["properties"]["citations"]["items"]["maximum"] == 2
    assert validate('{"criteria":["Show an error"],"ambiguities":[]}', criteria, 0)["criteria"]
    for raw in ('{"criteria":[', '{"criteria":["   "],"ambiguities":[]}',
                '{"criteria":["Show an error"],"ambiguities":[],"tests":[{"input":"2/0"}]}'):
        with pytest.raises(llm_providers.ProposalOutputError):
            validate(raw, criteria, 0)
    for citations in ('["1"]', '[3]', '[]'):
        with pytest.raises(llm_providers.ProposalOutputError):
            validate('{"tests":["Try 2/0"],"citations":' + citations + '}', tests, 2)
    with pytest.raises(llm_providers.ProposalOutputError, match="truncated"):
        llm_providers.validate_gemini_candidate({"candidates": [{"finishReason": "MAX_TOKENS"}]})


def test_live_gemini_proposals(client):
    if os.getenv("REPOGUARD_VERIFY_GEMINI") != "1":
        pytest.skip("Live Gemini verification requires opt-in")
    with Session(engine) as db:
        profile = assistant.profile(db)
    assert profile.provider == "gemini" and assistant.credential("gemini")
    assert client.post("/api/assistant/settings", json=profile.model_dump()).is_success
    import_id = upload(client, [("calculator.py", "def divide(a, b):\n"
                                "    if b == 0:\n        return 'Cannot divide by zero'\n    return a / b\n")])
    start(client, import_id)
    url = f"/api/verification/{import_id}/proposals"
    for mode, content in (("criteria", DIVISION_REQUIREMENT), ("tests", "calculator.py\n" + DIVISION_REQUIREMENT)):
        body = {"mode": mode, "text": content, "external_consent": True}
        result = client.post(url, json=body)
        assert result.status_code == 200, result.text
        payload = result.json()
        assert payload[mode] and payload["verification"] == "UNVERIFIED_AI"
        assert all(isinstance(item, str) for item in payload[mode])
        if mode == "tests":
            assert all(ref["file"] == "calculator.py" for ref in payload["citations"])
            assert payload["citations"]
        assert client.post(url, json=body).json() == payload


def snapshot(client, unit=UNIT):
    import_id = upload(client, [("logic.py", SOURCE), ("tests/test_logic.py", unit),
                                ("app.spec.ts", "export function testIncrement() { return 1; }")])
    return import_id, f"/api/verification/{import_id}"


def save(client, url, *, code=(), tests=(), previous_id=None, ambiguities=()):
    return client.post(url + "/requirements", json={"requirement": "Increment a value by one",
        "criteria": [{"expected": "increment(2) returns 3", "code": list(code), "tests": list(tests)}],
        "mandatory": True, "previous_id": previous_id, "ambiguities": list(ambiguities)})


def test_versioning_traceability_discovery_and_scope(client):
    import_id, url = snapshot(client)
    _, other = snapshot(client)
    draft = save(client, url, ambiguities=["What is the input domain?"]).json()
    assert draft["implementation"] == "MISSING"
    assert client.post(f"{url}/requirements/{draft['id']}/approve", json=APPROVE).status_code == 409
    assert client.post(f"{other}/requirements/{draft['id']}/approve", json=APPROVE).status_code == 404
    assert save(client, url, code=[{**CODE, "end_line": 3}]).status_code == 422
    assert save(client, url, code=[{**CODE, "file": "uncaptured.py"}]).status_code == 422
    partial = save(client, url, code=[CODE], previous_id=draft["id"]).json()
    assert partial["implementation"] == "PARTIAL"
    assert save(client, url, code=[CODE], previous_id=draft["id"]).status_code == 409
    mapped = save(client, url, code=[CODE], tests=[TEST], previous_id=partial["id"]).json()
    assert mapped["implementation"] == "UNVERIFIED"
    assert mapped["criteria"][0]["code"][0]["start_line"] == 1
    assert "def increment" in mapped["criteria"][0]["code"][0]["snippet"]
    assert client.post(f"{url}/requirements/{mapped['id']}/approve", json=APPROVE).is_success
    data = client.get(url).json()
    assert data["requirements"][0]["version"] == 3
    assert data["requirements"][0]["approved_at"]
    assert {row["id"] for row in data["revision_history"]} == {draft["id"], partial["id"]}
    assert {row["language"] for row in data["tests"]} == {"python", "typescript"}
    assert data["unmapped_tests"] == 1
    assert data["gate"]["status"] == "REVIEW_REQUIRED"
    assert client.post(url + "/evidence", json={"query": "increment"}).status_code == 409
    start(client, import_id)
    hits = client.post(url + "/evidence", json={"query": "increment"}).json()
    assert any(hit["file"] == "logic.py" and hit["start_line"] == 1 for hit in hits)
    assert client.post(url + "/proposals", json={"mode": "criteria", "text": "increment"}).status_code == 403
    assert client.get(url, headers={"Origin": "https://outside.example"}).status_code == 403


def test_execution_approval_and_unavailable_isolation(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "test_image", "")
    _, url = snapshot(client)
    row = save(client, url, code=[CODE], tests=[TEST]).json()
    endpoint = f"{url}/requirements/{row['id']}"
    assert client.post(endpoint + "/run", json={**APPROVE, "criterion": 0}).status_code == 409
    assert client.post(endpoint + "/approve", json=APPROVE).is_success
    assert client.post(endpoint + "/run", json={"approve": False, "criterion": 0}).status_code == 422
    result = client.post(endpoint + "/run", json={**APPROVE, "criterion": 0})
    assert result.status_code == 202
    assert result.json()["status"] == "UNAVAILABLE"
    assert client.post(f"{endpoint}/runs/{result.json()['id']}/review", json=APPROVE).status_code == 409
    data = client.get(url).json()
    assert data["requirements"][0]["criteria"][0]["latest_run"]["status"] == "UNAVAILABLE"
    assert data["gate"]["status"] == "REVIEW_REQUIRED"


def test_explicit_target_resolution_uses_captured_declarations(client):
    _, url = snapshot(client)
    target = {"file": "logic.py", "symbol": "increment"}
    criterion = {"expected": "increment(2) returns 3", "target": target}
    body = {"requirement": "Implement increment", "criteria": [criterion]}
    found = client.post(url + "/requirements", json=body).json()["criteria"][0]
    assert found["target"]["status"] == "FOUND"
    assert found["target_evidence"]["start_line"] == 1
    assert found["implementation"] == "PARTIAL"
    missing = client.post(url + "/requirements", json={**body, "criteria": [
        {**criterion, "target": {**target, "symbol": "other"}}
    ]}).json()["criteria"][0]
    assert missing["implementation"] == "MISSING"
    assert missing["target"]["status"] == "MISSING"
    assert missing["target_evidence"] is None
    custom = save(client, url, code=[TEST], tests=[CODE]).json()["criteria"][0]
    assert custom["code"][0]["file"] == TEST["file"]
    assert custom["tests"][0]["file"] == CODE["file"]


def test_gate_policy_and_reports(client):
    import_id, url = snapshot(client)
    assert client.post(url + "/policy", json={"require_requirements": False}).is_success
    scan = client.post("/api/scans", json={"import_id": import_id}).json()["id"]
    assert client.get(url).json()["gate"]["status"] == "PASS"
    _, other = snapshot(client)
    assert client.get(other, params={"scan_id": scan}).status_code == 404
    assert client.post(url + "/policy", json={"require_requirements": False, "required_tools": ["semgrep"]}).is_success
    assert save(client, url, code=[CODE], tests=[TEST]).is_success
    base = f"/api/scans/{scan}/report"
    data = client.get(base + "/json").json()["verification"]
    assert data["gate"]["status"] == "REVIEW_REQUIRED"
    assert data["coverage"] == "UNVERIFIED"
    for fmt in ("markdown", "csv"):
        report = client.get(base + "/" + fmt).text
        assert "Quality gate" in report
        assert "REVIEW_REQUIRED" in report
        assert "logic.py" in report
    assert client.get(base + "/pdf").content.startswith(b"%PDF")


def test_reports_preserve_approval_history_and_snapshot_proposals(client):
    import_id, url = snapshot(client)
    other_id, _ = snapshot(client)
    row = save(client, url, code=[CODE]).json()
    assert client.post(f"{url}/requirements/{row['id']}/approve", json=APPROVE).is_success
    revised = save(client, url, code=[CODE], tests=[TEST], previous_id=row["id"]).json()
    scenario = "Show <error> & keep [input](https://example.invalid) after `2 / 0`."
    with Session(context_jobs.engine) as db:
        for owner, marker in ((import_id, scenario), (other_id, "UNRELATED_PROPOSAL")):
            db.add(AssistantResponse(id=owner * 2, import_id=owner, approved=False, payload={
                "criteria": [], "ambiguities": [], "tests": [marker] + ["Preserve input. " * 35] * 7,
                "citations": [TEST], "provider": "gemini", "model": "fixture-gemini",
                "verification": "UNVERIFIED_AI",
            }))
        db.commit()
    # Each export opens a new session after the fixtures have been committed.
    scan = client.post("/api/scans", json={"import_id": import_id}).json()["id"]
    root = f"/api/scans/{scan}/report/"
    data = client.get(root + "json").json()["verification"]
    assert data["requirements"][0]["approval_status"] == "DRAFT"
    assert data["revision_history"][0]["approval_status"] == "APPROVED"
    assert data["revision_history"][0]["approved_at"]
    assert "Increment a value by one” (criterion 1)" in data["gate"]["gaps"][0]
    assert revised["id"] not in str(data["gate"])
    proposal, = data["test_proposals"]
    assert proposal["kind"] == "BEHAVIORAL_SCENARIO" and proposal["executable"] is False
    assert proposal["citations"] == [TEST]
    md = client.get(root + "markdown").text
    assert scenario not in md and scenario in unescape(md)
    csv = client.get(root + "csv").text
    pdf = client.get(root + "pdf").content
    assert len(re.findall(rb"/Type /Page\b", pdf)) > 1
    pdf_text = b"\n".join(decompress(a85decode(stream.strip(), adobe=True))
                           for stream in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
                           if stream.strip().endswith(b"~>")).decode("latin1")
    for content in (md, csv, pdf_text):
        for marker in ("APPROVED", "DRAFT", "fixture-gemini", "Behavioral scenario", "Proposal citation"):
            assert marker in content
        assert "UNRELATED_PROPOSAL" not in content


def test_gate_requires_review_of_runtime_evidence_and_blocks_confirmed_findings():
    policy = {**verification.POLICY, "require_scan": False}
    criterion = {"status": "UNVERIFIED", "latest_run": {"status": "FAILED"}}
    row = {"id": "fixture", "requirement": "Show calculator error", "mandatory": True, "criteria": [criterion]}
    assert verification.gate([row], policy, None, [])["status"] == "REVIEW_REQUIRED"
    criterion["status"] = "FAILED"
    assert verification.gate([row], policy, None, [])["status"] == "FAIL"
    criterion["status"] = "PASSED"
    criterion["latest_run"]["status"] = "PASSED"
    assert verification.gate([row], policy, None, [])["status"] == "PASS"
    assert verification.gate([row], policy, None, [{"verification_status": "CONFIRMED"}])["status"] == "FAIL"
    assert test_runner.has_credential(b'password = "synthetic-fixture-value"')
    assert not test_runner.has_credential(b'password = "example-value"')


@pytest.mark.parametrize(("expected_value", "run_status", "decision"), [(3, "PASSED", "PASS"), (4, "FAILED", "FAIL")])
def test_live_gvisor_requirement_validation(client, monkeypatch, expected_value, run_status, decision):
    image = os.getenv("REPOGUARD_TEST_IMAGE", "")
    if not image:
        pytest.skip("Trusted Docker/gVisor image not configured")
    assert test_runner.availability(image) is None
    monkeypatch.setattr(get_settings(), "test_image", image)
    _, url = snapshot(client, UNIT.replace("increment(2), 3", f"increment(2), {expected_value}"))
    row = save(client, url, code=[CODE], tests=[TEST]).json()
    endpoint = f"{url}/requirements/{row['id']}"
    assert client.post(url + "/policy", json={"require_scan": False}).is_success
    assert client.post(endpoint + "/approve", json=APPROVE).is_success
    assert client.post(endpoint + "/run", json={**APPROVE, "criterion": 0}).status_code == 202
    data = client.get(url).json()
    run = data["requirements"][0]["criteria"][0]["latest_run"]
    assert run["status"] == run_status, run
    assert data["gate"]["status"] == "REVIEW_REQUIRED"
    assert client.post(f"{endpoint}/runs/{run['id']}/review", json=APPROVE).is_success
    assert client.get(url).json()["gate"]["status"] == decision
