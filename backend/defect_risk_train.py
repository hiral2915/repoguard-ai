"""Train and score git-jit-defects offline. Execute only on trusted local Git repositories."""
import argparse
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile

from app.defect_risk import FEATURES, FORMAT, SOURCE
from defect_risk_features import interactions, odds_adjust

CUTOFF = int(datetime(2023, 1, 1, tzinfo=UTC).timestamp())
EMBARGO = 365 * 86400
SEED = 73
DATASET_HASH = "0463ed5ee01ec3b5ba68a986f37fbaaa9fe14ad5c818ace7778b6585e7b1e80d"
FIX = re.compile(rb"\b(fix(es|ed)?|bug|bugfix|hotfix|regression|crash|segfault|leak|race|deadlock|overflow)\b", re.I)
NOISE = re.compile(rb"\b(typo|lint|format|formatting|style|whitespace|docs?|readme|comments?|spelling|ci|build|compile|"
                   rb"warnings?|tests?|flaky|chore|revert|merge|bump|deps?|dependenc\w+|upgrade|version)\b", re.I)
HUNK = re.compile(rb"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", re.M)
TEST = re.compile(r"(^|/)(tests?|spec|__tests__|testing)(/|$)|[._-](test|spec)\.|_test\.go$", re.I)

CHANGE_FEATURES = {
    "nfiles": "Changed files", "la": "Added lines", "ld": "Deleted lines", "hunks": "Diff hunks",
    "ndirs": "Distinct parent directories", "nexts": "Distinct file extensions",
    "test_ratio": "Test-path share", "msg_len": "Subject characters", "msg_ref": "Issue-reference indicator",
}
DERIVED_FEATURES = {
    "churn": "Lines added plus deleted", "churn_per_file": "Churn per changed file",
    "deletion_share": "Deleted-line share of churn", "hunks_per_file": "Diff hunks per changed file",
}


def derived_features(values):
    files, churn = values["nfiles"], values["la"] + values["ld"]
    return {"churn": churn, "churn_per_file": churn / files if files else 0,
            "deletion_share": values["ld"] / churn if churn else 0,
            "hunks_per_file": values["hunks"] / files if files else 0}


def partitions(project, timestamps):
    import numpy as np

    # Stable project holdout independent of labels and row order.
    held = np.array([int(sha256(name.encode()).hexdigest()[:8], 16) % 5 == 0 for name in project])
    return (~held & (timestamps < CUTOFF - EMBARGO), held & (timestamps >= CUTOFF))


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temp.replace(path)


