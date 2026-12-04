from hashlib import sha256
from base64 import a85decode
import json
import os
from pathlib import Path
import re
from zlib import decompress

import pytest
from sqlalchemy.orm import Session

from app import context_jobs, defect_risk
from app.config import get_settings
from app.models import RepositoryImport
from defect_risk_train import DATASET_HASH, EMBARGO, change_counts, git_features
from defect_risk_features import interactions, odds_adjust
from .test_context import client, upload


def test_change_counts_match_publisher_patch_rules():
    paths = b"src/a.py\0renamed file.ts\0"
    patch = b"--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1,2 @@\n-old\n+new\n+another\n+++excluded\n"
    assert change_counts(paths, patch) == [2, 2, 1]


def test_expanded_git_features_match_publisher_counts():
    paths = b"src/nested/x.py\nsrc/other/y.py\ntests/test_x.py\nREADME\n"
    patch = b"--- a/x\n+++ b/x\n@@ -1 +1,2 @@\n-old\n+new\n+extra\n@@ -4,0 +6 @@\n+last\n"
    assert git_features(paths, patch, "Résumé #123\n".encode()) == {
        "nfiles": 4, "la": 3, "ld": 1, "hunks": 2, "ndirs": 4, "nexts": 2,
        "test_ratio": .25, "msg_len": 11, "msg_ref": 1,
        "churn": 4, "churn_per_file": 1, "deletion_share": .25, "hunks_per_file": .5,
    }


def test_shared_interactions_and_odds_are_stable():
    values = git_features(b"tests/a.py\nsrc/a.py\n", b"@@ -1 +1,2 @@\n-old\n+one\n+two\n", b"Change")
    result = interactions(values, lambda a, b: a / b if b else 0)
    assert result == {"additions_per_hunk": 2., "deletions_per_hunk": 1., "directory_share": 1.,
                      "extension_share": .5, "test_path_churn": 1.5, "non_test_path_churn": 1.5,
                      "churn_imbalance": 1 / 3}
    adjusted = [odds_adjust(score, .5) for score in (0., .25, .5, .75, 1.)]
    assert adjusted == sorted(adjusted)
    assert adjusted[0] == 0 and adjusted[-1] == 1 and adjusted[2] == pytest.approx(1 / 3)


def test_study_deduplicates_projects_and_global_shas():
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    pytest.importorskip("pyarrow")
    from defect_risk_dataset_study import deduplicate

    allowed, audit = deduplicate(["Org/One"], np.array(["same"]),
                                 ["org/one", "other/project", "one/fork", "other/project", "other/project"],
                                 np.array(["different", "same", "copied", "copied", "unique"]))
    assert allowed.tolist() == [False, False, False, False, True]
    assert audit == {"overlapping_projects": ["org/one"], "rows_in_overlapping_projects": 1,
                     "overlapping_sha_rows": 1, "duplicate_external_rows": 2}


def test_operating_point_excludes_constant_majority_and_keeps_ties():
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    pytest.importorskip("pyarrow")
    from defect_risk_tuning import operating_point, RECALL_FLOOR
    labels = np.array([1, 0, 0, 0, 1, 0, 0, 0])
    assert operating_point(labels, np.zeros(len(labels))) is None
    threshold, measured = operating_point(labels, np.array([.8, .8, .3, .2, .1, .1, .1, .1]))
    assert threshold == .8 and measured["confusion_matrix"] == [[5, 1], [1, 1]]
    assert measured["recall"] >= RECALL_FLOOR and measured["mcc"] > 0


def test_missing_artifacts_do_not_produce_predictions(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "defect_risk_dir", "")
    import_id = upload(client, [("a.py", "print(1)\n")])
    assert client.get("/api/defect-risk/evaluation").json()["status"] == "UNAVAILABLE"
    assert client.get(f"/api/defect-risk/repositories/{import_id}").json()["status"] == "UNAVAILABLE"
    scan = client.post("/api/scans", json={"import_id": import_id}).json()["id"]
    report = client.get(f"/api/scans/{scan}/report/json").json()
    assert report["defect_risk"]["status"] == "UNAVAILABLE"


