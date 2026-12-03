from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic
from uuid import uuid4
from zipfile import BadZipFile

from anyio import fail_after
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
import httpx
from sqlalchemy import delete, func, inspect, select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..config import get_settings
from ..db import engine
from ..ingestion import (
    GITHUB, MAX_ARCHIVE, MAX_FILE, MAX_TOTAL, archive_files, digest, folder_files, github_archive,
)
from ..models import RepositoryFile, RepositoryImport
from ..scanner import VERSION, analyze, classify

router = APIRouter(prefix="/api/repositories")
slots = BoundedSemaphore(1)


def local_only(request: Request):
    settings = get_settings()
    origin = request.headers.get("origin")
    if (settings.env != "local" or request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or request.client is None or request.client.host not in {"127.0.0.1", "::1"}
            or (origin is not None and origin not in settings.origins)):
        raise HTTPException(403, "Repository imports require local access")


def index(import_id: str, kind: str, source: bytes | str):
    try:
        with Session(engine) as db:
            job = db.get(RepositoryImport, import_id)
            job.status = "running"
            db.commit()
            deadline = monotonic() + 90
            if kind == "folder":
                files = folder_files(Path(get_settings().import_root), source)
            elif kind == "github":
                files = archive_files(github_archive(source), strip_root=True)
            else:
                files = archive_files(source, strip_root=False)

            total = 0
            languages = Counter()
            manifest = []
            for path, raw in files:
                if monotonic() > deadline:
                    raise ValueError("Import exceeded its time limit")
                if raw is None or len(raw) > MAX_FILE:
                    job.skipped += 1
                    continue
                total += len(raw)
                if total > MAX_TOTAL:
                    raise ValueError("Import exceeded its total size limit")
                try:
                    content = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    job.skipped += 1
                    continue
                if "\x00" in content:
                    job.skipped += 1
                    continue
                language = classify(path)
                file_digest = digest(raw)
                cached = db.scalar(select(RepositoryFile.analysis).where(
                    RepositoryFile.digest == file_digest, RepositoryFile.language == language,
                ).limit(1))
                if cached and cached.get("version") == VERSION and cached["parse"] != "ERROR":
                    result = cached
                    job.reused += 1
                else:
                    result = analyze(language, content.encode("utf-8"))
                    result["version"] = VERSION
                db.add(RepositoryFile(import_id=import_id, path=path, language=language,
                                      digest=file_digest, data=raw, analysis=result))
                job.indexed += 1
                languages[language] += 1
                manifest.append((path, file_digest))
                if job.indexed % 20 == 0:
                    db.commit()
            snapshot = sha256()
            for path, file_digest in sorted(manifest):
                snapshot.update(path.encode("utf-8") + b"\0" + bytes.fromhex(file_digest))
            job.snapshot = snapshot.hexdigest()
            if not job.repository_key and kind == "folder":
                job.repository_key = digest(("folder:" + os.path.normcase(str(Path(source).resolve()))).encode())
            if not job.repository_key and kind == "github":
                match = GITHUB.fullmatch(source)
                job.repository_key = digest(("github:" + "/".join(match.groups()).lower()).encode())
            job.languages = dict(languages)
            job.status = "completed"
            db.commit()
    except Exception as exc:
        if isinstance(exc, ValueError):
            message = str(exc)[:200]
        elif isinstance(exc, httpx.HTTPError):
            message = "GitHub archive download failed"
        elif isinstance(exc, (BadZipFile, NotImplementedError)):
            message = "Invalid or unsupported ZIP"
        elif isinstance(exc, OSError):
            message = "Import source could not be read"
        else:
            message = "Indexing failed"
        with Session(engine) as db:
            db.execute(delete(RepositoryFile).where(RepositoryFile.import_id == import_id))
            job = db.get(RepositoryImport, import_id)
            job.status = "failed"
            job.error = message
            db.commit()
    finally:
        slots.release()


