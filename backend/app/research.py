"""Versioned research measures over existing, snapshot-scoped evidence."""
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from math import comb
from statistics import mean, median, stdev, quantiles

from sqlalchemy import func, select

from .models import ContextBlock, IntelligenceRun, RepositoryFile, ScanFinding, ScanMetric
from .scan_views import metric_overview
from .verification import is_test

COHORTS = ("HUMAN_ONLY", "AI_ONLY", "AI_REPOGUARD")
VERSION = "research-1"
# category, unit, interpretation, formula, applicability
METRICS = {
    "cyclomatic": (1, "decisions/callable", "MEASURED", "Mean of 1 + adapter decision points", "QualityGuard complexity adapters"),
    "cognitive": (1, "points/callable", "PROXY", "Mean adapter flow-break and nesting penalties", "QualityGuard complexity adapters"),
    "maintainability": (2, "index points", "PROXY", "Mean file max(0,(171 - 5.2 ln Halstead volume - 0.23G - 16.2 ln LOC)/171 × 100)", "Valid QualityGuard file measurements"),
    "churn_14d": (2, "fraction", "REPORTED", "Unique introduced lines modified or deleted within 14 days / introduced lines", "Closed, provenance-attested line-trace windows"),
    "syntactic_clones": (3, "groups", "MEASURED", "Cross-file groups with equal normalized AST SHA-256", "ContextForge clone-eligible parsed blocks"),
    "semantic_clones": (3, "candidates", "PROXY", "Persisted embedding cosine candidates after clone filters", "ContextForge supported embeddings and recorded threshold"),
    "long_functions": (4, "findings", "PROXY", "Callable nonblank LOC above scan threshold", "QualityGuard complexity adapters"),
    "deep_nesting": (4, "findings", "PROXY", "Callable nesting depth above scan threshold", "QualityGuard complexity adapters"),
    "swallowed_exceptions": (4, "findings", "PROXY", "Exception handler containing only pass", "Python"),
    "unused_locals": (4, "findings", "PROXY", "Potentially unused local callables", "No eligible detector in current analyzer"),
    "confirmed_vulnerabilities": (5, "findings", "MEASURED", "Persisted confirmed security finding records", "Configured dependency and vulnerability scanner coverage"),
    "missing_packages": (5, "signals", "PROXY", "Public registry 404 finding records", "Supported registry coordinates with completed lookup"),
    "dependency_risks": (5, "signals", "PROXY", "Package age/download risk signals", "No package age/download evidence collected"),
    "documentation": (6, "fraction", "MEASURED", "Documented eligible symbols / eligible symbols", "Public Python functions and classes"),
    "redundant_comments": (6, "findings", "PROXY", "Potential comments above configured token overlap", "Python tokenization"),
    "external_fan_out": (7, "edges/file", "PROXY", "Distinct inferred external dependency edges / files in resolution scope", "Python, JavaScript, TypeScript and TSX"),
    "test_to_code_diff": (7, "ratio", "PROXY", "Added plus deleted test lines / added plus deleted production code lines", "Linked snapshot pair, path-based test classification"),
    "reference_precision": (7, "fraction", "REPORTED", "True positives / (true positives + false positives)", "Attested independent reference evaluation"),
    "reference_recall": (7, "fraction", "REPORTED", "True positives / (true positives + false negatives)", "Attested independent reference evaluation"),
    "reference_regressions": (7, "cases", "REPORTED", "Previously passing independent reference cases that now fail", "Attested independent reference evaluation"),
    "edit_to_pr": (8, "seconds", "REPORTED", "PR open minus first edit", "Consented epoch-second milestones"),
    "pr_to_ci": (8, "seconds", "REPORTED", "First passing CI minus PR open", "Consented epoch-second milestones"),
    "pr_to_merge": (8, "seconds", "REPORTED", "Merge minus PR open", "Consented epoch-second milestones"),
    "edit_to_merge": (8, "seconds", "REPORTED", "Merge minus first edit", "Consented epoch-second milestones"),
    "rework": (8, "seconds", "REPORTED", "Active time spent on post-review rework", "Consented time aggregate"),
    "dwell": (9, "seconds/100 LOC", "PROXY", "Active editor seconds × 100 / observed LOC", "Consented telemetry session with positive LOC"),
    "paer": (9, "ratio", "PROXY", "Reported Levenshtein character distance / original identified insertion characters", "Consented identified AI insertion and saved revision"),
}


