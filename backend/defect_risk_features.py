"""Shared commit-level interactions for offline training and Git scoring."""
INTERACTION_FEATURES = {
    "additions_per_hunk": "Added lines per hunk",
    "deletions_per_hunk": "Deleted lines per hunk",
    "directory_share": "Distinct parent directories per file",
    "extension_share": "Distinct extensions per file",
    "test_path_churn": "Test-path share × total churn",
    "non_test_path_churn": "Non-test-path share × total churn",
    "churn_imbalance": "Absolute net churn share",
}


def interactions(values, divide, absolute=abs):
    files, added, deleted = (values[key] for key in ("nfiles", "la", "ld"))
    hunks, tests, churn = (values[key] for key in ("hunks", "test_ratio", "churn"))
    return {
        "additions_per_hunk": divide(added, hunks),
        "deletions_per_hunk": divide(deleted, hunks),
        "directory_share": divide(values["ndirs"], files),
        "extension_share": divide(values["nexts"], files),
        "test_path_churn": tests * churn,
        "non_test_path_churn": (1 - tests) * churn,
        "churn_imbalance": divide(absolute(added - deleted), churn),
    }


def odds_adjust(score, multiplier):
    """Monotone rescaling of odds, leaving zero and one fixed."""
    return score * multiplier / (1 + score * (multiplier - 1))