def create_job(kind: str, name: str | None = None, base_import: str | None = None) -> str:
    with Session(engine) as db:
        job_id = uuid4().hex
        base = db.get(RepositoryImport, base_import) if base_import else None
        if base_import and (not base or base.status != "completed" or base.kind != kind or kind != "zip"):
            raise HTTPException(422, "Select a completed ZIP import as the repository baseline")
        key = (base.repository_key or base.id) if base else None
        db.add(RepositoryImport(id=job_id, name=name, kind=kind, status="queued", repository_key=key,
                                indexed=0, skipped=0, reused=0))
        db.commit()
        return job_id


def recover_interrupted_imports():
    # The local launcher runs one worker. Any unfinished rows predate this process.
    if not inspect(engine).has_table(RepositoryImport.__tablename__):
        return
    with Session(engine) as db:
        unfinished = RepositoryImport.status.in_(("queued", "running"))
        db.execute(delete(RepositoryFile).where(RepositoryFile.import_id.in_(
            select(RepositoryImport.id).where(unfinished)
        )))
        db.execute(update(RepositoryImport).where(unfinished).values(
            status="failed", error="Import was interrupted. Submit it again.",
        ))
        db.commit()


@router.post("/imports/{kind}", status_code=202)
async def start(kind: str, request: Request, tasks: BackgroundTasks,
                filename: str = Query("", max_length=255),
                base_import: str | None = Query(None, pattern=r"^[a-f0-9]{32}$")):
    local_only(request)
    media_type = request.headers.get("content-type", "").split(";")[0]
    expected = {"folder": "application/json", "github": "application/json", "zip": "application/zip"}
    if expected.get(kind) != media_type:
        raise HTTPException(415, "Unsupported import type")
    if kind == "folder" and not get_settings().import_root:
        raise HTTPException(400, "Set REPOGUARD_IMPORT_ROOT to enable folder imports")
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "An import is already running")
    try:
        body = bytearray()
        limit = MAX_ARCHIVE if kind == "zip" else 8192
        try:
            with fail_after(30):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > limit:
                        raise HTTPException(413, "Import body exceeds its size limit")
                    body.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, "Import upload timed out") from None
        source = bytes(body)
        if kind != "zip":
            try:
                source = json.loads(source)["source"]
                if not isinstance(source, str) or not source:
                    raise ValueError
            except (ValueError, TypeError, KeyError):
                raise HTTPException(422, "Provide a source string") from None
        label = filename if kind == "zip" else source
        basename = label.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if kind == "zip" and basename.lower().endswith(".zip"):
            basename = basename[:-4]
        if kind == "github":
            match = GITHUB.fullmatch(source)
            basename = match.group(2) if match else ""
        name = "".join(char for char in basename if char.isprintable()).strip()[:120] or None
        job_id = await run_in_threadpool(create_job, kind, name, base_import)
        tasks.add_task(index, job_id, kind, source)
        return {"id": job_id}
    except BaseException:
        slots.release()
        raise


def summary(job: RepositoryImport) -> dict:
    return {**{key: getattr(job, key) for key in (
        "id", "name", "kind", "status", "indexed", "skipped", "reused", "snapshot",
        "languages", "error", "created_at",
    )}, "repository_id": job.repository_key or job.id}


@router.get("/imports")
def history(request: Request):
    local_only(request)
    with Session(engine) as db:
        return [summary(job) for job in db.scalars(
            select(RepositoryImport).order_by(RepositoryImport.created_at.desc()).limit(50)
        )]


@router.get("/imports/{job_id}")
def detail(job_id: str, request: Request, offset: int = 0,
           q: str = Query("", max_length=200)):
    local_only(request)
    with Session(engine) as db:
        job = db.get(RepositoryImport, job_id)
        if job is None:
            raise HTTPException(404, "Import not found")
        files = []
        matches = 0
        if job.status == "completed":
            scope = [RepositoryFile.import_id == job_id]
            if q:
                scope.append(func.lower(RepositoryFile.path).contains(q.lower(), autoescape=True))
            matches = db.scalar(select(func.count()).select_from(RepositoryFile).where(*scope)) if q else job.indexed
            rows = db.execute(select(RepositoryFile.path, RepositoryFile.language,
                                     RepositoryFile.analysis)
                              .where(*scope)
                              .order_by(RepositoryFile.path).offset(max(0, offset)).limit(50))
            files = [dict(path=path, language=language, **analysis) for path, language, analysis in rows]
        return dict(summary(job), files=files, matches=matches)
