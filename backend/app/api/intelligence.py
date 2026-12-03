"""T04 views scoped to persisted, immutable repository imports."""
from collections import Counter
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import context_architecture, context_jobs, context_syntax
from ..models import IntelligenceRun, RepositoryFile, RepositoryImport
from .repositories import local_only

router = APIRouter(prefix="/api/intelligence")
MAX_SYMBOL_DIFF = 12000


class Search(BaseModel):
    query: str = Field(min_length=2, max_length=200)


class Impact(BaseModel):
    files: list[str] = Field(min_length=1, max_length=20)
    symbol: str | None = Field(None, max_length=120)


def import_row(db, import_id):
    row = db.get(RepositoryImport, import_id)
    if not row or row.status != "completed":
        raise HTTPException(404, "Completed snapshot not found")
    return row


def ready(db, import_id):
    row = db.get(IntelligenceRun, import_id)
    if not row or row.status != "completed":
        raise HTTPException(409, "Index this snapshot first")
    return row


@router.post("/{import_id}", status_code=202)
def start(import_id: str, request: Request, tasks: BackgroundTasks):
    local_only(request)
    if not context_jobs.slots.acquire(blocking=False):
        raise HTTPException(409, "Snapshot intelligence indexing is already running")
    try:
        with Session(context_jobs.engine) as db:
            source = import_row(db, import_id)
            job = db.get(IntelligenceRun, import_id)
            if job is None:
                db.add(IntelligenceRun(import_id=import_id, status="queued", processed=0, total=source.indexed, result={}))
            else:
                job.status, job.processed = "queued", 0
                job.result = {}
            db.commit()
        tasks.add_task(context_jobs.run, import_id)
        return {"status": "queued"}
    except BaseException:
        context_jobs.slots.release()
        raise


def overview(result):
    graph = result["graph"]
    return {"files": len(graph["nodes"]), "cycles": len(graph["cycles"]), "clones": len(result["clones"]),
            "semantic_candidates": len(result["semantic_candidates"]),
            **dict(Counter(edge["kind"] for edge in graph["edges"]))}


@router.get("/{import_id}")
def detail(import_id: str, request: Request, view: Literal["summary", "architecture", "quality"] = "summary"):
    local_only(request)
    with Session(context_jobs.engine) as db:
        source = import_row(db, import_id)
        job = db.get(IntelligenceRun, import_id)
        base = {"import_id": import_id, "snapshot": source.snapshot, "repository": source.name}
        if job is None:
            return {**base, "status": "not_started", "processed": 0, "total": source.indexed}
        result = {**base, "status": job.status, "processed": job.processed, "total": job.total}
        if job.status != "completed":
            return {**result, "error": job.result.get("error")}
        payload = job.result
        result.update(overview=overview(payload), coverage=payload["coverage"], semantics=payload["semantics"],
                      graph_limited=payload["graph"]["limited"])
        if view == "architecture":
            result["graph"] = payload["graph"]
        if view == "quality":
            result.update(clones=payload["clones"], semantic_candidates=payload["semantic_candidates"])
        return result


@router.post("/{import_id}/search")
def search(import_id: str, body: Search, request: Request):
    local_only(request)
    with Session(context_jobs.engine) as db:
        run = ready(db, import_id)
        result = context_jobs.ranked_search(db, import_id, body.query, run.result["semantics"])
        return {**result, "scope": import_id, "coverage": run.result["coverage"]}


def inventory(db, import_id):
    rows = db.execute(select(RepositoryFile.path, RepositoryFile.digest, RepositoryFile.data,
                             RepositoryFile.analysis).where(RepositoryFile.import_id == import_id)
                      .order_by(RepositoryFile.path)
                      .execution_options(yield_per=12))
    files, symbols = {}, {}
    limited = False
    for path, digest, data, analysis in rows:
        files[path] = digest
        declarations = analysis.get("symbols") or []
        if not declarations:
            continue
        if len(symbols) >= MAX_SYMBOL_DIFF:
            limited = True
            continue
        if analysis.get("symbols_status") == "UNVERIFIED":
            limited = True
        lines = data.splitlines(keepends=True)
        line_offsets = [0]
        for line in lines:
            line_offsets.append(line_offsets[-1] + len(line))
        counts = Counter()
        for entry in declarations:
            if len(symbols) >= MAX_SYMBOL_DIFF:
                limited = True
                break
            key = (path, context_syntax.safe_text(entry["name"]), entry["kind"])
            counts[key] += 1
            start, end = entry["start_line"], entry["end_line"]
            # Capped T02 line ranges refer to original immutable bytes.
            if 1 <= start <= end <= len(lines):
                symbols[(*key, counts[key])] = context_syntax.sha(data[line_offsets[start - 1]:line_offsets[end]])
    return files, symbols, limited


def comparison(db, import_id, baseline):
    source, earlier = import_row(db, import_id), import_row(db, baseline)
    if import_id == baseline or (source.repository_key or source.id) != (earlier.repository_key or earlier.id):
        raise HTTPException(422, "Select a different snapshot of the same repository")
    before, after = ready(db, baseline), ready(db, import_id)
    old_files, old_symbols, old_limited = inventory(db, baseline)
    new_files, new_symbols, new_limited = inventory(db, import_id)
    result = context_architecture.drift(before.result["graph"], after.result["graph"],
                                        old_files, new_files, old_symbols, new_symbols)
    result["baseline"] = earlier.snapshot
    result["snapshot"] = source.snapshot
    result["coverage"] = {"baseline": before.result["coverage"], "snapshot": after.result["coverage"],
                          "symbols_limited": old_limited or new_limited,
                          "graph_limited": before.result["graph"]["limited"] or after.result["graph"]["limited"]}
    return result


