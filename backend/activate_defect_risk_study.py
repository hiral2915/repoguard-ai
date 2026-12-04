"""Activate existing expanded-dataset pipelines without fitting or selecting models."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re

import joblib
import sklearn

from app.defect_risk import MODEL_NAMES
from defect_risk_train import score, write_json


def checksum(path):
    with path.open("rb") as data:
        return file_digest(data, "sha256").hexdigest()


def activate(root, study_id, checkout):
    if not re.fullmatch(r"[a-f0-9]{16}", study_id):
        raise ValueError("Use the saved dataset study ID")
    folder = root / f"dataset-study-{study_id}"
    study = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
    prior_id = study["active_version"]
    prior = json.loads((root / f"{prior_id}-evaluation.json").read_text(encoding="utf-8"))
    if study["version"] != study_id or study["sklearn"] != sklearn.__version__:
        raise ValueError("Use the original study and its scikit-learn version")
    if checksum(folder / "cohorts.parquet") != study["dataset_sha256"]:
        raise ValueError("Saved cohort file does not match the study")
    version = f"{study_id}-apachejit"
    selected = {}
    for name in MODEL_NAMES:
        source = folder / f"{name}-plus_apachejit.joblib"
        model = joblib.load(source)  # Only load locally generated study artifacts.
        recipe = prior["models"][name]
        features = recipe["input_features"]
        if model.n_features_in_ != len(features) or list(model.classes_) != [0, 1]:
            raise ValueError(f"Saved pipeline does not match the {name} feature contract")
        if model.steps[-1][1].__class__.__name__ != {"random_forest": "RandomForestClassifier", "adaboost": "AdaBoostClassifier"}[name]:
            raise ValueError(f"Saved pipeline does not match the model name {name}")
        condition, = (row for row in study["models"][name]["curve"] if row["condition"] == "plus_apachejit")
        target = root / f"{version}-{name}.joblib"
        if target.exists() and checksum(target) != checksum(source):
            raise ValueError(f"Refusing to replace a different archived pipeline for {name}")
        if not target.exists():
            with target.open("xb") as output:
                output.write(source.read_bytes())
        selected[name] = {
            **study["models"][name]["test"]["plus_apachejit"], "threshold": condition["validation"]["threshold"],
            "input_features": features, "weighting": recipe["weighting"], "params": recipe["params"],
            "feature_importance": dict(zip(features, map(float, model.steps[-1][1].feature_importances_))),
            "artifact_sha256": checksum(source),
        }
    source = next(item for item in study["sources"] if item["name"] == "ApacheJIT")
    split = {
        name: {**fold, "date_start": fold["start"], "date_end": fold["end"]}
        for name, fold in study["folds"].items()
    }
    train = split["train"]
    train.update(rows=condition["rows"], positives=condition["positive_rows"],
                 projects=sorted(set(train["projects"]) | set(source["retained_projects"])))
    evaluation = {
        "format": prior["format"], "status": "AVAILABLE", "version": version, "sklearn": study["sklearn"],
        "dataset": prior["dataset"], "features": prior["features"], "models": selected,
        "split": {"method": "Expanded primary and ApacheJIT fit, project-disjoint validation and test",
                  "cutoff": 1735689600, "embargo_days": 365, **split},
        "same_holdout_baselines": {"majority_clean": study["baseline"]},
        "original_evaluation": prior["original_evaluation"],
        "previous_evaluation": {"version": prior_id, "test_rows": prior["split"]["test"]["rows"], "models": prior["models"]},
        "deployment": {"study_version": study_id, "condition": "plus_apachejit", "previous_version": prior_id,
                       "decision": "OPERATOR_ACTIVATED", "validation_replacement_rule_met": False,
                       "primary_fit_rows": condition["primary_rows"], "external_fit_rows": study["external_rows"]},
    }
    write_json(root / f"{version}-evaluation.json", evaluation)
    score(checkout, root, 50, evaluation=evaluation)
    write_json(root / "evaluation.json", evaluation)
    print(f"Activated {version} from two existing pipelines")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study_id")
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--out", default=Path(".defect-risk"), type=Path)
    args = parser.parse_args()
    activate(args.out, args.study_id, args.checkout)
