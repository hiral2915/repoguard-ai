from datetime import datetime, timezone

from app import research
from .test_context import client, start, upload

ROOT = "/api/research/experiments"


def experiment(client):
    response = client.post(ROOT, json={"title": "Matched calculator tasks", "consent": True})
    assert response.status_code == 201
    return response.json()["id"]


def test_research_capture_baseline_pairing_reports_and_deletion(client):
    left = upload(client, [("calculator.py", 'def increment(x):\n    """Add one."""\n    return x + 1\n'),
                           ("tests/test_calc.py", "def test_calc():\n    assert 1 + 1 == 2\n")])
    right = upload(client, [("calculator.py", 'def increment(x):\n    """Add one."""\n    if x:\n        return x + 1\n    return 0\n'),
                            ("tests/test_calc.py", "def test_calc():\n    assert 2 + 1 == 3\n")], baseline=left)
    other = upload(client, [("outside.py", "x = 1\n")])
    for snapshot in (left, right):
        start(client, snapshot)
        assert client.post("/api/scans", json={"import_id": snapshot}).status_code == 202
    assert client.post(ROOT, json={"title": "Opted out", "consent": False}).status_code == 422
    endpoint = f"{ROOT}/{experiment(client)}"
    rows = endpoint + "/observations"
    human = {"task": "task-001", "cohort": "HUMAN_ONLY", "import_id": left, "consent": True}
    ai = {**human, "cohort": "AI_REPOGUARD", "import_id": right, "baseline_id": left}
    assert client.post(rows, json=human).status_code == 201
    assert client.post(rows, json=human).status_code == 409
    assert client.post(rows, json={**ai, "baseline_id": other}).status_code == 422
    result = client.post(rows, json=ai)
    assert result.status_code == 201, result.text
    item = result.json()
    assert item["authorship"] == "SELF_DECLARED"
    assert {metric["category"] for metric in item["metrics"].values()} == set(range(1, 10))
    assert item["metrics"]["documentation"]["value"] == .5
    assert item["metrics"]["test_to_code_diff"]["value"] == .5
    assert item["metrics"]["semantic_clones"]["value"] is None
    assert item["metrics"]["semantic_clones"]["reason"]
    assert item["snapshot_comparison"]["metrics"]["cyclomatic"]["delta"] == .5
    data = client.get(endpoint).json()
    paired = next(pair for pair in data["comparisons"]["cyclomatic"]["pairs"] if pair["paired_n"])
    assert paired["median_delta"] == .5 and paired["percent_change"] == 50
    assert paired["p_value"] == 1 and paired["sign_effect"] == 1
    for fmt in ("json", "csv", "markdown", "pdf"):
        artifact = client.get(f"{endpoint}/report/{fmt}")
        assert artifact.is_success and "attachment;" in artifact.headers["content-disposition"]
        if fmt == "pdf":
            assert artifact.content.startswith(b"%PDF")
        else:
            assert "task-001" in artifact.text and "cyclomatic" in artifact.text
    assert client.post(endpoint + "/delete").is_success
    assert client.get(endpoint).status_code == 404
    assert client.get(ROOT, headers={"Origin": "https://example.invalid"}).status_code == 403


def test_research_telemetry_consent_provenance_and_closed_windows(client):
    endpoint = f"{ROOT}/{experiment(client)}"
    source = upload(client, [("calculator.py", "def square(x): return x*x\n")])
    observation = client.post(endpoint + "/observations", json={
        "task": "task-002", "cohort": "AI_ONLY", "import_id": source, "consent": True,
    }).json()
    path = f"{endpoint}/observations/{observation['id']}/telemetry"
    now = int(datetime.now(timezone.utc).timestamp())
    payload = {"source": "editor_aggregate", "evidence_id": "a" * 32, "consent": True,
               "milestones": {"first_edit": now - 400, "pr_open": now - 300, "ci_pass": now - 230, "merge": now - 50},
               "dwell": {"active_seconds": 100, "observed_loc": 50},
               "paer": {"insertion_id": "b" * 32, "saved_revision_id": "c" * 32,
                        "original_chars": 10, "saved_chars": 9, "edit_distance": 3}}
    assert client.post(path, json={**payload, "consent": False}).status_code == 422
    assert client.post(path, json={**payload, "paer": {**payload["paer"], "edit_distance": 0}}).status_code == 422
    assert client.post(path, json={**payload, "extra_text": "raw source"}).status_code == 422
    assert client.post(path, json=payload).status_code == 201
    assert client.post(path, json=payload).status_code == 409
    row = client.get(endpoint).json()["observations"][0]
    assert row["metrics"]["edit_to_merge"]["value"] == 350
    assert row["metrics"]["dwell"]["value"] == 200
    assert row["metrics"]["paer"]["value"] == .3
    assert row["telemetry"]["verification"] == "CLIENT_ATTESTED"
    reference = {"source": "reference_suite", "evidence_id": "f" * 32, "consent": True, "reference": {
        "suite_id": "1" * 32, "independent": True, "true_positives": 2, "false_positives": 1,
        "false_negatives": 2, "regression_cases": 1, "previously_passing_cases": 4}}
    saved = client.post(path, json=reference)
    assert saved.status_code == 201, saved.text
    assert saved.json()["metrics"]["reference_precision"]["value"] == 2 / 3
    assert saved.json()["metrics"]["reference_recall"]["value"] == .5
    assert saved.json()["metrics"]["paer"]["value"] == .3
    assert client.post(path + "/delete").is_success
    assert client.get(endpoint).json()["observations"][0]["metrics"]["paer"]["value"] is None
    churn = {"source": "git_line_trace", "evidence_id": "d" * 32, "consent": True,
             "churn": {"introduced_at": now - 15 * 86400, "observed_through": now - 2 * 86400,
                       "introduced_lines": 8, "changed_within_14d": 2}}
    assert client.post(path, json=churn).status_code == 422
    churn["churn"]["observed_through"] = now
    assert client.post(path, json=churn).json()["metrics"]["churn_14d"]["value"] == .25
    assert client.post(endpoint + f"/observations/{observation['id']}/delete").is_success
    assert not client.get(endpoint).json()["observations"]


def test_exact_sign_test_excludes_ties_and_incompatible_protocols():
    observations = []
    for index in range(7):
        for cohort, value in (("HUMAN_ONLY", 10), ("AI_ONLY", 10 if index == 0 else 11)):
            metrics = {name: research.record(name) for name in research.METRICS}
            metrics["cyclomatic"] = research.record("cyclomatic", value, source="scan_metrics",
                coverage="PARTIAL" if index == 6 and cohort == "AI_ONLY" else "SUPPORTED_SCOPE")
            observations.append({"task": str(index), "cohort": cohort, "metrics": metrics, "provenance": {}})
    result = research.summarize(observations)["cyclomatic"]
    assert result["groups"]["HUMAN_ONLY"]["n"] == 7
    pair = result["pairs"][0]
    assert pair["paired_n"] == 6 and pair["incompatible_n"] == 1 and pair["non_tied_n"] == 5
    assert pair["p_value"] == 0.0625 and pair["sign_effect"] == 1