def record(name, value=None, *, reason=None, denominator=None, source=None, coverage="UNAVAILABLE"):
    category, unit, kind, formula, applicability = METRICS[name]
    return dict(category=category, value=value, unit=unit, kind=kind, formula=formula, applicability=applicability,
                version=VERSION, denominator=denominator, source=source,
                coverage=coverage if value is not None else "UNAVAILABLE",
                reason=reason or ("Required evidence was not recorded" if value is None else None))


CODE = {"python", "javascript", "typescript", "tsx", "java", "c", "cpp", "csharp", "go",
        "rust", "php", "ruby", "kotlin", "swift", "sql", "html", "css", "dockerfile"}


def changed_lines(db, baseline, current):
    inventory = lambda row: {path: digest for path, digest in db.execute(
        select(RepositoryFile.path, RepositoryFile.digest).where(
            RepositoryFile.import_id == row.id, RepositoryFile.language.in_(CODE)))}
    before, after = inventory(baseline), inventory(current)
    counts = Counter()
    changed = [path for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)]
    if len(changed) > 150:
        return None, None, "Snapshot diff exceeds the 150-file research limit"
    for path in changed:
        old = db.get(RepositoryFile, (baseline.id, path)) if path in before else None
        new = db.get(RepositoryFile, (current.id, path)) if path in after else None
        a, b = [row.data.splitlines() if row else [] for row in (old, new)]
        if max(len(a), len(b)) > 2000:
            return None, None, "Changed file exceeds the 2,000-line research limit"
        counts[is_test(path)] += sum(i2 - i1 + j2 - j1 for tag, i1, i2, j1, j2 in
                                    SequenceMatcher(None, a, b).get_opcodes() if tag != "equal")
    return counts[True], counts[False], None


