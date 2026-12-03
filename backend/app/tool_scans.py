"""Run explicitly configured offline scanner images with read-only snapshot inputs."""
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from .findings import finding
from .ingestion import safe_path
from .scanner import classify

COMMANDS = {
    "semgrep": ["semgrep", "scan", "--json", "--metrics=off", "--disable-version-check", "--no-git-ignore",
                "--disable-nosem", "--no-secrets-validation", "--no-rewrite-rule-ids",
                "--config", "/rules", "/snapshot"],
    "gitleaks": ["gitleaks", "dir", "--no-banner", "--redact=100", "--ignore-gitleaks-allow", "--report-format=json",
                 "--report-path=/dev/stdout", "--timeout=30", "--exit-code=0", "/snapshot"],
    "trivy": ["trivy", "fs", "--cache-dir", "/var/lib/repoguard-trivy", "--cache-backend", "memory",
              "--skip-db-update", "--skip-java-db-update", "--skip-check-update",
              "--timeout=30s", "--offline-scan", "--scanners", "vuln,misconfig", "--format", "json", "/snapshot"],
}
MAX_OUTPUT = 2 * 1024 * 1024
RULE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,120}")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
WINDOWS_RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?")
TOOL_CONFIGS = {".semgrepignore", ".gitleaks.toml", ".gitleaksignore", ".trivyignore", "trivy.yaml"}
SEVERITIES = {"CRITICAL": "critical", "ERROR": "high", "HIGH": "high", "WARNING": "medium",
              "MEDIUM": "medium", "LOW": "low", "INFO": "info"}


def capture(args, cancelled, timeout):
    """Drain both streams without allowing unbounded memory or a blocked pipe."""
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        buffer = bytearray()
        overflow = [False]

        def drain(stream, keep):
            total = 0
            while chunk := stream.read1(16384):
                total += len(chunk)
                if total > MAX_OUTPUT:
                    overflow[0] = True
                elif keep:
                    buffer.extend(chunk)

        readers = [Thread(target=drain, args=(stream, keep), daemon=True)
                   for stream, keep in ((process.stdout, True), (process.stderr, False))]
        for reader in readers:
            reader.start()
        deadline = monotonic() + timeout
        while process.poll() is None:
            if overflow[0] or cancelled() or monotonic() >= deadline:
                process.kill()
                break
            try:
                process.wait(timeout=0.15)
            except subprocess.TimeoutExpired:
                pass
        for reader in readers:
            reader.join(timeout=2)
        if overflow[0] or process.returncode != 0 or any(reader.is_alive() for reader in readers):
            raise ValueError("Tool failed, timed out, or exceeded output limit")
        return bytes(buffer)


def translate(tool, payload, paths, rejected=None, image=None):
    if tool == "semgrep":
        records = ((r["path"], r["check_id"], r["start"]["line"], r["end"]["line"], False, "code",
                    r.get("extra", {}).get("severity"), None)
                   for r in payload["results"])
    elif tool == "gitleaks":
        records = ((r["File"], r["RuleID"], r["StartLine"], r["EndLine"], False, "secret", "HIGH", None)
                   for r in payload or [])
    else:
        records = ((target["Target"], item.get("VulnerabilityID", item.get("ID")), None, None,
                    kind == "Vulnerabilities", "dependency" if kind == "Vulnerabilities" else "configuration",
                    item.get("Severity"), (item.get("PkgName"), item.get("InstalledVersion")))
                   for target in payload["Results"] or [] for kind in ("Vulnerabilities", "Misconfigurations")
                   for item in target.get(kind) or [])
    findings = []
    for path, rule, line, end, confirmed, kind, severity, identity in records:
        path = path.replace("\\", "/").removeprefix("/snapshot/").removeprefix("snapshot/").removeprefix("./")
        if path not in paths or not isinstance(rule, str) or not RULE_ID.fullmatch(rule):
            if rejected is not None:
                rejected.append(True)
            continue
        if line is not None and (type(line) is not int or type(end) is not int or not 1 <= line <= end <= paths[path]):
            if rejected is not None:
                rejected.append(True)
            continue
        evidence = "Scanner matched this location"
        if kind == "secret":
            evidence = "Scanner matched a credential pattern [REDACTED]"
        item = finding("security", tool + ":" + rule, path, classify(path), line, end, evidence,
                       f"{tool} reported a {kind} finding.", "Review applicability to the repository.",
                       "Review the rule or advisory and apply the appropriate remediation.",
                       severity=SEVERITIES.get(str(severity).upper(), "medium"), detector=tool,
                       status="CONFIRMED" if confirmed else "UNVERIFIED", identity=identity)
        if image:
            item["detector_version"] = image
        findings.append(item)
    return findings


