from pathlib import Path
import csv
import io
import json

from fastapi import HTTPException
import pytest
from sqlalchemy.orm import Session

from app import context_jobs
from app.api import assistant
from app.config import get_settings
from app.models import AssistantResponse, RepositoryFile
from .test_context import client, start, upload


def test_preferences_cloud_consent_and_private_scope(client, monkeypatch):
    selected = upload(client, [("a.py", "def verify(x):\n    return x + 1\n")])
    start(client, selected)
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", type(settings.openai_api_key)("fixture-private-credential"))
    response = client.post("/api/assistant/settings", json={"provider": "openai", "model": "gpt-test"})
    assert response.is_success
    assert "fixture-private-credential" not in client.get("/api/assistant/settings").text
    question = {"import_id": selected, "question": "verify"}
    assert client.post("/api/assistant/ask", json=question).status_code == 403
    monkeypatch.setattr(settings, "openai_api_key", type(settings.openai_api_key)(""))
    assert client.post("/api/assistant/ask", json={**question, "external_consent": True}).status_code == 503
    assert client.post("/api/assistant/settings", json={"provider": "ollama", "model": "model-cloud"}).status_code == 422
    assert client.post("/api/assistant/settings", json={"provider": "ollama", "model": "local:tag",
                       "api_key": "fixture-private-credential"}).status_code == 422
    assert client.post("/api/assistant/settings", json={"provider": "ollama", "model": "repoguard-missing-e5a16b"}).is_success
    assert client.post("/api/assistant/ask", json=question).status_code == 503
    assert client.get("/api/assistant/settings", headers={"Origin": "https://outside.example"}).status_code == 403


def test_citation_validation_credential_redaction_and_budget():
    refs = {"E1": {}}
    valid = {"status": "grounded", "answer": "The return value is incremented.", "citations": ["E1"]}
    assert assistant.validated_answer(json.dumps(valid), refs).answer == valid["answer"]
    with pytest.raises(HTTPException, match="unsupported citations"):
        assistant.validated_answer(json.dumps({**valid, "citations": ["E9"]}), refs)
    with pytest.raises(HTTPException, match="JSON schema"):
        assistant.validated_answer("not JSON", refs)
    assert assistant.redacted("password = 'private-string'\nvisible") == "[REDACTED]\nvisible"
    with pytest.raises(ValueError):
        assistant.Profile(input_budget=9999999)


def test_patch_approval_snapshot_isolation_and_no_source_mutation(client):
    source = b"def calculate(value):\n    result = value + 2\n    return result\n"
    snapshot = upload(client, [("src/math.py", source)])
    other = upload(client, [("other.py", source)])
    start(client, snapshot)
    response_id = "a" * 64
    with Session(context_jobs.engine) as db:
        body = assistant.Ask(import_id=snapshot, question="Could you explain what calculate does?")
        _, refs = assistant.excerpt_prompt(db, body, assistant.ready(db, snapshot), assistant.Profile(), None)
        patch = assistant.Patch(citation="E1", start_line=2, end_line=2, replacement="    result = value + 3")
        assert "+    result = value + 3" in assistant.patch_text(db, snapshot, patch, refs)
        assert assistant.patch_text(db, other, patch, refs) is None
        wrong = patch.model_copy(update={"start_line": 99, "end_line": 99})
        assert assistant.patch_text(db, snapshot, wrong, refs) is None
        db.add(AssistantResponse(id=response_id, import_id=snapshot, scan_id=None, approved=False,
                                 payload={"patch": patch.model_dump(), "citations": list(refs.values())}))
        db.commit()
    endpoint = f"/api/assistant/responses/{response_id}"
    assert client.get(endpoint + "/patch", params={"import_id": snapshot}).status_code == 403
    assert client.post(endpoint + "/approve", json={"import_id": other, "approve": True}).status_code == 404
    assert client.post(endpoint + "/approve", json={"import_id": snapshot, "approve": False}).status_code == 422
    assert client.post(endpoint + "/approve", json={"import_id": snapshot, "approve": True}).is_success
    response = client.get(endpoint + "/patch", params={"import_id": snapshot})
    assert response.is_success and response.headers["content-disposition"].endswith('.patch"')
    assert "+    result = value + 3" in response.text
    with Session(context_jobs.engine) as db:
        assert db.get(RepositoryFile, (snapshot, "src/math.py")).data == source


def test_all_report_formats_preserve_findings_without_provider(client):
    fixture = Path(__file__).parent / "fixtures" / "t03" / "defects" / "source.py"
    snapshot = upload(client, [("=formula.py", fixture.read_bytes())])
    start(client, snapshot)
    scan_id = client.post("/api/scans", json={"import_id": snapshot}).json()["id"]
    url = f"/api/scans/{scan_id}/report/"
    data = client.get(url + "json").json()
    assert data["schema_version"] == 2 and data["findings"] and data["history"]
    assert data["ai_reviews"] == [] and "intelligence" in data
    other = upload(client, [("other.py", "def other():\n    return 1\n")])
    start(client, other)
    assert client.post("/api/assistant/ask", json={"import_id": other, "question": "Explain finding",
                       "scan_id": scan_id, "finding_id": data["findings"][0]["id"]}).status_code == 404
    pdf = client.get(url + "pdf")
    assert pdf.is_success and pdf.content.startswith(b"%PDF-") and pdf.content.rstrip().endswith(b"%%EOF")
    table = client.get(url + "csv")
    rows = list(csv.DictReader(io.StringIO(table.content.decode("utf-8-sig"))))
    assert any(row["section"] == "Coverage" for row in rows)
    assert any(row["file"] == "'=formula.py" and "[REDACTED]" in row["evidence"] for row in rows)
    markdown = client.get(url + "markdown")
    assert "Snapshot scan history" in markdown.text and "[REDACTED]" not in markdown.text
    for value in (table.content, pdf.content, markdown.content, json.dumps(data).encode()):
        assert b"synthetic-fixture-810473" not in value


def test_live_ollama_citations_and_cache(client):
    available = client.get("/api/assistant/local-models").json()
    if "qwen2.5:0.5b" not in available["models"]:
        pytest.skip("Install and start the qwen2.5:0.5b loopback model for the live integration")
    snapshot = upload(client, [("numbers.py", "def add_two(value):\n    return value + 2\n")])
    start(client, snapshot)
    body = {"import_id": snapshot, "question": "What does add_two do? Cite E1 and leave the patch null."}
    first = client.post("/api/assistant/ask", json=body)
    assert first.is_success, first.text
    result = first.json()
    assert result["verification"] == "UNVERIFIED_AI"
    assert result["citations"][0]["file"] == "numbers.py"
    assert result["usage"]["output_tokens"] > 0
    repeated = client.post("/api/assistant/ask", json=body).json()
    assert repeated["id"] == result["id"] and repeated["cached"]