def capture(db, repo, scan, baseline):
    result = {name: record(name) for name in METRICS}
    result["unused_locals"] = record("unused_locals", reason="No persisted unused-local detector is available")
    result["dependency_risks"] = record("dependency_risks", reason="Package age and download evidence is not collected")
    provenance = {"snapshot_id": repo.id, "snapshot_hash": repo.snapshot,
                  "baseline_id": baseline.id if baseline else None,
                  "scan_id": scan.id if scan else None, "scan_thresholds": scan.options.get("thresholds") if scan else None,
                  "scan_coverage": scan.coverage if scan else None, "languages": repo.languages}

    def put(name, value=None, *, denominator=None, source=None, coverage="SUPPORTED_SCOPE", reason=None):
        result[name] = record(name, value, denominator=denominator, source=source, coverage=coverage, reason=reason)

    if scan:
        scope = select(ScanMetric.payload).where(ScanMetric.scan_id == scan.id)
        overview = metric_overview(db.scalars(scope.execution_options(yield_per=25)))
        counts = dict(db.execute(select(ScanFinding.rule, func.count()).where(
            ScanFinding.scan_id == scan.id).group_by(ScanFinding.rule)).all())
        coverage = scan.coverage
        quality = coverage.get("quality") or {}
        partial = "PARTIAL" if (coverage.get("findings_limited") or coverage.get("ingest_skipped")
                                or any(quality.get(key) for key in ("ERROR", "UNVERIFIED"))) else "SUPPORTED_SCOPE"
        for key, value, denominator in (
            ("cyclomatic", overview["mean_cyclomatic"], overview["callables"]),
            ("cognitive", overview["mean_cognitive"], overview["callables"]),
            ("maintainability", overview["mean_maintainability"], overview["maintainability_files"]),
            ("documentation", overview["documented"] / overview["eligible"] if overview["eligible"] else None, overview["eligible"]),
        ):
            put(key, value, denominator=denominator, source="scan_metrics", coverage=partial,
                reason=None if value is not None else "No eligible measured entities")
        python_files = (repo.languages or {}).get("python", 0)
        for key, rule, denominator in (("long_functions", "function_loc", overview["callables"]),
                                         ("deep_nesting", "nesting", overview["callables"]),
                                         ("swallowed_exceptions", "swallowed-exception", python_files),
                                         ("redundant_comments", "comment-overlap", python_files)):
            count = counts.get(rule, 0)
            supported = denominator and (count or rule not in {"swallowed-exception", "comment-overlap"} or not quality.get("ERROR"))
            put(key, count if supported else None, denominator=denominator, source="scan_findings", coverage=partial)
        tools = coverage.get("tools") or {}
        confirmed = sum(item.get("verification_status") == "CONFIRMED" for item in db.scalars(
            select(ScanFinding.payload).where(ScanFinding.scan_id == scan.id, ScanFinding.category == "security")
            .execution_options(yield_per=25)))
        dependency = coverage.get("dependency") or {}
        for name, tool, count, checked in (
            ("confirmed_vulnerabilities", "osv", confirmed, dependency.get("osv_checked")),
            ("missing_packages", "registry", counts.get("registry-missing", 0), dependency.get("registry_checked")),
        ):
            completed = tools.get(tool) == "PASSED"
            put(name, count if count or completed else None, denominator=checked, source="scan_findings",
                coverage=partial if completed else "PARTIAL", reason=None if count or completed else "Scanner coverage unavailable")
    intel = db.get(IntelligenceRun, repo.id)
    if intel and intel.status == "completed":
        data = intel.result
        provenance["index_coverage"] = data.get("coverage")
        provenance["semantic_coverage"] = data.get("semantics")
        index = data.get("coverage") or {}
        syntax = index.get("syntax") or {}
        partial = ("PARTIAL" if index.get("block_limit") or index.get("file_limit") or repo.skipped
                   or syntax.get("ERROR") or syntax.get("UNVERIFIED") else "SUPPORTED_SCOPE")
        eligible = sum(block.get("clone_eligible", True) for block in db.scalars(
            select(ContextBlock.payload).where(ContextBlock.import_id == repo.id).execution_options(yield_per=25)))
        if eligible:
            put("syntactic_clones", len(data.get("clones", [])), denominator=eligible,
                coverage=partial, source="context_index")
        semantic = data.get("semantics") or {}
        if semantic.get("status") == "PASSED" or semantic.get("embedded", 0) >= 2:
            put("semantic_clones", len(data.get("semantic_candidates", [])), denominator=semantic.get("embedded"),
                coverage=partial if semantic["status"] == "PASSED" else "PARTIAL", source="embedding_index")
        graph = data.get("graph") or {}
        scope = {path for path in db.scalars(select(RepositoryFile.path).where(
            RepositoryFile.import_id == repo.id, RepositoryFile.language.in_(("python", "javascript", "typescript", "tsx"))))}
        scope &= {node["id"] for node in graph.get("nodes", [])}
        imports = index.get("imports") or {}
        if scope and imports.get("PASSED") and not graph.get("limited"):
            edges = {(edge["source"], edge["dependency"]) for edge in graph.get("edges", [])
                     if edge["kind"] == "external" and edge["source"] in scope}
            put("external_fan_out", len(edges) / len(scope), denominator=len(scope),
                coverage="PARTIAL" if imports.get("ERROR") or imports.get("UNVERIFIED") or
                any(edge["kind"] == "unresolved" for edge in graph.get("edges", [])) else partial,
                source="context_dependency_graph")
    if baseline:
        tests, code, reason = changed_lines(db, baseline, repo)
        put("test_to_code_diff", tests / code if code else None, denominator=code, source="captured_line_diff",
            coverage="PARTIAL" if repo.skipped or baseline.skipped else "SUPPORTED_SCOPE",
            reason=reason or ("No production-code line changes" if not code else None))
        provenance["diff"] = {"test_lines_changed": tests, "code_lines_changed": code}
    return {"metrics": result, "provenance": provenance, "authorship": "SELF_DECLARED", "consent": True}