def scan(job_id, files, images, rules, cancelled):
    coverage = dict.fromkeys(COMMANDS, "UNAVAILABLE")
    docker = shutil.which("docker")
    if not docker or not any(images.values()):
        return [], coverage
    findings = []
    with TemporaryDirectory(prefix="repoguard-scan-") as temporary:
        root = Path(temporary).resolve() / "snapshot"
        root.mkdir(mode=0o755)
        if "," in str(root):
            return [], dict.fromkeys(COMMANDS, "ERROR")
        paths = {}
        incomplete = False
        for path, data in files:
            if cancelled():
                return findings, coverage
            parts = safe_path(path).split("/")
            if parts[-1].lower() in TOOL_CONFIGS or any(part.endswith((" ", ".")) or WINDOWS_RESERVED.fullmatch(part)
                   or any(char in part for char in '<>"|?*') for part in parts):
                incomplete = True
                continue
            try:
                target = root.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as file:
                    file.write(data)
                paths[path] = len(data.decode("utf-8-sig").splitlines())
            except OSError:
                incomplete = True
        for tool, command in COMMANDS.items():
            image = images.get(tool, "")
            if cancelled() or not IMAGE_ID.fullmatch(image or ""):
                continue
            name = f"repoguard-{tool}-{job_id}"
            command = [*command]
            mounts = ["--mount", f"type=bind,src={root},dst=/snapshot,readonly"]
            if tool == "semgrep":
                rule_dir = Path(rules).resolve() if rules else None
                if not rule_dir or not rule_dir.is_dir() or "," in str(rule_dir):
                    continue
                mounts += ["--mount", f"type=bind,src={rule_dir},dst=/rules,readonly"]
            args = [docker, "run", "--rm", "--pull=never", "--name", name, "--network=none", "--memory=768m",
                    "--memory-swap=768m", "--cpus=1", "--pids-limit=128", "--cap-drop=ALL",
                    "--log-driver=none", "--security-opt=no-new-privileges", "--read-only", "--user=65534:65534",
                    "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=128m,mode=1777", "-e", "HOME=/tmp",
                    "-e", "SEMGREP_SEND_METRICS=off", "-e", "XDG_CACHE_HOME=/tmp",
                    *mounts, "--entrypoint", command[0], image, *command[1:]]
            try:
                payload = json.loads(capture(args, cancelled, 35))
                rejected = []
                findings.extend(translate(tool, payload, paths, rejected, image))
                semgrep_paths = payload.get("paths", {}) if tool == "semgrep" else {}
                partial = incomplete or rejected or (tool == "semgrep" and (
                    payload.get("errors") or semgrep_paths.get("skipped")
                    or not semgrep_paths.get("scanned")
                ))
                coverage[tool] = "UNVERIFIED" if partial else "PASSED"
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                coverage[tool] = "ERROR"
            finally:
                try:
                    subprocess.run([docker, "rm", "-f", name], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
                except (OSError, subprocess.TimeoutExpired):
                    coverage[tool] = "ERROR"
    return findings, coverage
