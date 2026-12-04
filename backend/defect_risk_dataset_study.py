"""Controlled RF/AdaBoost learning curves and an isolated dataset expansion study."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path

import joblib
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import sklearn
from threadpoolctl import threadpool_limits

from app.defect_risk import FORMAT
from defect_risk_features import INTERACTION_FEATURES, interactions
from defect_risk_optimization import FEATURE_NAMES, fit_candidate, partitions as prior_partitions, safe_divide
from defect_risk_train import CHANGE_FEATURES, DATASET_HASH, write_json
from defect_risk_tuning import metrics, operating_point, project_bucket, scores

ACTIVE_VERSION = "705d01f3906068e4"
BASE_SIZE = 46394
TRAIN_END = 1609459200  # 2021-01-01 UTC
DEV_START = 1640995200  # 2022-01-01 UTC
DEV_END = 1704067200    # 2024-01-01 UTC (exclusive)
TEST_START = 1735689600 # 2025-01-01 UTC


def checksum(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def fold_masks(projects, times):
    keys = {p: (project_bucket(p, "t07a-v2:"), project_bucket(p)) for p in set(projects)}
    groups, original = np.asarray([keys[p] for p in projects]).T
    return (np.isin(groups, [0, 3, 4]) & (times < TRAIN_END),
            (groups == 1) & (times >= DEV_START) & (times < DEV_END),
            (groups == 2) & (original != 0) & (times >= TEST_START))


def primary_rows(path):
    if checksum(path) != DATASET_HASH:
        raise ValueError("The primary Parquet file differs from the reviewed release")
    table = pq.read_table(path, columns=["repo", "sha", "t", "y", *CHANGE_FEATURES], use_threads=False)
    values = {key: table[key].to_numpy().astype(np.float32) for key in CHANGE_FEATURES}
    churn = values["la"] + values["ld"]
    values.update(churn=churn, churn_per_file=safe_divide(churn, values["nfiles"]),
                  deletion_share=safe_divide(values["ld"], churn),
                  hunks_per_file=safe_divide(values["hunks"], values["nfiles"]))
    values.update(interactions(values, safe_divide, np.abs))
    return table.select(["repo", "sha", "t", "y"]).append_column("source", pa.array(["git-jit-defects"] * len(table))), values


def deduplicate(primary_projects, primary_shas, external_projects, external_shas):
    """Keep primary precedence, exclude shared projects and all repeated external SHAs."""
    canonical = [p.strip().casefold() for p in external_projects]
    primary_projects = {p.strip().casefold() for p in primary_projects}
    _, inverse, counts = np.unique(external_shas, return_inverse=True, return_counts=True)
    overlap_projects = np.isin(canonical, list(primary_projects))
    overlap_shas = np.isin(external_shas, primary_shas)
    repeat = counts[inverse] != 1
    return ~(overlap_projects | overlap_shas | repeat), {
        "overlapping_projects": sorted(set(np.asarray(canonical)[overlap_projects])),
        "rows_in_overlapping_projects": int(overlap_projects.sum()), "overlapping_sha_rows": int(overlap_shas.sum()),
        "duplicate_external_rows": int(repeat.sum()),
    }


def run(primary_path, external_path, out):
    with threadpool_limits(limits=1):
        _run(primary_path, external_path, out)


def _run(primary_path, external_path, out):
    active = json.loads((out / "evaluation.json").read_text(encoding="utf-8"))
    if active["version"] != ACTIVE_VERSION:
        raise ValueError("This preregistered study requires the 705d01f3906068e4 active recipes")
    base, inputs = primary_rows(primary_path)
    project = np.asarray(base["repo"].to_pylist(), dtype=str)
    shas = np.asarray(base["sha"].to_pylist(), dtype=str)
    times, labels = (base[name].to_numpy() for name in ("t", "y"))
    _, inverse, counts = np.unique(shas, return_counts=True, return_inverse=True)
    valid = (counts[inverse] == 1) & (inputs["nfiles"] > 0) & (times > 0)
    for column in inputs.values():
        valid &= np.isfinite(column) & (column >= 0)
    train, validation, test = (mask & valid for mask in fold_masks(project, times))
    train_indices = np.flatnonzero(train)
    nested_order = train_indices[np.argsort(shas[train_indices])]

    external, ext_values, external_meta, overlaps = None, {}, None, {}
    if external_path:
        external_meta = json.loads(external_path.with_suffix(".json").read_text(encoding="utf-8"))
        if checksum(external_path) != external_meta["sha256"] or external_meta["license"] != "CC BY 4.0":
            raise ValueError("External data manifest does not match the reviewed feature file")
        raw = pq.read_table(external_path, use_threads=False)
        keep, overlaps = deduplicate(project, shas, raw["repo"].to_pylist(), raw["sha"].to_pylist())
        compatible = (raw["t"].to_numpy() > 0) & (raw["t"].to_numpy() < TRAIN_END)
        compatible &= np.isin(raw["y"].to_numpy(), [0, 1]) & (raw["nfiles"].to_numpy() > 0)
        for key in FEATURE_NAMES:
            column = raw[key].to_numpy()
            compatible &= np.isfinite(column) & (column >= 0)
        external = raw.filter(pa.array(keep & compatible))
        if not len(external):
            raise ValueError("External input has no eligible independent rows")
        ext_values = {key: external[key].to_numpy().astype(np.float32) for key in FEATURE_NAMES}
        overlaps["ineligible_external_rows"] = int((keep & ~compatible).sum())

    sized = [len(nested_order) // 4, len(nested_order) // 2, BASE_SIZE, len(nested_order)]
    if sized != sorted(set(sized)):
        raise ValueError("Learning-curve sizes must be strictly increasing")
    seed_material = [DATASET_HASH, ACTIVE_VERSION, sklearn.__version__,
                     *[checksum(Path(__file__).with_name(name)) for name in
                       ("defect_risk_dataset_study.py", "defect_risk_external.py", "defect_risk_features.py",
                        "defect_risk_train.py", "defect_risk_optimization.py", "defect_risk_tuning.py")]]
    if external_meta:
        seed_material.append(external_meta["sha256"])
    version = sha256(":".join(seed_material).encode()).hexdigest()[:16]
    store = out / f"dataset-study-{version}"
    if store.exists():
        raise ValueError("Study artifacts already exist. Preserve them and use a separate output directory to reproduce.")
    store.mkdir(parents=True)

    masks = {"train": train, "validation": validation, "test": test}
    parts = []
    for role, mask in masks.items():
        part = base.filter(pa.array(mask))
        for key in FEATURE_NAMES:
            part = part.append_column(key, pa.array(inputs[key][mask]))
        parts.append(part.append_column("partition", pa.array([role] * len(part))))
    if external is not None:
        schema = parts[0].schema
        ext = external.select(["repo", "sha", "t", "y"]).append_column("source", pa.array(["ApacheJIT"] * len(external)))
        for key in FEATURE_NAMES:
            ext = ext.append_column(key, pa.array(ext_values[key]))
        ext = ext.append_column("partition", pa.array(["train"] * len(external)))
        parts.append(ext.cast(schema))
    dataset = store / "cohorts.parquet"
    pq.write_table(pa.concat_tables(parts), dataset, compression="zstd")

    y_val = labels[validation]
    study = {}
    for name, recipe in active["models"].items():
        features = recipe["input_features"]
        matrix = np.column_stack([inputs[key] for key in features])
        curve, selected = [], {}
        for size in sized:
            indices = nested_order[:size]
            label = "matched_size" if size == BASE_SIZE else "full_primary" if size == sized[-1] else f"primary_{size}"
            train_trial(name, recipe, label, matrix[indices], labels[indices], matrix[validation], y_val,
                        curve, selected, store, primary_rows=size)
        if external is not None:
            ext_matrix = np.column_stack([ext_values[key] for key in features])
            train_trial(name, recipe, "plus_apachejit", np.concatenate((matrix[train], ext_matrix)),
                        np.concatenate((labels[train], external["y"].to_numpy())), matrix[validation], y_val,
                        curve, selected, store, primary_rows=int(train.sum()))

        control = selected["matched_size"][1]
        # Eligibility is frozen using validation data. Independent deployment would
        # require a promotion decision; this command never updates active artifacts.
        eligibility = {}
        for key in ("full_primary", "plus_apachejit"):
            if key not in selected:
                continue
            measured = selected[key][1]
            eligibility[key] = bool(measured and control and
                                    measured["accuracy"] >= control["accuracy"] + .005 and
                                    measured["recall"] >= control["recall"] and measured["mcc"] >= control["mcc"])
        study[name] = {"curve": curve, "eligibility": eligibility, "matrix": matrix, "selected": selected}
        print(f"{name}: learning curves and validation thresholds frozen", flush=True)

    # No test labels or predictions are used until both sets of decisions are frozen.
    y_test = labels[test]
    for result in study.values():
        matrix, candidates = result.pop("matrix"), result.pop("selected")
        result["test"] = {
            key: metrics(y_test, scores(model, matrix[test]), point["threshold"])
            for key, (model, point) in candidates.items()
            if key in {"matched_size", "full_primary", "plus_apachejit"} and point
        }

    def fold(mask):
        return {"rows": int(mask.sum()), "positives": int(labels[mask].sum()), "projects": sorted(set(project[mask])),
                "start": int(times[mask].min()), "end": int(times[mask].max())}

    result = {"format": FORMAT, "status": "AVAILABLE", "version": version, "active_version": ACTIVE_VERSION,
              "active_training": active["split"]["train"], "total_primary": len(base),
              "active_utilization": {role: info["rows"] for role, info in active["split"].items()
                                     if isinstance(info, dict) and "rows" in info},
              "sources": [{"name": "git-jit-defects", "sha256": DATASET_HASH, "license": "CC BY 4.0"}],
              "dataset_sha256": checksum(dataset), "folds": {role: fold(mask) for role, mask in masks.items()},
              "unused_primary": int(len(base) - sum(mask.sum() for mask in masks.values())),
              "external_rows": len(external) if external is not None else 0, "deduplication": overlaps,
              "models": study, "baseline": metrics(y_test, np.zeros(len(y_test)), .5),
              "promotion": "ACTIVE_UNCHANGED", "sklearn": sklearn.__version__}
    if external_meta:
        result["sources"].append({"name": "ApacheJIT", **external_meta,
                                  "retained_projects": sorted(set(external["repo"].to_pylist()))})
    write_json(store / "evaluation.json", result)
    write_json(out / "dataset-study.json", result)
    print(json.dumps(result, indent=2))


def train_trial(name, recipe, label, x, y, x_val, y_val, curve, selected, store, *, primary_rows):
    model = fit_candidate(name, recipe["params"], x, y, recipe["weighting"])
    raw = scores(model, x_val)
    point = operating_point(y_val, raw)
    decision = {"threshold": point[0], **point[1]} if point else None
    curve.append({"condition": label, "rows": len(y), "primary_rows": primary_rows,
                  "positive_rows": int(y.sum()), "validation": decision})
    joblib.dump(model, store / f"{name}-{label}.joblib", compress=3)
    if label in {"matched_size", "full_primary", "plus_apachejit"}:
        selected[label] = (model, decision)


def archive_control(source, out):
    """Preserve the previously measured 87.33% comparator as its own model artifact."""
    active = json.loads((out / "evaluation.json").read_text(encoding="utf-8"))
    prior = json.loads(Path(__file__).with_name("defect_risk_v2_evaluation.json").read_text(encoding="utf-8"))
    if active["version"] != ACTIVE_VERSION:
        raise ValueError("Archive requires the original active experiment manifest")
    archive = out / f"{ACTIVE_VERSION}-prior-adaboost-control.joblib"
    if archive.exists():
        raise ValueError("The prior AdaBoost model archive already exists")
    raw, values = primary_rows(source)
    projects = np.asarray(raw["repo"].to_pylist(), dtype=str)
    times, labels = (raw[key].to_numpy() for key in ("t", "y"))
    base_features = prior["models"]["adaboost"]["input_features"]
    x = np.column_stack([values[key] for key in base_features])
    fit, _, _, test = prior_partitions(projects, times)
    recipe = prior["models"]["adaboost"]
    with threadpool_limits(limits=1):
        model = fit_candidate("adaboost", recipe["params"], x[fit], labels[fit], recipe["weighting"])
    observed = metrics(labels[test], scores(model, x[test]), recipe["threshold"])
    recorded = active["same_holdout_baselines"]["adaboost"]
    if observed["confusion_matrix"] != recorded["confusion_matrix"] or abs(observed["pr_auc"] - recorded["pr_auc"]) > 1e-10:
        raise ValueError("Reproduced control does not match the archived evaluation")
    joblib.dump(model, archive, compress=3)
    write_json(archive.with_suffix(".json"), {"recipe": recipe, "evaluation": observed, "sha256": checksum(archive)})
    print(f"Archived prior AdaBoost control: {observed['accuracy']:.6f} accuracy")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("primary", type=Path)
    cli.add_argument("--out", default=Path(".defect-risk"), type=Path)
    cli.add_argument("--external", type=Path)
    cli.add_argument("--archive-control", action="store_true")
    args = cli.parse_args()
    if args.archive_control:
        archive_control(args.primary, args.out)
    else:
        run(args.primary, args.external, args.out)
