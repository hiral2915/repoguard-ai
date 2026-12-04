"""Read local, offline-generated defect-risk artifacts without deserializing models."""
import json
from pathlib import Path
import re

FEATURES = ("nfiles", "la", "ld")
MODEL_NAMES = ("random_forest", "adaboost")
SOURCE = "https://huggingface.co/datasets/amazeng-co/git-jit-defects"
FORMAT = 1


def read_artifact(root, filename):
    if not root:
        return None
    path = Path(root) / filename
    try:
        with path.open("rb") as source:
            data = source.read(2_000_001)
        if len(data) <= 2_000_000:
            value = json.loads(data)
            if isinstance(value, dict) and value.get("format") == FORMAT:
                return value
    except (OSError, ValueError):
        pass
    return None


def evaluation(root):
    data = read_artifact(root, "evaluation.json")
    if (data and data.get("status") == "AVAILABLE" and isinstance(data.get("models"), dict)
            and set(MODEL_NAMES) <= set(data["models"]) <= {*MODEL_NAMES, "ensemble"}
            and all(isinstance(data.get(field), dict) for field in ("dataset", "features", "split"))):
        study = read_artifact(root, "dataset-study.json")
        if (study and study.get("status") == "AVAILABLE"
                and (study.get("active_version") == data["version"]
                     or study.get("version") == data.get("deployment", {}).get("study_version"))
                and isinstance(study.get("models"), dict) and set(study["models"]) == set(MODEL_NAMES)):
            return {**data, "dataset_study": study}
        return data
    return {"status": "UNAVAILABLE", "reason": "Install a valid locally trained evaluation artifact."}


def rankings(root, repository):
    unavailable = {"status": "UNAVAILABLE", "reason": "Commit rankings require an offline-scored local Git checkout."}
    metrics = evaluation(root)
    study = {"dataset_study": metrics["dataset_study"]} if "dataset_study" in metrics else {}
    if deployment := metrics.get("deployment"):
        study.update(deployment=deployment, active_model_version=metrics["version"],
                     baseline=metrics["same_holdout_baselines"]["majority_clean"],
                     model_evaluation=metrics["models"], holdout=metrics["split"]["test"], features=metrics["features"])
    key = repository.repository_key if repository else None
    if not key or repository.kind != "folder" or not re.fullmatch(r"[a-f0-9]{64}", key):
        return {**unavailable, **study}
    score_type = "RANKING_SCORE" if metrics.get("calibration_protocol") else "UNCALIBRATED_SCORE"
    data = read_artifact(root, f"ranking-{key}.json")
    if (not data or data.get("status") != "AVAILABLE" or metrics["status"] != "AVAILABLE"
            or data.get("version") != metrics.get("version") or data.get("score_type") != score_type
            or not isinstance(data.get("rankings"), dict) or data["rankings"].keys() != metrics["models"].keys()):
        return {**unavailable, **study}
    return {**data, "model_evaluation": metrics["models"], "features": metrics["features"],
            "holdout": metrics["split"]["test"], **study}


def report_rows(risk):
    yield ("Commit defect risk", "Local Git history", "", "", "", "", risk["status"],
           risk.get("reason") or "Predicted ranking scores. Commit history is captured separately from the file snapshot.", "", "")
    if study := risk.get("dataset_study"):
        yield ("Risk dataset study", "Offline comparison", "", "", "", "", "RECORDED",
               f"Study {study['version']} | pre-study version {study['active_version']} | "
               f"{study['folds']['train']['rows']} eligible primary fit rows | {study['external_rows']} external rows", "", "")
        utilization = study["active_utilization"]
        used = sum(utilization.values())
        yield ("Risk dataset study", "Pre-study training utilization", "", "", "", "", "RECORDED",
               f"{utilization['train']} of {study['total_primary']} rows used for fitting | "
               f"{study['total_primary'] - used} outside all active folds", "", "")
        yield ("Risk dataset study", "Always-clean baseline", "", "", "", "", "HELD_OUT_METRICS",
               f"Accuracy {study['baseline']['accuracy']:.4f} | recall {study['baseline']['recall']:.4f}", "", "")
        for name, model in study["models"].items():
            for condition, score in model["test"].items():
                measured = ("accuracy", "precision", "recall", "f1", "balanced_accuracy", "mcc", "roc_auc", "pr_auc")
                summary = " | ".join(f"{key} {score[key]:.4f}" for key in measured)
                yield ("Risk dataset study", f"{name} {condition}", "", "", "", "", "HELD_OUT_METRICS",
                       f"{study['folds']['test']['rows']} commits | {summary} | "
                       f"confusion matrix {score['confusion_matrix']}", "", "")
    if deployment := risk.get("deployment"):
        baseline = risk["baseline"]
        yield ("Commit defect risk", "Activated expanded models", "", "", "", "", deployment["decision"],
               f"Active version {risk['active_model_version']} | {deployment['primary_fit_rows']} primary rows | "
               f"{deployment['external_fit_rows']} ApacheJIT rows | always-clean accuracy {baseline['accuracy']:.4f}, "
               f"recall {baseline['recall']:.4f} | validation replacement rule was unmet", "", "")
    if risk["status"] == "AVAILABLE":
        yield ("Commit defect risk", "Scored Git HEAD", "", "", "", "", "PREDICTED_RISK",
               risk["head"], "", "")
    if risk["status"] == "AVAILABLE" or risk.get("deployment"):
        for model, evaluation in risk["model_evaluation"].items():
            measured = ("accuracy", "precision", "recall", "f1", "balanced_accuracy", "mcc", "roc_auc", "pr_auc")
            summary = " | ".join(f"{name} {evaluation[name]:.4f}" for name in measured if name in evaluation)
            yield ("Commit defect risk", f"{model} holdout evaluation", "", "", "", "", "HELD_OUT_METRICS",
                   f"{risk['holdout']['rows']} commits | threshold {evaluation.get('threshold', .5):.6f} | "
                   f"{summary} | confusion matrix {evaluation['confusion_matrix']}",
                   "", "")
            if fixed := evaluation.get("fixed_0_5"):
                fixed_summary = " | ".join(f"{name} {fixed[name]:.4f}" for name in measured)
                yield ("Commit defect risk", f"{model} fixed-threshold comparison", "", "", "", "", "HELD_OUT_METRICS",
                       f"Threshold 0.5 | {fixed_summary} | confusion matrix {fixed['confusion_matrix']}", "", "")
            if calibration := evaluation.get("calibration"):
                comparison = calibration["final_comparison"]
                yield ("Commit defect risk", f"{model} calibration", "", "", "", "", "HELD_OUT_METRICS",
                       f"Selected method {calibration['method']} | raw Brier {comparison['raw_brier']:.4f} | "
                       f"adjusted Brier {comparison['adjusted_brier']:.4f} | raw ECE {comparison['raw_ece']:.4f} | "
                       f"adjusted ECE {comparison['adjusted_ece']:.4f}", "", "")
            for feature, importance in evaluation["feature_importance"].items():
                yield ("Commit defect risk", f"{model} feature importance", "", "", "", "", "MODEL_METADATA",
                       f"{risk['features'][feature]} | {importance:.6f}", "", "")
            for item in risk.get("rankings", {}).get(model, []):
                yield ("Commit defect risk", model, "", "", "", "", "PREDICTED_RISK",
                       f"{item['sha']} | score {item['score']:.6f} | model {risk['version']}", "", "")
