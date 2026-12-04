"""Further RF/AdaBoost optimization with a fresh, embargoed final holdout."""
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path

import joblib
import numpy as np
import pyarrow.parquet as pq
import sklearn
from sklearn.metrics import brier_score_loss
from sklearn.utils.class_weight import compute_sample_weight
from threadpoolctl import threadpool_limits

from app.defect_risk import FORMAT
from defect_risk_features import INTERACTION_FEATURES, interactions, odds_adjust
from defect_risk_train import CHANGE_FEATURES, DATASET_HASH, DERIVED_FEATURES, EMBARGO, SEED, write_json
from defect_risk_tuning import ORIGINAL, metrics, model_pipeline, operating_point, project_bucket, scores

PREVIOUS = Path(__file__).with_name("defect_risk_v2_evaluation.json")
TRAIN_END = int(datetime(2021, 1, 1, tzinfo=UTC).timestamp())
DEVELOP_START = int(datetime(2022, 1, 1, tzinfo=UTC).timestamp())
TEST_START = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
FEATURE_NAMES = {**CHANGE_FEATURES, **DERIVED_FEATURES, **INTERACTION_FEATURES}
COMPACT = ("la", "hunks", "test_ratio", "msg_len", "churn", "churn_per_file", "deletion_share",
           "additions_per_hunk", "directory_share", "test_path_churn", "non_test_path_churn")
SEARCH = {
    "random_forest": [
        {"n_estimators": 80, "max_depth": 7, "max_features": .5, "min_samples_leaf": 18, "min_samples_split": 40},
        {"n_estimators": 112, "max_depth": 11, "max_features": .45, "min_samples_leaf": 8, "min_samples_split": 22},
        {"n_estimators": 128, "max_depth": 13, "max_features": .65, "min_samples_leaf": 14, "min_samples_split": 36},
        {"n_estimators": 72, "max_depth": 16, "max_features": .85, "min_samples_leaf": 6, "min_samples_split": 18},
    ],
    "adaboost": [
        {"n_estimators": 72, "learning_rate": .12, "depth": 2, "leaf": 14, "split": 35},
        {"n_estimators": 96, "learning_rate": .15, "depth": 3, "leaf": 24, "split": 55},
        {"n_estimators": 48, "learning_rate": .28, "depth": 4, "leaf": 36, "split": 84},
        {"n_estimators": 64, "learning_rate": .35, "depth": 2, "leaf": 8, "split": 22},
    ],
}


def partitions(projects, times):
    lookup = {p: (project_bucket(p, "t07a-v2:"), project_bucket(p)) for p in set(projects)}
    group, old = np.asarray([lookup[p] for p in projects]).T
    dev = (times >= DEVELOP_START) & (times < TEST_START - EMBARGO)
    return (np.isin(group, (0, 4)) & (times < TRAIN_END),
            (group == 2) & dev, (group == 1) & dev,
            (group == 3) & (old != 0) & (times >= TEST_START))


def safe_divide(numerator, denominator):
    return np.divide(numerator, denominator, out=np.zeros_like(numerator), where=denominator > 0)


def calibration_multiplier(observed, prediction):
    """Match mean score to observed prevalence by adjusting odds only."""
    target = observed.mean()
    lo, hi = -12., 12.
    for _ in range(40):
        mid = (lo + hi) / 2
        if odds_adjust(prediction, np.exp(mid)).mean() < target:
            lo = mid
        else:
            hi = mid
    return float(np.exp((lo + hi) / 2))


def ece(observed, prediction):
    bucket = np.minimum(np.floor(prediction * 10).astype(int), 9)
    error = 0.
    for index in range(10):
        mask = bucket == index
        if mask.any():
            error += mask.mean() * abs(observed[mask].mean() - prediction[mask].mean())
    return error


def calibration_metrics(y, raw, adjusted):
    return {"raw_brier": brier_score_loss(y, raw), "adjusted_brier": brier_score_loss(y, adjusted),
            "raw_ece": ece(y, raw), "adjusted_ece": ece(y, adjusted)}


