"""Prepare a bounded ApacheJIT subset using the production Git feature extractor."""
import argparse
import csv
from hashlib import file_digest
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen

from defect_risk_train import FIX, NOISE, git, git_features, write_json
from defect_risk_features import interactions

APACHE_URL = "https://zenodo.org/records/5907002/files/apachejit_total.csv?download=1"
APACHE_MD5 = "98e102741020b3b13798d1e10a350689"
PROJECTS = ("apache/zeppelin", "apache/zookeeper")
SHA = re.compile(r"[0-9a-f]{40}")
FLAGS = ("--no-color", "--no-ext-diff", "--no-textconv", "--find-renames")


def download(path):
    temp = path.with_suffix(".download")
    with urlopen(APACHE_URL, timeout=45) as response, temp.open("wb") as out:
        remaining = 20 * 1024 * 1024
        while chunk := response.read(256 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("ApacheJIT CSV exceeds the 20 MiB download limit")
            out.write(chunk)
    verify_csv(temp)
    temp.replace(path)


def verify_csv(path):
    with path.open("rb") as handle:
        if file_digest(handle, "md5").hexdigest() != APACHE_MD5:
            raise ValueError("ApacheJIT CSV differs from the reviewed Zenodo release")


def fetch(repo, project, tip, depth):
    if project not in PROJECTS or not SHA.fullmatch(tip) or not 2 <= depth <= 3000:
        raise ValueError("Require an approved project, full pinned SHA, and 2–3000 commits")
    if repo.exists():
        raise ValueError("Use a new directory for each pinned external Git history")
    subprocess.run(["git", "init", "--bare", "--template=", str(repo)], check=True, timeout=10)
    subprocess.run(["git", "-C", str(repo), "-c", "protocol.file.allow=never", "fetch",
                    "--no-tags", f"--depth={depth}", f"https://github.com/{project}.git",
                    f"{tip}:refs/heads/dataset"], check=True, timeout=250)


def apache_labels(path):
    verify_csv(path)
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            if row["buggy"] not in {"True", "False"} or not SHA.fullmatch(row["commit_id"]):
                raise ValueError("Unexpected ApacheJIT row")
            yield row["project"].casefold(), row["commit_id"], int(row["author_date"]), int(row["buggy"] == "True")


def git_records(repo, shas, *format_args):
    raw = git(repo, "show", *FLAGS, "--format=%x00%H%x1f%P%x1f%at%x1f%s", *format_args, *shas)
    for record in raw.split(b"\0")[1:]:
        header, _, body = record.partition(b"\n")
        sha, parents, timestamp, subject = header.split(b"\x1f", 3)
        if len(parents.split()) == 1:
            yield sha.decode("ascii"), int(timestamp), subject, body


def extract(csv_path, repos, output):
    import pyarrow as pa
    import pyarrow.parquet as pq

    grouped = {project: {} for project in repos}
    conflicts = set()
    for project, sha, time, label in apache_labels(csv_path):
        if project not in grouped:
            continue
        if sha in grouped[project]:
            conflicts.add(sha)
        grouped[project][sha] = (time, label)
    rows, coverage = [], {}
    for project, repo in sorted(repos.items()):
        reachable = set(git(repo, "rev-list", "--no-merges", "--max-count=7500", "refs/heads/dataset")
                        .decode("ascii").splitlines())
        tip = git(repo, "rev-parse", "refs/heads/dataset").decode("ascii").strip()
        selected = sorted(reachable.intersection(grouped[project]) - conflicts)
        before = len(rows)
        for start in range(0, len(selected), 20):
            chunk = selected[start:start + 20]
            try:
                names = {sha: body for sha, _, _, body in git_records(repo, chunk, "--name-only")}
                patches = list(git_records(repo, chunk, "-U0"))
            except ValueError:
                # Large diffs retry individually, within the same Git output bound.
                patches, names = [], {}
                for sha in chunk:
                    try:
                        names.update({key: body for key, _, _, body in git_records(repo, [sha], "--name-only")})
                        patches.extend(git_records(repo, [sha], "-U0"))
                    except ValueError:
                        continue
            for sha, timestamp, subject, patch in patches:
                time, label = grouped[project][sha]
                if sha not in names or timestamp != time or (FIX.search(subject) and not NOISE.search(subject)):
                    continue
                values = git_features(names[sha], patch, subject)
                if values["nfiles"]:
                    rows.append({"repo": project, "sha": sha, "t": time, "y": label, **values,
                                 **interactions(values, lambda a, b: a / b if b else 0.)})
        coverage[project] = {"tip": tip, "labels_in_csv": len(grouped[project]),
                             "matched_git_objects": len(selected), "extracted": len(rows) - before}
    if not rows:
        raise ValueError("No compatible ApacheJIT rows could be re-extracted")
    pq.write_table(pa.Table.from_pylist(rows), output)
    with output.open("rb") as handle:
        checksum = file_digest(handle, "sha256").hexdigest()
    write_json(output.with_suffix(".json"), {"source": APACHE_URL, "license": "CC BY 4.0", "input_md5": APACHE_MD5,
                "sha256": checksum, "extractor": "production Git feature v3", "projects": coverage})
    print(coverage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("download").add_argument("path", type=Path)
    fetch_cmd = commands.add_parser("fetch")
    fetch_cmd.add_argument("project", choices=PROJECTS)
    fetch_cmd.add_argument("tip")
    fetch_cmd.add_argument("repo", type=Path)
    fetch_cmd.add_argument("--depth", type=int, default=2200)
    extract_cmd = commands.add_parser("extract")
    extract_cmd.add_argument("csv_path", type=Path)
    extract_cmd.add_argument("output", type=Path)
    for project in PROJECTS:
        extract_cmd.add_argument("--" + project.split("/")[1], type=Path)
    args = parser.parse_args()
    if args.action == "download":
        download(args.path)
    elif args.action == "fetch":
        fetch(args.repo, args.project, args.tip, args.depth)
    else:
        extract(args.csv_path, {p: getattr(args, p.split("/")[1]) for p in PROJECTS
                                if getattr(args, p.split("/")[1])}, args.output)


if __name__ == "__main__":
    main()