def measurement_protocol(name, row):
    value = row["metrics"][name]
    protocol = [value["version"], value["unit"], value["source"], value["coverage"]]
    provenance = row["provenance"]
    if name in {"long_functions", "deep_nesting", "redundant_comments"}:
        key = {"long_functions": "function_loc", "deep_nesting": "nesting",
               "redundant_comments": "comment_overlap"}[name]
        protocol.append((provenance.get("scan_thresholds") or {}).get(key))
    if name == "semantic_clones":
        semantic = provenance.get("semantic_coverage") or {}
        protocol.extend((semantic.get("model"), semantic.get("threshold")))
    if name.startswith("reference_"):
        receipt = row.get("telemetry", {}).get("receipts", {}).get("reference_suite", {})
        protocol.append((receipt.get("reference") or {}).get("suite_id"))
    if value["source"] in {"scan_metrics", "scan_findings", "context_index", "embedding_index", "context_dependency_graph"}:
        protocol.append(sorted((provenance.get("languages") or {}).keys()))
    return protocol


def snapshot_deltas(baseline, current):
    deltas = {}
    for key in METRICS:
        before = baseline["metrics"][key]["value"]
        after = current["metrics"][key]["value"]
        comparable = before is not None and after is not None and (
            measurement_protocol(key, baseline) == measurement_protocol(key, current))
        deltas[key] = {"before": before, "after": after, "delta": after - before if comparable else None,
                       "reason": None if comparable else "Missing or incompatible baseline/current evidence"}
    return deltas


def summarize(observations):
    """Compare paired tasks within the same recorded measurement protocol."""
    output = {}
    for name in METRICS:
        groups = {group: {} for group in COHORTS}
        for row in observations:
            value = row["metrics"][name]
            if value["value"] is not None:
                groups[row["cohort"]][row["task"]] = (value["value"], measurement_protocol(name, row))
        summary = {}
        for cohort, by_task in groups.items():
            values = sorted(value for value, _ in by_task.values())
            summary[cohort] = {"n": len(values), "mean": mean(values) if values else None,
                               "median": median(values) if values else None,
                               "sd": stdev(values) if len(values) > 1 else None,
                               "quartiles": quantiles(values, n=4, method="inclusive") if len(values) > 1 else None,
                               "values": values}
        pairs = []
        for left, right in combinations(COHORTS, 2):
            a, b = groups[left], groups[right]
            matches = sorted(a.keys() & b.keys())
            matched = [(a[task][0], b[task][0]) for task in matches if a[task][1] == b[task][1]]
            deltas = [right_value - left_value for left_value, right_value in matched]
            signs = [delta for delta in deltas if delta]
            positive = sum(delta > 0 for delta in signs)
            n = len(signs)
            p = min(1., 2 * sum(comb(n, i) for i in range(min(positive, n - positive) + 1)) / 2**n) if n else None
            pairs.append({"left": left, "right": right, "paired_n": len(matched),
                          "incompatible_n": len(matches) - len(matched), "non_tied_n": n,
                          "median_delta": median(deltas) if deltas else None,
                          "percent_change": 100 * mean(deltas) / mean(x for x, _ in matched)
                          if matched and mean(x for x, _ in matched) else None,
                          "sign_effect": (2 * positive - n) / n if n else None, "p_value": p,
                          "test": "Exact two-sided paired sign test (exploratory, unadjusted)"})
        output[name] = {"groups": summary, "pairs": pairs}
    return output
