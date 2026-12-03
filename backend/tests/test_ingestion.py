from io import BytesIO
import stat
from zipfile import ZipFile, ZipInfo

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import context_jobs, scan_jobs
from app.api import repositories
from app.config import get_settings
from app.db import Base, make_engine
from app.ingestion import archive_files, github_archive
from app.main import app
from app.models import RepositoryFile, RepositoryImport
from app.scanner import analyze, classify


@pytest.mark.parametrize("path,language,source,symbol,has_import", [
    ("a.py", "python", "import os\ndef sample(): pass", "sample", True),
    ("a.js", "javascript", "import x from 'x'; function sample() {}", "sample", True),
    ("a.ts", "typescript", "import x from 'x'; interface Sample {}", "Sample", True),
    ("a.tsx", "tsx", "import x from 'x'; function Sample() {return <div/>}", "Sample", True),
    ("a.java", "java", "import java.util.List; class Sample {}", "Sample", True),
    ("a.c", "c", "#include <stdio.h>\nint sample(void) {return 0;}", "sample", True),
    ("a.cpp", "cpp", "#include <vector>\nclass Sample {};", "Sample", True),
    ("a.cs", "csharp", "using System; class Sample {}", "Sample", True),
    ("a.go", "go", 'package p\nimport "fmt"\nfunc sample() {}\n', "sample", True),
    ("a.rs", "rust", "use std::fmt; fn sample() {}", "sample", True),
    ("a.php", "php", "<?php use Foo\\Bar; function sample() {}", "sample", True),
    ("a.rb", "ruby", "def sample\nend\n", "sample", False),
    ("a.kt", "kotlin", "import kotlin.math.PI\nfun sample() {}\n", "sample", True),
    ("a.swift", "swift", "import Foundation\nfunc sample() {}\n", "sample", True),
    ("a.sql", "sql", "SELECT 1;", None, False),
    ("a.html", "html", "<div>Hello</div>", None, False),
    ("a.css", "css", '@import "x.css"; p {color: red}', None, True),
    ("a.json", "json", '{"a": true}', None, False),
    ("a.yaml", "yaml", "a: true\n", None, False),
    ("Dockerfile", "dockerfile", "FROM scratch\n", None, False),
])
def test_adapter(path, language, source, symbol, has_import):
    assert classify(path) == language
    result = analyze(language, source.encode())
    assert result["parse"] == "PASSED"
    if symbol:
        assert symbol in {entry["name"] for entry in result["symbols"]}
    else:
        assert result["symbols_status"] == "NOT_SUPPORTED"
    assert bool(result["imports"]) == has_import
    for entry in result["symbols"] + result["imports"]:
        assert 1 <= entry["start_line"] <= entry["end_line"] <= len(source.splitlines())


def make_zip(*files):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in files:
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'imports.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(repositories, "engine", engine)
    monkeypatch.setattr(scan_jobs, "engine", engine)
    monkeypatch.setattr(context_jobs, "engine", engine)
    monkeypatch.setattr(get_settings(), "import_root", str(tmp_path))
    async def loopback(scope, receive, send):
        await app(dict(scope, client=("127.0.0.1", 50000)), receive, send)

    with TestClient(loopback, base_url="http://127.0.0.1") as client:
        yield client
    engine.dispose()


ROOT = "/api/repositories/imports"


def test_zip_snapshot_and_incremental_index(client):
    body = make_zip(("src/a.py", "def a(): pass"), ("notes.txt", "Hello"), (".env", "private"))
    ids = []
    for _ in range(2):
        response = client.post(ROOT + "/zip", content=body, headers={"Content-Type": "application/zip"})
        assert response.status_code == 202
        ids.append(response.json()["id"])
    first, second = [client.get(f"{ROOT}/{job}").json() for job in ids]
    assert first["status"] == "completed"
    assert first["indexed"] == 2 and first["skipped"] == 1
    assert first["snapshot"] == second["snapshot"]
    assert second["reused"] == 2
    assert first["files"][0]["parse"] == "NOT_SUPPORTED"
    assert first["files"][1]["symbols"][0]["name"] == "a"
    assert "data" not in first["files"][1]