def train(source, out):
    import joblib
    import numpy as np
    import pyarrow.parquet as pq
    import sklearn
    from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier
    from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix, f1_score,
                                 precision_score, recall_score, roc_auc_score)
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer
    from sklearn.tree import DecisionTreeClassifier
    from sklearn.utils.class_weight import compute_sample_weight

    with source.open("rb") as handle:
        dataset_hash = file_digest(handle, "sha256").hexdigest()
    if dataset_hash != DATASET_HASH:
        raise ValueError("Training input does not match the reviewed git-jit-defects release")
    parquet = pq.ParquetFile(source)
    if parquet.metadata.num_rows > 500_000:
        raise ValueError("Training input exceeds 500,000 rows")
    table = parquet.read(columns=["repo", "sha", "t", "y", *FEATURES], use_threads=False)
    project = np.array(table["repo"].to_pylist(), dtype=str)
    hashes = np.array(table["sha"].to_pylist(), dtype=str)
    times, labels = (table[col].to_numpy() for col in ("t", "y"))
    matrix = np.column_stack([table[col].to_numpy() for col in FEATURES]).astype(np.float32)
    _, inverse, counts = np.unique(hashes, return_inverse=True, return_counts=True)
    unique = counts[inverse] == 1
    valid = unique & np.isfinite(matrix).all(axis=1) & (matrix >= 0).all(axis=1) & (matrix[:, 0] > 0)
    valid &= np.isin(labels, [0, 1]) & np.isfinite(times) & (times > 0) & (project != "")
    train_set, test_set = partitions(project, times)
    train_set &= valid
    test_set &= valid
    if any(len(np.unique(labels[mask])) != 2 for mask in (train_set, test_set)):
        raise ValueError("Both subsets must have both observed classes")
    weights = compute_sample_weight("balanced", labels[train_set])
    models = {
        "random_forest": RandomForestClassifier(n_estimators=64, max_depth=10, min_samples_leaf=20,
                                               random_state=SEED, n_jobs=1),
        "adaboost": AdaBoostClassifier(estimator=DecisionTreeClassifier(max_depth=2, min_samples_leaf=20,
                                                                       random_state=SEED),
                                       n_estimators=48, learning_rate=.5, random_state=SEED),
    }
    with open(__file__, "rb") as handle:
        code_hash = file_digest(handle, "sha256").hexdigest()
    version = sha256(f"{dataset_hash}:{code_hash}:{sklearn.__version__}".encode()).hexdigest()[:16]
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, model in models.items():
        pipeline = Pipeline([("log_counts", FunctionTransformer(np.log1p, validate=True)), ("classifier", model)])
        pipeline.fit(matrix[train_set], labels[train_set], classifier__sample_weight=weights)
        truth = labels[test_set]
        score = pipeline.predict_proba(matrix[test_set])[:, 1]
        predicted = (score >= .5).astype(int)
        results[name] = {
            "accuracy": accuracy_score(truth, predicted), "precision": precision_score(truth, predicted, zero_division=0),
            "recall": recall_score(truth, predicted), "f1": f1_score(truth, predicted),
            "roc_auc": roc_auc_score(truth, score), "pr_auc": average_precision_score(truth, score),
            "confusion_matrix": confusion_matrix(truth, predicted, labels=[0, 1]).tolist(),
            "feature_importance": dict(zip(FEATURES, map(float, model.feature_importances_))),
        }
        target = out / f"{version}-{name}.joblib"
        joblib.dump(pipeline, target, compress=3)
    def fold(mask):
        return {"rows": int(mask.sum()), "positives": int(labels[mask].sum()),
                "projects": sorted(set(project[mask])), "date_start": int(times[mask].min()),
                "date_end": int(times[mask].max())}
    metadata = {
        "format": FORMAT, "status": "AVAILABLE", "version": version, "sklearn": sklearn.__version__,
        "dataset": {"title": "git-jit-defects", "url": SOURCE, "author": "Mustafa Abdullah Kus",
                    "license": "CC BY 4.0", "release": "2026-04", "sha256": dataset_hash,
                    "rows": len(table), "projects": len(set(project)), "granularity": "commit",
                    "label": "SZZ heuristic bug-inducing commit", "duplicate_rows_removed": int((~unique).sum()),
                    "invalid_rows_removed": int((unique & ~valid).sum()),
                    "date_start": int(times[valid].min()), "date_end": int(times[valid].max())},
        "split": {"method": "Project hash holdout plus chronological cutoff", "cutoff": CUTOFF,
                  "embargo_days": 365, "train": fold(train_set), "test": fold(test_set)},
        "features": dict(zip(FEATURES, ("Changed files", "Added lines", "Deleted lines"))),
        "seed": SEED, "threshold": .5, "pr_auc_definition": "Average precision",
        "models": results,
    }
    write_json(out / f"{version}-evaluation.json", metadata)
    write_json(out / "evaluation.json", metadata)
    print(json.dumps(metadata, indent=2))


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    with TemporaryFile() as output:
        subprocess.run(["git", "-C", str(repo), "-c", "core.fsmonitor=false", *args],
                       env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                       timeout=10, check=True)
        output.seek(0)
        data = output.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Git history output exceeded the per-command limit")
    return data


def change_counts(names, patch):
    files = sum(bool(path) for path in names.split(b"\0"))
    lines = patch.split(b"\n")
    return [files, sum(line.startswith(b"+") and not line.startswith(b"+++") for line in lines),
            sum(line.startswith(b"-") and not line.startswith(b"---") for line in lines)]


def git_features(names, patch, subject):
    # Use the publisher's name-only representation, including Git's quoted paths.
    paths = names.decode("utf-8", errors="replace").splitlines()
    paths = [path for path in paths if path]
    nfiles, added, deleted = change_counts(b"\0".join(path.encode() for path in paths), patch)
    title = subject.rstrip(b"\r\n").decode("utf-8", errors="replace")
    values = {"nfiles": nfiles, "la": added, "ld": deleted, "hunks": len(HUNK.findall(patch)),
              "ndirs": len({path.rpartition("/")[0] for path in paths}),
              "nexts": len({path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else "" for path in paths}),
              "test_ratio": sum(bool(TEST.search(path)) for path in paths) / nfiles if nfiles else 0,
              "msg_len": len(title), "msg_ref": int(bool(re.search(r"#\d+", title)))}
    return {**values, **derived_features(values)}