@router.get("/{import_id}/compare")
def compare(import_id: str, request: Request, baseline: str = Query(pattern=r"^[a-f0-9]{32}$")):
    local_only(request)
    with Session(context_jobs.engine) as db:
        return comparison(db, import_id, baseline)


@router.post("/{import_id}/impact")
def impact(import_id: str, body: Impact, request: Request):
    local_only(request)
    with Session(context_jobs.engine) as db:
        return impact_data(db, import_id, body.files, body.symbol)


def impact_data(db, import_id, files, symbol):
    run = ready(db, import_id)
    graph = run.result["graph"]
    if any(len(path) > 1024 for path in files) or not set(files) <= {node["id"] for node in graph["nodes"]}:
        raise HTTPException(422, "Changed files must belong to the indexed snapshot")
    if symbol:
        if len(files) != 1:
            raise HTTPException(422, "Choose one file for a symbol change")
        source = db.get(RepositoryFile, (import_id, files[0]))
        if not any(context_syntax.safe_text(item["name"]) == symbol for item in source.analysis["symbols"]):
            raise HTTPException(422, "Symbol was not indexed in the changed file")
    return {**context_architecture.impact(graph, set(files)), "symbol": symbol,
            "limited": graph["limited"] or run.result["coverage"]["file_limit"]}


def report_data(db, import_id):
    run = db.get(IntelligenceRun, import_id)
    if run and run.status == "completed":
        return run.result
    return None


def md(value):
    return "".join(f"&#{ord(char)};" if char in "<>&`*_~[]|\\#!" else char
                   for char in str(value).replace("\r", " ").replace("\n", " "))


def markdown_intelligence(result):
    graph = result["graph"]
    lines = ["", "## Repository intelligence", "",
             f"- Indexed blocks {result['coverage']['blocks']}",
             f"- Semantic coverage {md(result['semantics']['status'])}",
             f"- Graph coverage limited {graph['limited'] or result['coverage']['file_limit']}",
             f"- Syntax coverage {md(result['coverage']['syntax'])}",
             f"- Import coverage {md(result['coverage']['imports'])}",
             f"- Dependencies {len(graph['edges'])} across {len(graph['nodes'])} files",
             f"- Circular components {len(graph['cycles'])}",
             f"- Syntactic groups {len(result['clones'])}",
             f"- Semantic similarity candidates {len(result['semantic_candidates'])}", ""]
    if reason := result["semantics"].get("reason"):
        lines.append(md(reason))
    for cycle in graph["cycles"]:
        lines.append("- Cycle " + " -> ".join(map(md, cycle["path"])))
    lines.extend(["", "### Dependencies", ""])
    for edge in graph["edges"]:
        target = edge["target"] or edge["dependency"]
        lines.append(f"- {md(edge['source'])}:{edge['line']} -> {md(target)} ({md(edge['kind'])}, {md(edge['confidence'])})")
    lines.extend(["", "### Duplication evidence", ""])
    for group in result["clones"] + result["semantic_candidates"]:
        score = f" | cosine {group['similarity']:.4f}" if "similarity" in group else f" | SHA-256 {group['fingerprint']}"
        lines.append(f"- {md(group['type'])}{score}. {md(group['evidence'])}")
        lines.extend(f"  - {md(block['file'])}:{block['start_line']}-{block['end_line']} | {md(block['name'])}"
                     for block in group["members"])
        if recommendation := group.get("recommendation"):
            lines.append("  - " + md(recommendation))
    return lines


@router.get("/{import_id}/report/{format}")
def report(import_id: str, format: Literal["json", "markdown"], request: Request,
           baseline: str | None = Query(None, pattern=r"^[a-f0-9]{32}$"),
           changed_file: str | None = Query(None, max_length=1024),
           changed_symbol: str | None = Query(None, max_length=120)):
    local_only(request)
    with Session(context_jobs.engine) as db:
        source = import_row(db, import_id)
        run = ready(db, import_id)
        data = {"snapshot": source.snapshot, "repository": source.name, **run.result}
        if baseline:
            data["drift"] = comparison(db, import_id, baseline)
        if changed_file:
            data["impact"] = impact_data(db, import_id, [changed_file], changed_symbol)
    if format == "json":
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="repoguard-intelligence.json"'})
    lines = [f"# Repository intelligence for {md(data['repository'] or source.kind)}", "", f"Snapshot {data['snapshot']}"]
    lines.extend(markdown_intelligence(data))
    if delta := data.get("drift"):
        lines.extend(["", "## Snapshot comparison", "", f"Baseline {delta['baseline']}", md(delta["interpretation"])])
        for section in ("files", "symbols", "modules", "edges"):
            for change, entries in delta[section].items():
                lines.extend(f"- {section} {change} | {md(entry)}" for entry in entries)
        lines.extend("- New cycle " + " -> ".join(map(md, cycle["path"])) for cycle in delta["new_cycles"])
        lines.extend(f"- New cyclic dependency {md(edge[0])} to {md(edge[1])}" for edge in delta["new_cycle_edges"])
        lines.extend(f"- Coupling {md(item['file'])} | {md(item['before'])} -> {md(item['after'])}" for item in delta["coupling"])
    if traced := data.get("impact"):
        lines.extend(["", "## Potential change impact", "", md(traced["interpretation"]),
                      f"Affected files {traced['total']}"])
        lines.extend("- " + " -> ".join(map(md, item["path"])) for item in traced["affected"])
    return PlainTextResponse("\n".join(lines), media_type="text/markdown",
                             headers={"Content-Disposition": 'attachment; filename="repoguard-intelligence.md"'})
