"""Search on a chronological project holdout and evaluate only after selection."""
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path

import joblib
import numpy as np
import pyarrow.parquet as pq
import sklearn
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score, confusion_matrix,
                             f1_score, matthews_corrcoef, precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import ParameterSampler
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight
from threadpoolctl import threadpool_limits

from app.defect_risk import FEATURES, FORMAT, SOURCE
from defect_risk_train import CHANGE_FEATURES, DATASET_HASH, DERIVED_FEATURES, EMBARGO, SEED, write_json

VALID_FROM = int(datetime(2022, 1, 1, tzinfo=UTC).timestamp())
TEST_FROM = int(datetime(2024, 1, 1, tzinfo=UTC).timestamp())
RECALL_FLOOR = .25

# Frozen comparison from the original published experiment on its original holdout.
ORIGINAL = {
    "version": "276955b71bd2e1b4", "threshold": .5, "train_rows": 123637, "test_rows": 15781,
    "majority_accuracy": 13500 / 15781,
    "models": {
        "random_forest": {"accuracy": .5673277993, "precision": .2330005872, "recall": .8697939500,
                          "f1": .3675435346, "roc_auc": .7777013980, "pr_auc": .3562545246,
                          "confusion_matrix": [[6969, 6531], [297, 1984]]},
        "adaboost": {"accuracy": .5431848425, "precision": .2251227131, "recall": .8846996931,
                     "f1": .3589150734, "roc_auc": .7824458084, "pr_auc": .3609520861,
                     "confusion_matrix": [[6554, 6946], [263, 2018]]},
    },
}


def project_bucket(name, salt="", modulo=5):
    return int(sha256((salt + name).encode()).hexdigest()[:8], 16) % modulo


def split_masks(projects, times):
    buckets = {name: (project_bucket(name, "t07a-v2:"), project_bucket(name)) for name in set(projects)}
    # Exclude projects used by the original test from the new test. Bucket zero
    # projects remain out of development even when ineligible for fresh testing.
    groups, old = np.array([buckets[name] for name in projects]).T
    train = (groups >= 2) & (times < VALID_FROM - EMBARGO)
    validation = (groups == 1) & (times >= VALID_FROM) & (times < TEST_FROM - EMBARGO)
    test = (groups == 0) & (old != 0) & (times >= TEST_FROM)
    return train, validation, test


def model_pipeline(name, params):
    params = dict(params)
    if name == "random_forest":
        classifier = RandomForestClassifier(**params, n_jobs=1, random_state=SEED)
    else:
        tree = DecisionTreeClassifier(max_depth=params.pop("depth"), min_samples_leaf=params.pop("leaf"),
                                      random_state=SEED)
        classifier = AdaBoostClassifier(**params, estimator=tree, random_state=SEED)
    return make_pipeline(FunctionTransformer(np.log1p, validate=True), classifier)


def scores(model, matrix):
    return model.predict_proba(matrix)[:, 1]


def metrics(truth, score, threshold):
    predicted = score >= threshold
    return {
        "accuracy": accuracy_score(truth, predicted), "precision": precision_score(truth, predicted, zero_division=0),
        "recall": recall_score(truth, predicted), "f1": f1_score(truth, predicted),
        "balanced_accuracy": balanced_accuracy_score(truth, predicted), "mcc": matthews_corrcoef(truth, predicted),
        "roc_auc": roc_auc_score(truth, score), "pr_auc": average_precision_score(truth, score),
        "confusion_matrix": confusion_matrix(truth, predicted, labels=[0, 1]).tolist(),
    }


def operating_point(truth, score):
    # Exact sweep over score boundaries. Tied scores are never split.
    order = np.argsort(-score, kind="stable")
    sorted_score, sorted_y = score[order], truth[order]
    ends = np.r_[np.flatnonzero(sorted_score[:-1] != sorted_score[1:]), len(score) - 1]
    tp = np.cumsum(sorted_y)[ends]
    fp = ends + 1 - tp
    positives, negatives = int(truth.sum()), len(truth) - int(truth.sum())
    fn, tn = positives - tp, negatives - fp
    eligible = (tp / positives >= RECALL_FLOOR) & (tp * tn > fp * fn)
    accuracy = (tp + tn) / len(truth)
    if not eligible.any():
        return None
    best = np.flatnonzero(eligible & (accuracy == accuracy[eligible].max()))
    # Higher recall breaks ties at identical accuracy.
    index = best[np.argmax(tp[best])]
    threshold = float(sorted_score[ends[index]])
    return threshold, metrics(truth, score, threshold)


