"""Present the persisted findings and metrics from both old and new scans."""
from collections import Counter
import re


TITLES = {
    "cyclomatic": "High cyclomatic complexity",
    "cognitive": "High cognitive complexity",
    "nesting": "Deep control-flow nesting",
    "function_loc": "Long callable",
    "fan-out": "High import fan-out",
    "comment-overlap": "Potentially redundant comment",
    "swallowed-exception": "Silently swallowed exception",
    "nested-sort": "Potential repeated sorting",
    "credential-literal": "Potential hardcoded credential",
    "shell-enabled": "Shell-enabled subprocess",
    "pickle-deserialization": "Potentially unsafe deserialization",
    "floating-latest": "Floating container image tag",
    "registry-missing": "Package absent from public registry",
}
THRESHOLD_RULES = {"cyclomatic", "cognitive", "nesting", "function_loc"}


def view_finding(item, thresholds):
    result = dict(item)
    rule, evidence = item["rule_id"], item["evidence"]
    result["title"] = TITLES.get(rule, rule)
    if rule in THRESHOLD_RULES and (match := re.fullmatch(r"(\d+) > (\d+)", evidence)):
        result["measurement"] = {"value": int(match[1]), "threshold": int(match[2]), "unit": "count"}
    if rule == "fan-out" and (match := re.fullmatch(r"(\d+) import declarations", evidence)):
        result["measurement"] = {"value": int(match[1]), "threshold": thresholds.get("fan_out"), "unit": "imports"}
    if rule == "comment-overlap" and (match := re.fullmatch(r"(\d+)/(\d+) overlapping tokens", evidence)) and int(match[2]):
        result["measurement"] = {"value": round(100 * int(match[1]) / int(match[2]), 1),
                                 "threshold": thresholds.get("comment_overlap"), "unit": "%"}
    if item["category"] == "security":
        if rule.startswith("osv:") or item["verification_status"] == "CONFIRMED":
            result["security_category"] = "Dependency vulnerability"
        elif item["detector"] == "registry":
            result["security_category"] = "Package integrity"
        elif item["detector"] == "gitleaks" or rule == "credential-literal":
            result["security_category"] = "Credential exposure"
        elif item["detector"] == "trivy" or rule == "floating-latest":
            result["security_category"] = "Configuration"
        else:
            result["security_category"] = "Code risk"
        if rule.startswith("osv:"):
            advisory = rule.split(":", 1)[1]
            result["title"] = f"Affected dependency version ({advisory})"
            result.setdefault("dependency", {"advisories": [advisory], "cwe": [], "fixed_versions": []})
    return result


def security_overview(findings):
    findings = list(findings)
    categories = Counter(item["security_category"] for item in findings)
    confirmed = sum(item["verification_status"] == "CONFIRMED" for item in findings)
    dependencies = {}
    for item in findings:
        dependency = item.get("dependency")
        if dependency is None or item["verification_status"] != "CONFIRMED":
            continue
        key = (dependency.get("ecosystem"), dependency.get("package"), dependency.get("installed_version"),
               item["rule_id"], None if dependency.get("package") else item["file"])
        dependencies.setdefault(key, item)
    return {"categories": dict(categories), "confirmed": confirmed, "review": len(findings) - confirmed,
            "affected_dependencies": len({key[:3] for key in dependencies if key[1]}),
            "advisory_entries": len(dependencies), "dependencies": list(dependencies.values())[:20]}


def metric_overview(files):
    totals = Counter()
    for item in files:
        totals["files"] += 1
        totals["loc"] += item["loc"]
        if item["maintainability"] is not None:
            totals["maintainability_sum"] += item["maintainability"]
            totals["maintainability_files"] += 1
        if item["fan_out"] is not None:
            totals["fan_out_sum"] += item["fan_out"]
            totals["fan_out_files"] += 1
        if item["documentation"] is not None:
            totals["documented"] += item["documentation"]["documented"]
            totals["eligible"] += item["documentation"]["eligible"]
        for callable_ in item["functions"]:
            totals["callables"] += 1
            totals["cyclomatic"] += callable_["cyclomatic"]
            totals["cognitive"] += callable_["cognitive"]
            totals["peak_nesting"] = max(totals["peak_nesting"], callable_["nesting"])
    def average(total, count):
        return round(totals[total] / totals[count], 1) if totals[count] else None

    return {
        "files": totals["files"], "loc": totals["loc"], "callables": totals["callables"],
        "mean_cyclomatic": average("cyclomatic", "callables"), "mean_cognitive": average("cognitive", "callables"),
        "peak_nesting": totals["peak_nesting"] if totals["callables"] else None,
        "mean_maintainability": average("maintainability_sum", "maintainability_files"),
        "maintainability_files": totals["maintainability_files"], "documented": totals["documented"],
        "eligible": totals["eligible"], "mean_fan_out": average("fan_out_sum", "fan_out_files"),
        "fan_out_files": totals["fan_out_files"],
    }