def score(repo, out, limit, *, evaluation=None):
    import joblib
    import numpy as np
    import sklearn

    repo = repo.resolve(strict=True)
    base = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve(strict=True)
    if repo != base or git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Select the root of a full, trusted local Git checkout")
    if evaluation is None:
        evaluation = json.loads((out / "evaluation.json").read_text(encoding="utf-8"))
    if evaluation["sklearn"] != sklearn.__version__:
        raise ValueError("Use the training scikit-learn version")
    version = evaluation["version"]
    head = git(repo, "rev-parse", "HEAD").decode("ascii").strip()
    commits = git(repo, "rev-list", "--no-merges", f"--max-count={limit}", head).decode("ascii").splitlines()
    rows = []
    for commit in commits:
        flags = ("show", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames")
        subject = git(repo, *flags, "-s", "--format=%s", commit)
        if FIX.search(subject) and not NOISE.search(subject):
            continue
        try:
            names = git(repo, *flags, "--format=", "--name-only", commit)
            patch = git(repo, *flags, "--format=", "-U0", commit)
        except ValueError:
            continue
        values = git_features(names, patch, subject)
        if values["nfiles"]:
            values.update(interactions(values, lambda numerator, denominator: numerator / denominator if denominator else 0))
            rows.append((commit, values))
    if not rows:
        raise ValueError("No eligible commits with changed files")
    rankings, raw_scores = {}, {}
    for name, details in evaluation["models"].items():
        # Only load model files produced by this operator's training run.
        features = details.get("input_features", list(evaluation["features"]))
        if name == "ensemble":
            scores = (raw_scores["random_forest"] + raw_scores["adaboost"]) / 2
        else:
            model = joblib.load(out / f"{version}-{name}.joblib")
            matrix = [[values[key] for key in features] for _, values in rows]
            if evaluation.get("deployment"):
                matrix = np.asarray(matrix, dtype=np.float32)
            scores = model.predict_proba(matrix)[:, 1]
            raw_scores[name] = scores
        if calibration := details.get("calibration"):
            scores = odds_adjust(scores, calibration["multiplier"])
        rankings[name] = sorted(
            ({"sha": sha, "score": float(value), "features": {key: values[key] for key in features}}
             for (sha, values), value in zip(rows, scores)),
            key=lambda item: (-item["score"], item["sha"]),
        )
    key = sha256(("folder:" + os.path.normcase(str(repo))).encode()).hexdigest()
    ranking_path = out / f"ranking-{key}.json"
    if ranking_path.exists():
        previous = json.loads(ranking_path.read_text(encoding="utf-8"))
        old_version = previous["version"]
        if old_version != version and re.fullmatch(r"[a-f0-9]{16}(?:-apachejit)?", old_version):
            archive = out / f"ranking-{key}-{old_version}.json"
            if not archive.exists():
                write_json(archive, previous)
    write_json(ranking_path, {"format": FORMAT, "status": "AVAILABLE", "version": version,
        "head": head, "granularity": "commit",
        "score_type": "RANKING_SCORE" if evaluation.get("calibration_protocol") else "UNCALIBRATED_SCORE",
        "rankings": rankings,
        "skipped_commits": len(commits) - len(rows)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(".defect-risk"))
    commands = parser.add_subparsers(dest="command", required=True)
    training = commands.add_parser("train")
    training.add_argument("parquet", type=Path)
    training.add_argument("--legacy", action="store_true", help="Reproduce the original split and three-feature evaluation")
    training.add_argument("--v2", action="store_true", help="Reproduce the archived 40-trial experiment")
    git_score = commands.add_parser("score")
    git_score.add_argument("repository", type=Path)
    git_score.add_argument("--limit", type=int, choices=range(1, 201), default=50, metavar="1–200")
    args = parser.parse_args()
    if args.command == "train":
        if args.legacy:
            train(args.parquet, args.out)
        elif args.v2:
            from defect_risk_tuning import tune
            tune(args.parquet, args.out)
        else:
            from defect_risk_optimization import optimize
            optimize(args.parquet, args.out)
    else:
        score(args.repository, args.out, args.limit)


if __name__ == "__main__":
    main()