def fit(name, params, x, y, weighting):
    model = model_pipeline(name, params)
    options = {}
    if weighting == "balanced":
        options[model.steps[-1][0] + "__sample_weight"] = compute_sample_weight("balanced", y)
    return model.fit(x, y, **options)


def tune(source, out):
    with threadpool_limits(limits=1):
        _tune(source, out)


def _tune(source, out):
    with source.open("rb") as handle:
        if file_digest(handle, "sha256").hexdigest() != DATASET_HASH:
            raise ValueError("Training input does not match the reviewed release")
    parquet = pq.ParquetFile(source)
    table = parquet.read(columns=["repo", "sha", "t", "y", *CHANGE_FEATURES], use_threads=False)
    project = np.asarray(table["repo"].to_pylist(), dtype=str)
    shas = np.asarray(table["sha"].to_pylist(), dtype=str)
    times, labels = (table[name].to_numpy() for name in ("t", "y"))
    _, inverse, counts = np.unique(shas, return_inverse=True, return_counts=True)
    unique = counts[inverse] == 1
    values = {name: table[name].to_numpy().astype("float32") for name in CHANGE_FEATURES}
    valid = unique & np.isin(labels, [0, 1]) & np.isfinite(times) & (times > 0) & (project != "")
    for column in values.values():
        valid &= np.isfinite(column) & (column >= 0)
    valid &= (values["nfiles"] > 0) & (values["test_ratio"] <= 1) & np.isin(values["msg_ref"], [0, 1])
    with np.errstate(divide="ignore", invalid="ignore"):
        files = np.maximum(values["nfiles"], 1)
        churn = values["la"] + values["ld"]
        values.update(churn=churn, churn_per_file=churn / files,
                      deletion_share=values["ld"] / np.where(churn > 0, churn, 1),
                      hunks_per_file=values["hunks"] / files)
    train, validation, test = (mask & valid for mask in split_masks(project, times))
    y_train, y_validation = labels[train], labels[validation]
    if len(np.unique(y_train)) != 2 or len(np.unique(y_validation)) != 2:
        raise ValueError("Development partitions need both label classes")
    inputs = {"size_only": list(FEATURES), "expanded": list(values)}
    matrices = {name: np.column_stack([values[key] for key in columns]) for name, columns in inputs.items()}
    grids = {
        "random_forest": {"n_estimators": [48, 72, 96], "max_depth": [6, 10, 14],
                          "min_samples_leaf": [10, 25, 50], "max_features": ["sqrt", .75, 1.]},
        "adaboost": {"n_estimators": [32, 56, 80], "learning_rate": [.2, .5, .8],
                     "depth": [1, 2, 3], "leaf": [10, 30, 60]},
    }
    choices, experiments = {}, []
    for name, grid in grids.items():
        best = None
        for params in ParameterSampler(grid, n_iter=5, random_state=SEED):
            for family, matrix in matrices.items():
                for weighting in ("unweighted", "balanced"):
                    model = fit(name, params, matrix[train], y_train, weighting)
                    predicted = scores(model, matrix[validation])
                    point = operating_point(y_validation, predicted)
                    record = {"model": name, "family": family, "weighting": weighting, "params": params,
                              "fixed_0_5": metrics(y_validation, predicted, .5),
                              "selection": None}
                    experiments.append(record)
                    if point is None:
                        continue
                    threshold, result = point
                    record["selection"] = {"threshold": threshold, **result}
                    key = (result["accuracy"], result["mcc"], result["pr_auc"])
                    if family == "expanded" and (best is None or key > best[0]):
                        best = (key, model, predicted, record)
        if best is None:
            raise ValueError(f"No eligible validation candidate for {name}")
        choices[name] = best
        print(f"{name}: selected validation candidate", flush=True)
    ensemble_validation = (choices["random_forest"][2] + choices["adaboost"][2]) / 2
    ensemble_point = operating_point(y_validation, ensemble_validation)
    ensemble_selected = bool(ensemble_point and
        ensemble_point[1]["accuracy"] > max(item[0][0] for item in choices.values()) + .002 and
        ensemble_point[1]["mcc"] >= max(item[0][1] for item in choices.values()))
    # Selection is now frozen. The final labels are accessed only below this point.
    y_test = labels[test]
    if len(np.unique(y_test)) != 2:
        raise ValueError("Final test partition needs both label classes")
    code_hashes = [sha256(path.read_bytes()).hexdigest()
                   for path in (Path(__file__), Path(__file__).with_name("defect_risk_train.py"))]
    version = sha256(":".join([DATASET_HASH, sklearn.__version__, *code_hashes]).encode()).hexdigest()[:16]
    out.mkdir(parents=True, exist_ok=True)
    results, test_scores = {}, {}
    for name, (_, model, _, record) in choices.items():
        family = record["family"]
        test_scores[name] = scores(model, matrices[family][test])
        threshold = record["selection"]["threshold"]
        importance = model.steps[-1][1].feature_importances_
        results[name] = {**metrics(y_test, test_scores[name], threshold), "threshold": threshold,
                         "input_features": inputs[family], "weighting": record["weighting"], "params": record["params"],
                         "fixed_0_5": metrics(y_test, test_scores[name], .5),
                         "feature_importance": dict(zip(inputs[family], map(float, importance)))}
        joblib.dump(model, out / f"{version}-{name}.joblib", compress=3)
    if ensemble_selected:
        threshold = ensemble_point[0]
        features = list(dict.fromkeys(key for item in results.values() for key in item["input_features"]))
        results["ensemble"] = {**metrics(y_test, (test_scores["random_forest"] + test_scores["adaboost"]) / 2, threshold),
                               "threshold": threshold, "input_features": features, "feature_importance": {}}
    comparison = {"majority_clean": metrics(y_test, np.zeros(len(y_test)), .5)}
    legacy_params = {
        "random_forest": {"n_estimators": 64, "max_depth": 10, "min_samples_leaf": 20},
        "adaboost": {"n_estimators": 48, "learning_rate": .5, "depth": 2, "leaf": 20},
    }
    for name, params in legacy_params.items():
        matrix = matrices["size_only"]
        original = fit(name, params, matrix[train], y_train, "balanced")
        comparison[name] = metrics(y_test, scores(original, matrix[test]), .5)

    def fold(mask):
        return {"rows": int(mask.sum()), "positives": int(labels[mask].sum()),
                "projects": sorted(set(project[mask])), "date_start": int(times[mask].min()),
                "date_end": int(times[mask].max())}

    data = {
        "format": FORMAT, "status": "AVAILABLE", "version": version, "sklearn": sklearn.__version__,
        "dataset": {"title": "git-jit-defects", "url": SOURCE, "author": "Mustafa Abdullah Kus",
                    "license": "CC BY 4.0", "release": "2026-04", "sha256": DATASET_HASH,
                    "rows": len(table), "projects": len(set(project)), "granularity": "commit",
                    "label": "SZZ heuristic bug-inducing commit", "duplicate_rows_removed": int((~unique).sum()),
                    "invalid_rows_removed": int((unique & ~valid).sum()),
                    "date_start": int(times[valid].min()), "date_end": int(times[valid].max())},
        "split": {"method": "Disjoint project buckets with forward chronological partitions",
                  "cutoff": TEST_FROM, "embargo_days": 365, "train": fold(train),
                  "validation": fold(validation), "test": fold(test)},
        "features": {**CHANGE_FEATURES, **DERIVED_FEATURES}, "seed": SEED, "pr_auc_definition": "Average precision",
        "selection": {"recall_floor": RECALL_FLOOR, "objective": "Highest validation accuracy with positive MCC",
                      "trials": experiments, "ensemble": {"selected": ensemble_selected, "validation": ensemble_point}},
        "models": results, "same_holdout_baselines": comparison, "original_evaluation": ORIGINAL,
    }
    write_json(out / f"{version}-evaluation.json", data)
    write_json(out / "evaluation.json", data)
    print(json.dumps({"version": version, "split": data["split"], "models": results,
                      "same_holdout_baselines": comparison, "ensemble_selected": ensemble_selected}, indent=2))