def fit_candidate(name, params, matrix, labels, weighting):
    model = model_pipeline(name, {key: value for key, value in params.items() if key != "split"})
    step, classifier = model.steps[-1]
    if name == "adaboost" and "split" in params:
        classifier.set_params(estimator__min_samples_split=params["split"])
    options = {}
    if weighting != "unweighted":
        weights = compute_sample_weight("balanced", labels)
        options[f"{step}__sample_weight"] = np.sqrt(weights) if weighting == "damped" else weights
    return model.fit(matrix, labels, **options)


def optimize(source, out):
    with threadpool_limits(limits=1):
        _optimize(source, out)


def _optimize(source, out):
    previous = json.loads(PREVIOUS.read_text(encoding="utf-8"))
    with source.open("rb") as handle:
        if file_digest(handle, "sha256").hexdigest() != DATASET_HASH:
            raise ValueError("Training input does not match the reviewed release")
    old_trials = previous["selection"]["trials"]
    if len(old_trials) != 40 or any(params == row["params"] for name, candidates in SEARCH.items()
                                   for params in candidates for row in old_trials if row["model"] == name):
        raise ValueError("Archived trial audit failed or candidate repeats an archived setting")
    table = pq.ParquetFile(source).read(columns=["repo", "sha", "t", "y", *CHANGE_FEATURES], use_threads=False)
    project = np.asarray(table["repo"].to_pylist(), dtype=str)
    times, labels = (table[name].to_numpy() for name in ("t", "y"))
    _, inverse, counts = np.unique(np.asarray(table["sha"].to_pylist(), dtype=str),
                                  return_counts=True, return_inverse=True)
    base = {key: table[key].to_numpy().astype(np.float32) for key in CHANGE_FEATURES}
    churn = base["la"] + base["ld"]
    base.update(churn=churn, churn_per_file=safe_divide(churn, base["nfiles"]),
                deletion_share=safe_divide(base["ld"], churn),
                hunks_per_file=safe_divide(base["hunks"], base["nfiles"]))
    features = {**base, **interactions(base, safe_divide, np.abs)}
    valid = (counts[inverse] == 1) & (base["nfiles"] > 0) & (times > 0)
    for column in features.values():
        valid &= np.isfinite(column) & (column >= 0)
    fit_mask, cal_mask, val_mask, final_mask = (s & valid for s in partitions(project, times))
    y_fit, y_cal, y_val = (labels[m] for m in (fit_mask, cal_mask, val_mask))
    if any(set(y) != {0, 1} for y in (y_fit, y_cal, y_val)):
        raise ValueError("All development folds require both label classes")
    inputs = {"full_interactions": tuple(features), "selected": COMPACT}
    matrices = {name: np.column_stack([features[key] for key in keys]) for name, keys in inputs.items()}
    trials, choices, controls = [], {}, {}
    control_matrix = np.column_stack(list(base.values()))
    for name, candidates in SEARCH.items():
        archived = previous["models"][name]
        controls[name] = fit_candidate(name, archived["params"], control_matrix[fit_mask], y_fit, archived["weighting"])
        best = None
        for params in candidates:
            for family, matrix in matrices.items():
                for weighting in ("unweighted", "damped", "balanced"):
                    model = fit_candidate(name, params, matrix[fit_mask], y_fit, weighting)
                    calibration = calibration_multiplier(y_cal, scores(model, matrix[cal_mask]))
                    raw = scores(model, matrix[val_mask])
                    adjusted = odds_adjust(raw, calibration)
                    comparison = calibration_metrics(y_val, raw, adjusted)
                    use_adjusted = comparison["adjusted_brier"] < comparison["raw_brier"]
                    # Monotone adjustment preserves ranking. Select one raw boundary
                    # and transform that exact boundary if calibration is selected.
                    point = operating_point(y_val, raw)
                    trial = {"model": name, "family": family, "params": params, "weighting": weighting,
                             "calibration": {"candidate_multiplier": calibration, "selected": use_adjusted, **comparison},
                             "selection": None}
                    trials.append(trial)
                    if point is None:
                        continue
                    threshold, measured = point
                    multiplier = calibration if use_adjusted else 1.
                    trial["selection"] = {"threshold": float(odds_adjust(threshold, multiplier)), **measured}
                    key = (measured["accuracy"], measured["mcc"], measured["pr_auc"])
                    if best is None or key > best[0]:
                        best = (key, model, trial, multiplier)
        if best is None:
            raise ValueError(f"No eligible candidate for {name}")
        choices[name] = best
        print(f"{name}: selection frozen", flush=True)
    # Final labels and final scores are used only after every decision is frozen.
    y_final = labels[final_mask]
    if set(y_final) != {0, 1}:
        raise ValueError("Fresh holdout requires both label classes")
    files = ("defect_risk_optimization.py", "defect_risk_features.py", "defect_risk_train.py",
             "defect_risk_tuning.py", PREVIOUS.name)
    hashes = [sha256(Path(__file__).with_name(file).read_bytes()).hexdigest() for file in files]
    version = sha256(":".join([DATASET_HASH, sklearn.__version__, *hashes]).encode()).hexdigest()[:16]
    out.mkdir(parents=True, exist_ok=True)
    results, baselines = {}, {"majority_clean": metrics(y_final, np.zeros(len(y_final)), .5)}
    for name, (_, model, trial, multiplier) in choices.items():
        family = trial["family"]
        raw = scores(model, matrices[family][final_mask])
        candidate = odds_adjust(raw, trial["calibration"]["candidate_multiplier"])
        selected = odds_adjust(raw, multiplier)
        threshold = trial["selection"]["threshold"]
        results[name] = {**metrics(y_final, selected, threshold), "threshold": threshold,
                         "params": trial["params"], "weighting": trial["weighting"], "input_features": inputs[family],
                         "calibration": {"method": "prevalence_odds" if trial["calibration"]["selected"] else "raw",
                                         "multiplier": multiplier, "final_comparison": calibration_metrics(y_final, raw, candidate)},
                         "fixed_0_5": metrics(y_final, selected, .5),
                         "feature_importance": dict(zip(inputs[family], map(float, model.steps[-1][1].feature_importances_)))}
        baselines[name] = metrics(y_final, scores(controls[name], control_matrix[final_mask]),
                                  previous["models"][name]["threshold"])
        joblib.dump(model, out / f"{version}-{name}.joblib", compress=3)

    def fold(mask):
        return {"rows": int(mask.sum()), "positives": int(labels[mask].sum()), "projects": sorted(set(project[mask])),
                "date_start": int(times[mask].min()), "date_end": int(times[mask].max())}

    data = {
        "format": FORMAT, "status": "AVAILABLE", "version": version, "sklearn": sklearn.__version__,
        "dataset": previous["dataset"], "features": FEATURE_NAMES, "seed": SEED, "pr_auc_definition": "Average precision",
        "split": {"method": "Project-disjoint train, calibration, validation, and fresh final test",
                  "embargo_days": 365, "cutoff": TEST_START, "train": fold(fit_mask), "calibration": fold(cal_mask),
                  "validation": fold(val_mask), "test": fold(final_mask)},
        "selection": {"recall_floor": .25, "objective": "Highest validation accuracy with positive MCC",
                      "audited_prior_trials": len(old_trials), "trials": trials},
        "calibration_protocol": "Monotone prior-odds adjustment fit on calibration projects, chosen by validation Brier loss",
        "models": results, "same_holdout_baselines": baselines, "same_holdout_baseline_label": "previous recipe refit",
        "original_evaluation": ORIGINAL,
        "previous_evaluation": {"version": previous["version"], "test_rows": previous["split"]["test"]["rows"],
                                "models": previous["models"], "archive": PREVIOUS.name},
    }
    write_json(out / f"{version}-evaluation.json", data)
    write_json(out / "evaluation.json", data)
    print(json.dumps({"version": version, "split": data["split"], "models": results, "baselines": baselines}, indent=2))