def test_folder_snapshot_survives_source_change(client, tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    source = folder / "main.py"
    source.write_text("import os")
    response = client.post(ROOT + "/folder", json={"source": str(folder)})
    job = response.json()["id"]
    source.write_text("import sys")
    with Session(repositories.engine) as db:
        assert db.scalar(select(RepositoryFile.data).where(RepositoryFile.import_id == job)) == b"import os"
    assert client.get(f"{ROOT}/{job}").json()["status"] == "completed"
    outside = client.post(ROOT + "/folder", json={"source": str(tmp_path.parent)}).json()["id"]
    assert client.get(f"{ROOT}/{outside}").json()["status"] == "failed"


@pytest.mark.parametrize("name", ["../escape", "C:/escape", r"a\..\escape", r"\root\file",
                                  r"\\server\share\file", "C:relative", "a/file:stream",
                                  "a/NUL.txt", "a/parent. /file", "/etc/passwd"])
def test_archive_path_rejection(name):
    # ZipFile normalizes backslashes when writing names on Windows.
    payload = make_zip((name.replace("\\", "~"), "text")).replace(b"~", b"\\")
    with pytest.raises(ValueError, match="path"):
        list(archive_files(payload, False))


def test_windows_zip_paths_are_canonical_and_cannot_alias():
    archive = make_zip(("src~nested~file.py", "pass")).replace(b"~", b"\\")
    assert list(archive_files(archive, False)) == [("src/nested/file.py", b"pass")]
    duplicate = make_zip(("src~file.py", "a"), ("SRC/file.py", "b")).replace(b"~", b"\\")
    with pytest.raises(ValueError, match="duplicate"):
        list(archive_files(duplicate, False))
    with pytest.raises(ValueError, match="conflicting"):
        list(archive_files(make_zip(("src/file.py", "a"), ("SRC", "b")), False))
    with pytest.raises(ValueError, match="conflicting"):
        list(archive_files(make_zip(("src/file.py", "a"), ("SRC/other.py", "b")), False))


def test_zip_symlink_rejected():
    link = ZipInfo("link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="special"):
        list(archive_files(make_zip((link, "../target")), False))


def test_github_fixed_origin(client, monkeypatch):
    original = httpx.Client

    def fetch(request):
        assert str(request.url) == "https://codeload.github.com/example/project/zip/HEAD"
        return httpx.Response(200, stream=httpx.ByteStream(
            make_zip(("project-main/src/app.rb", "def sample\nend"))
        ))

    def make_client(**kwargs):
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        return original(transport=httpx.MockTransport(fetch), **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(httpx, "Client", make_client)
        response = client.post(ROOT + "/github", json={"source": "https://github.com/example/project"})
    job = client.get(f"{ROOT}/{response.json()['id']}").json()
    assert job["status"] == "completed"
    assert job["files"][0]["path"] == "src/app.rb"
    with pytest.raises(ValueError):
        github_archive("https://github.com@127.0.0.1/owner/repo")


def test_denies_cross_origin_and_reports_parse_errors(client):
    assert client.get(ROOT, headers={"Origin": "https://example.com"}).status_code == 403
    assert analyze("python", b"def broken(")["parse"] == "ERROR"


def test_upload_limit_and_interrupted_import(client, monkeypatch):
    monkeypatch.setattr(repositories, "MAX_ARCHIVE", 4)
    response = client.post(ROOT + "/zip", content=b"12345", headers={"Content-Type": "application/zip"})
    assert response.status_code == 413
    job_id = repositories.create_job("zip")
    with Session(repositories.engine) as db:
        db.get(RepositoryImport, job_id).status = "running"
        db.add(RepositoryFile(import_id=job_id, path="partial.txt", language="text",
                              digest="000", data=b"partial", analysis={}))
        db.commit()
    repositories.recover_interrupted_imports()
    assert client.get(f"{ROOT}/{job_id}").json()["status"] == "failed"
    with Session(repositories.engine) as db:
        assert db.get(RepositoryFile, (job_id, "partial.txt")) is None


def test_display_name_and_search_across_pages(client):
    files = [(f"src/{i:02d}.py", "import os") for i in range(51)]
    files.extend([("src/target_100%.py", "import sys"), ("src/targetX100Y.py", "import sys")])
    response = client.post(ROOT + "/zip", params={"filename": "project.zip"},
                           content=make_zip(*files), headers={"Content-Type": "application/zip"})
    job_url = f"{ROOT}/{response.json()['id']}"
    assert client.get(ROOT).json()[0]["name"] == "project"
    assert client.get(job_url).json()["matches"] == 53
    result = client.get(job_url, params={"q": "TARGET_100%"}).json()
    assert result["matches"] == 1
    assert [file["path"] for file in result["files"]] == ["src/target_100%.py"]
