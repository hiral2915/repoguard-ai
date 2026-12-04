from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import re
import stat
from time import monotonic
from zipfile import ZipFile

import httpx

MAX_ARCHIVE = 16 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_FILE = 512 * 1024
MAX_ENTRIES = 5000
EXCLUDED = {".git", ".venv", "venv", "node_modules", "vendor", "dist", "build", "__pycache__", "target", ".next",
            ".defect-risk"}
GITHUB = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_][A-Za-z0-9_.-]{0,99})/?")
WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])(?:\..*)?", re.I)


def github_archive(url: str) -> bytes:
    match = GITHUB.fullmatch(url)
    if not match:
        raise ValueError("Use a public https://github.com/OWNER/REPOSITORY URL")
    owner, repo = match.groups()
    deadline = monotonic() + 45
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", f"https://codeload.github.com/{owner}/{repo}/zip/HEAD",
                           headers={"Accept-Encoding": "identity"}) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_raw(chunk_size=65536):
                data.extend(chunk)
                if len(data) > MAX_ARCHIVE or monotonic() > deadline:
                    raise ValueError("GitHub download exceeded its size or time limit")
    return bytes(data)


def safe_path(name: str) -> str:
    parts = name.rstrip("/").split("/")
    if (len(name) > 1024 or len(parts) > 40 or
            any(p in {"", ".", ".."} or any(ord(c) < 32 or c in "\\:" for c in p) for p in parts)):
        raise ValueError("Invalid repository path")
    return "/".join(parts)


def excluded(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1].lower()
    return (any(p.lower() in EXCLUDED for p in parts) or
            name == ".env" or name.startswith(".env.") or
            name.endswith((".min.js", ".min.css", ".generated.ts", ".pem", ".key", ".pfx")))


def archive_files(data: bytes, strip_root: bool):
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL:
            raise ValueError("ZIP exceeds its entry or expanded size limit")
        seen = set()
        files, directories, spellings = set(), set(), {}
        for entry in entries:
            portable = entry.orig_filename.replace("\\", "/")
            path = safe_path(portable)
            parts = path.split("/")
            if "//" in portable or any(part.endswith((".", " ")) or WINDOWS_DEVICE.fullmatch(part)
                   or any(char in part for char in '<>"|?*') for part in parts):
                raise ValueError("Invalid Windows ZIP path")
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in {0, stat.S_IFREG, stat.S_IFDIR} or entry.flag_bits & 1:
                raise ValueError("ZIP contains a special or encrypted entry")
            key = path.casefold()
            if key in seen:
                raise ValueError("ZIP contains duplicate paths")
            seen.add(key)
            is_directory = portable.endswith("/") or mode == stat.S_IFDIR
            parents = set()
            for i in range(1, len(parts) + 1):
                prefix = "/".join(parts[:i])
                folded = prefix.casefold()
                if spellings.setdefault(folded, prefix) != prefix:
                    raise ValueError("ZIP contains conflicting path spelling")
                if i < len(parts):
                    parents.add(folded)
            if parents & files or not is_directory and key in directories:
                raise ValueError("ZIP contains conflicting paths")
            directories.update(parents)
            if is_directory:
                directories.add(key)
                continue
            files.add(key)
            if strip_root:
                _, sep, path = path.partition("/")
                if not sep:
                    raise ValueError("Invalid GitHub archive layout")
            if excluded(path) or entry.file_size > MAX_FILE:
                yield path, None
            else:
                with archive.open(entry) as source:
                    yield path, source.read(MAX_FILE + 1)


def folder_files(root: Path, requested: str):
    configured = root.resolve(strict=True)
    candidate = Path(requested)
    if not candidate.is_absolute() or (os.name == "nt" and candidate.drive.startswith("\\\\")):
        raise ValueError("Use an absolute path on a local drive")
    folder = candidate.resolve(strict=True)
    if not folder.is_relative_to(configured) or not folder.is_dir():
        raise ValueError("Choose a directory inside the configured import root")
    pending = [folder]
    count = 0
    while pending:
        directory = pending.pop()
        if directory.resolve(strict=True) != directory:
            raise ValueError("Import directory changed during capture")
        for entry in directory.iterdir():
            count += 1
            if count > MAX_ENTRIES:
                raise ValueError("Folder exceeds its entry limit")
            path = safe_path(entry.relative_to(folder).as_posix())
            info = entry.lstat()
            if (excluded(path) or stat.S_ISLNK(info.st_mode) or
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                yield path, None
            elif stat.S_ISDIR(info.st_mode):
                pending.append(entry)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= MAX_FILE:
                if entry.resolve(strict=True) != entry:
                    raise ValueError("Import path changed during capture")
                with entry.open("rb") as source:
                    opened = os.fstat(source.fileno())
                    if (not os.path.samestat(info, opened) or not stat.S_ISREG(opened.st_mode)
                            or opened.st_nlink != 1):
                        raise ValueError("Import file changed during capture")
                    data = source.read(MAX_FILE + 1)
                    after = os.fstat(source.fileno())
                    if (opened.st_size, opened.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise ValueError("Import file changed during capture")
                yield path, data
            else:
                yield path, None


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()
