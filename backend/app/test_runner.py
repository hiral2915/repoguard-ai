"""Offline execution using a trusted local Docker/gVisor installation."""
import json
import os
import re
import shutil
import subprocess
import tarfile
from io import BytesIO
from pathlib import PurePosixPath
from tempfile import TemporaryFile

from .ingestion import excluded, safe_path
from .secureguard import PLACEHOLDER, SECRET, TOKEN

TIMEOUT = 30
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
HOST = "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
LIMITS = ["--runtime=runsc", "--network=none", "--ipc=none", "--memory=256m",
          "--memory-swap=256m", "--cpus=1", "--pids-limit=64", "--cap-drop=ALL",
          "--security-opt=no-new-privileges", "--read-only", "--user=65534:65534",
          "--log-driver=none", "--ulimit=core=0:0", "--tmpfs",
          "/work:rw,nosuid,nodev,noexec,size=64m,mode=1777"]

DRIVER = """
import sys, tarfile, unittest
from pathlib import Path
with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as archive:
    archive.extractall('/work', filter='data')
root = Path('/work')
target = root / sys.argv[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / 'src'))
sys.path.insert(0, str(target.parent))
suite = unittest.defaultTestLoader.discover(str(target.parent), pattern=target.name)
if unittest.defaultTestLoader.errors:
    sys.exit(22)
result = unittest.TextTestRunner().run(suite)
if result.failures:
    sys.exit(20)
if result.errors:
    sys.exit(22)
if not result.testsRun or result.skipped or result.expectedFailures:
    sys.exit(21)
sys.exit(0 if result.wasSuccessful() else 20)
"""


def command():
    binary = shutil.which("docker")
    return [binary, "--host", HOST] if binary else None


def availability(image):
    docker = command()
    if not docker:
        return "Docker CLI unavailable"
    if not IMAGE_ID.fullmatch(image):
        return "Configure a trusted local test image by full image ID"
    try:
        result = subprocess.run(
            [*docker, "info", "--format", "{{json .Runtimes}}"], capture_output=True, check=True, timeout=5,
        )
        if "runsc" not in json.loads(result.stdout):
            return "Docker gVisor runtime runsc unavailable"
        result = subprocess.run(
            [*docker, "image", "inspect", "--format", "{{json .Config.Volumes}}", image],
            capture_output=True, check=True, timeout=5,
        )
        if json.loads(result.stdout):
            return "Test images must declare no volumes"
    except (subprocess.SubprocessError, OSError, ValueError, TypeError):
        return "Local Docker daemon or test image unavailable"
    return None


def invocation(docker, name, image, python_args):
    return [*docker, "run", "--rm", "--pull=never", "--name", name, "-i", *LIMITS,
            "--workdir=/work", "--entrypoint=/usr/bin/env", image, "-i", "HOME=/work",
            "PATH=/usr/local/bin:/usr/bin:/bin", "/usr/local/bin/python", "-I", "-B", *python_args]


def remove(docker, name):
    subprocess.run([*docker, "rm", "-f", name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=5, check=False)


def execute(run_id, image, target, files):
    if reason := availability(image):
        return "UNAVAILABLE", {"actual": reason}
    docker = command()
    if not docker:
        return "UNAVAILABLE", {"actual": "Docker CLI unavailable"}
    name = f"repoguard-test-{run_id}"
    probe = f"{name}-probe"
    try:
        try:
            check = subprocess.run(
                invocation(docker, probe, image, ["-c",
                    "import os, tarfile; assert os.getuid() == 65534 and hasattr(tarfile, 'data_filter')"]),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        except subprocess.TimeoutExpired:
            return "UNAVAILABLE", {"actual": "Restricted container probe timed out"}
        if check.returncode:
            return "UNAVAILABLE", {"actual": "Restricted container probe failed"}
        with TemporaryFile() as source:
            with tarfile.open(fileobj=source, mode="w") as archive:
                for path, data in files:
                    if excluded(path):
                        continue
                    if has_credential(data):
                        return "UNVERIFIED", {"actual": "Snapshot contains credential-like material; execution withheld"}
                    entry = tarfile.TarInfo(safe_path(path))
                    entry.mode = 0o444
                    entry.size = len(data)
                    archive.addfile(entry, BytesIO(data))
            source.seek(0)
            result = subprocess.run(
                invocation(docker, name, image, ["-c", DRIVER, target]),
                stdin=source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT,
            )
        status, actual = {
            0: ("PASSED", "Targeted unittest suite exited successfully"),
            20: ("FAILED", "Targeted unittest suite reported an assertion failure or unexpected success"),
            21: ("UNVERIFIED", "Suite had no executed tests or included skipped or expected-failure cases"),
            22: ("ERROR", "Test discovery, setup or execution reported errors"),
        }.get(result.returncode, ("ERROR", "Container exited with an infrastructure or unexpected status"))
        return status, {"actual": actual, "exit_code": result.returncode}
    except subprocess.TimeoutExpired:
        return "ERROR", {"actual": "Test execution exceeded its timeout"}
    except (OSError, ValueError, tarfile.TarError):
        return "ERROR", {"actual": "Could not stage the snapshot or start the isolated runner"}
    finally:
        for container in (probe, name):
            try:
                remove(docker, container)
            except (OSError, subprocess.SubprocessError):
                pass


def supports(path):
    name = PurePosixPath(path).name
    return bool(re.fullmatch(r"test[a-zA-Z0-9_]*\.py", name))


def has_credential(data):
    text = data.decode("utf-8-sig", errors="replace")
    return bool(TOKEN.search(text) or re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", text)
                or any(not PLACEHOLDER.search(match[1]) for match in SECRET.finditer(text)))