def test_real_artifacts_and_report_integration(client, monkeypatch):
    if os.getenv("REPOGUARD_VERIFY_DEFECT_RISK") != "1":
        pytest.skip("Requires locally trained artifacts and a scored RepoGuard checkout")
    backend = Path(__file__).resolve().parents[1]
    root = backend.parent
    monkeypatch.setattr(get_settings(), "defect_risk_dir", str(backend / ".defect-risk"))
    data = client.get("/api/defect-risk/evaluation").json()
    assert data["dataset"]["sha256"] == DATASET_HASH
    train, test = data["split"]["train"], data["split"]["test"]
    assert set(train["projects"]).isdisjoint(test["projects"])
    assert min(test["date_start"], data["split"]["cutoff"]) - train["date_end"] >= EMBARGO
    assert set(defect_risk.MODEL_NAMES) <= set(data["models"]) <= {*defect_risk.MODEL_NAMES, "ensemble"}
    if validation := data["split"].get("validation"):
        assert set(validation["projects"]).isdisjoint(train["projects"] + test["projects"])
        assert validation["date_start"] - train["date_end"] >= EMBARGO
        assert test["date_start"] - validation["date_end"] >= EMBARGO
        assert data["same_holdout_baselines"]["majority_clean"]["recall"] == 0
        if calibration := data["split"].get("calibration"):
            assert set(calibration["projects"]).isdisjoint(train["projects"] + validation["projects"] + test["projects"])
            assert calibration["date_start"] - train["date_end"] >= EMBARGO
            assert test["date_start"] - calibration["date_end"] >= EMBARGO
            assert data["selection"]["audited_prior_trials"] == 40
            assert len(data["selection"]["trials"]) == 48
            assert set(data["models"]) == set(defect_risk.MODEL_NAMES)
            assert set(test["projects"]).isdisjoint(
                json.loads((backend / "defect_risk_v2_evaluation.json").read_text(encoding="utf-8"))["split"]["test"]["projects"])
        elif not data.get("deployment"):
            assert len(data["selection"]["trials"]) == 40
    if study := data.get("dataset_study"):
        assert study["active_version"] == "705d01f3906068e4"
        assert study["promotion"] == "ACTIVE_UNCHANGED"
        assert study["active_utilization"]["train"] == 46394
        assert study["external_rows"] > 0
        fit, study_validation, study_test = (study["folds"][role] for role in ("train", "validation", "test"))
        assert set(study_test["projects"]).isdisjoint(fit["projects"] + study_validation["projects"])
        if deployment := data.get("deployment"):
            assert deployment["study_version"] == study["version"]
            assert data["version"] == f"{study['version']}-apachejit"
            assert test["projects"] == study_test["projects"]
            assert train["rows"] == 67605
            assert deployment["validation_replacement_rule_met"] is False
            for name, model in data["models"].items():
                assert model["accuracy"] == study["models"][name]["test"]["plus_apachejit"]["accuracy"]
                assert model["recall"] == study["models"][name]["test"]["plus_apachejit"]["recall"]
                with (backend / ".defect-risk" / f"{data['version']}-{name}.joblib").open("rb") as file:
                    assert sha256(file.read()).hexdigest() == model["artifact_sha256"]
        else:
            assert set(study_test["projects"]).isdisjoint(test["projects"])
        assert study_test["start"] - study_validation["end"] >= EMBARGO
        for series in study["models"].values():
            sizes = [point["rows"] for point in series["curve"]]
            assert sizes == sorted(set(sizes))
            assert sum(map(sum, series["test"]["plus_apachejit"]["confusion_matrix"])) == study_test["rows"]
    for model in data["models"].values():
        assert sum(map(sum, model["confusion_matrix"])) == test["rows"]
        if model["feature_importance"]:
            assert set(model["feature_importance"]) == set(model.get("input_features", defect_risk.FEATURES))
    import_id = upload(client, [("a.py", "print(1)\n")])
    assert client.get(f"/api/defect-risk/repositories/{import_id}").json()["status"] == "UNAVAILABLE"
    with Session(context_jobs.engine) as db:
        record = db.get(RepositoryImport, import_id)
        record.kind = "folder"
        record.repository_key = sha256(("folder:" + os.path.normcase(str(root))).encode()).hexdigest()
        db.commit()
    risk = client.get(f"/api/defect-risk/repositories/{import_id}").json()
    expected = "RANKING_SCORE" if data.get("calibration_protocol") else "UNCALIBRATED_SCORE"
    assert risk["status"] == "AVAILABLE" and risk["score_type"] == expected
    for model in risk["rankings"].values():
        assert model and [r["score"] for r in model] == sorted((r["score"] for r in model), reverse=True)
    assert risk["version"] == data["version"]
    for name, entries in risk["rankings"].items():
        assert set(entries[0]["features"]) == set(data["models"][name]["input_features"])
        if data.get("deployment"):
            import joblib
            import numpy as np
            original = backend / ".defect-risk" / f"dataset-study-{study['version']}" / f"{name}-plus_apachejit.joblib"
            assert sha256(original.read_bytes()).hexdigest() == data["models"][name]["artifact_sha256"]
            features = data["models"][name]["input_features"]
            matrix = np.asarray([[entry["features"][key] for key in features] for entry in entries], dtype=np.float32)
            assert joblib.load(original).predict_proba(matrix)[:, 1] == pytest.approx([entry["score"] for entry in entries])
    scan = client.post("/api/scans", json={"import_id": import_id}).json()["id"]
    report = f"/api/scans/{scan}/report/"
    assert client.get(report + "json").json()["defect_risk"] == risk
    for fmt in ("markdown", "csv"):
        content = client.get(report + fmt).text
        assert risk["head"] in content and "feature importance" in content
        if data.get("selection"):
            assert "fixed-threshold comparison" in content
        if data.get("calibration_protocol"):
            assert "adjusted Brier" in content
        if data.get("dataset_study"):
            assert "Risk dataset study" in content and "plus" in content
        if data.get("deployment"):
            assert data["version"] in content and "validation replacement rule was unmet" in content
    pdf = client.get(report + "pdf").content
    assert pdf.startswith(b"%PDF")
    if data.get("deployment"):
        streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
        content = b"\n".join(decompress(a85decode(stream.strip(), adobe=True))
                              for stream in streams if stream.strip().endswith(b"~>"))
        assert data["version"].encode() in content
