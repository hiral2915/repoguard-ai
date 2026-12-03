"""Persist T04 results derived from immutable T02 snapshot bytes."""
from collections import Counter
from itertools import combinations
from threading import BoundedSemaphore
from time import monotonic

from sqlalchemy import delete, inspect, select, update
from sqlalchemy.orm import Session

from . import context_architecture as architecture, context_embeddings as embeddings, context_syntax as syntax
from .config import get_settings
from .db import engine
from .dependency_checks import coordinates
from .models import ContextBlock, ContextEmbedding, ContextSyntax, IntelligenceRun, RepositoryFile

slots = BoundedSemaphore(1)
MAX_BLOCKS = 2400
MAX_DECLARATIONS = 12000
MAX_SIMILARITIES = 250
ACTIVE = ("queued", "running")
GENERIC = {"def", "return", "const", "let", "var", "function", "self", "this",
           "value", "result", "data", "item", "true", "false", "none", "null"}
CLONE_GENERIC = GENERIC | {"if", "else", "elif", "for", "in", "while", "and", "or",
                          "not", "switch", "case", "break", "continue", "async", "await"}


def supported_similarity(left, right):
    if not left.get("clone_eligible", True) or not right.get("clone_eligible", True):
        return False
    if left.get("operators") != right.get("operators"):
        return False
    shared = syntax.words(left["text"]) & syntax.words(right["text"])
    return len({word for word in shared - CLONE_GENERIC if word.isidentifier()}) >= 2


def recover():
    if inspect(engine).has_table(IntelligenceRun.__tablename__):
        with Session(engine) as db:
            db.execute(update(IntelligenceRun).where(IntelligenceRun.status.in_(ACTIVE))
                       .values(status="failed", result={"error": "Indexing was interrupted."}))
            db.commit()


def embedding_results(blocks, model, threshold, deadline):
    if not model:
        return [], {"status": "UNAVAILABLE", "reason": "No local embedding model is configured.", "threshold": threshold}
    if not blocks:
        return [], {"status": "NOT_SUPPORTED", "reason": "No eligible code blocks were indexed.", "threshold": threshold}
    distinct = {}
    for block in blocks:
        distinct.setdefault(block["content_key"], block)
    keys = list(distinct)[:embeddings.SEMANTIC_LIMIT]
    vectors = {}
    reused = 0
    try:
        for offset in range(0, len(keys), embeddings.BATCH):
            if monotonic() >= deadline:
                break
            group = keys[offset:offset + embeddings.BATCH]
            with Session(engine) as db:
                found = db.scalars(select(ContextEmbedding).where(
                    ContextEmbedding.model == model, ContextEmbedding.content_key.in_(group))).all()
                vectors.update((row.content_key, row.vector) for row in found)
                reused += len(found)
                missing = [key for key in group if key not in vectors]
                if missing:
                    encoded = embeddings.encode([distinct[key]["text"] for key in missing])
                    for key, vector in zip(missing, encoded, strict=True):
                        db.add(ContextEmbedding(content_key=key, model=model, vector=vector))
                        vectors[key] = vector
                    db.commit()
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
        return [], {"status": "UNAVAILABLE", "reason": "The local model or embedding runtime could not encode this snapshot.",
                    "threshold": threshold}
    representatives = {}
    for block in blocks:
        if block["content_key"] in vectors:
            representatives.setdefault(block["content_key"], []).append(block)
    candidates = []
    for left, right in combinations(representatives, 2):
        score = embeddings.similarity(vectors[left], vectors[right])
        if score is None or score < threshold:
            continue
        a = representatives[left][0]
        b = representatives[right][0]
        if a["file"] == b["file"]:
            alternative = next((item for item in representatives[right] if item["file"] != a["file"]), None)
            if alternative is None:
                a = next((item for item in representatives[left] if item["file"] != b["file"]), None)
            else:
                b = alternative
        pair = (a, b) if a and (a["fingerprint"], a["language"]) != (b["fingerprint"], b["language"]) else None
        if pair and supported_similarity(*pair):
            candidates.append((score, pair[0], pair[1]))
    candidates.sort(key=lambda item: (-item[0], item[1]["file"], item[2]["file"]))
    result = [{"type": "semantic_candidate", "similarity": round(score, 4),
               "evidence": "Local cosine similarity with shared code terms and matching arithmetic operators. Equivalence is unverified.",
               "recommendation": "Compare inputs, outputs, and edge cases before consolidating.",
               "members": [syntax.location(a), syntax.location(b)]}
              for score, a, b in candidates[:MAX_SIMILARITIES]]
    incomplete = len(vectors) < len(distinct) or len(candidates) > MAX_SIMILARITIES
    return result, {"status": "UNVERIFIED" if incomplete else "PASSED", "threshold": threshold,
                    "model": model, "candidates": len(distinct), "embedded": len(vectors), "reused": reused,
                    "reason": "The embedding or result limit was reached." if incomplete else None}


def source_batch(import_id, after):
    query = select(RepositoryFile.path, RepositoryFile.language, RepositoryFile.digest, RepositoryFile.data).where(
        RepositoryFile.import_id == import_id)
    if after is not None:
        query = query.where(RepositoryFile.path > after)
    with Session(engine) as db:
        return db.execute(query.order_by(RepositoryFile.path).limit(12)).all()


def run(import_id):
    deadline = monotonic() + 90
    try:
        with Session(engine) as db:
            job = db.get(IntelligenceRun, import_id)
            job.status = "running"
            db.execute(delete(ContextBlock).where(ContextBlock.import_id == import_id))
            db.commit()
        syntax_status, graph_status = Counter(), Counter()
        declarations, files, blocks = [], [], []
        python_externals = set()
        reused, processed = 0, 0
        after = None
        block_limited = import_limited = False
        while monotonic() < deadline:
            rows = source_batch(import_id, after)
            if not rows:
                break
            with Session(engine) as db:
                cache = {}
                for path, language, digest, data in rows:
                    files.append((path, language))
                    if path.rsplit("/", 1)[-1].startswith("requirements") and path.endswith(".txt"):
                        python_externals.update(name.lower().replace("-", "_") for _, name, _, _ in coordinates(path, data)[0])
                    cache_key = syntax.sha(f"{syntax.VERSION}:{language}:{digest}".encode())
                    parsed = cache.get(cache_key)
                    if parsed is None:
                        existing = db.get(ContextSyntax, cache_key)
                        parsed = existing.payload if existing else None
                    if parsed is None:
                        try:
                            parsed = syntax.extract(language, data)
                            status, refs = architecture.imports(language, data)
                            parsed = {**parsed, "import_status": status,
                                      "imports": [(name, line, names[:128]) for name, line, names in refs[:800]],
                                      "imports_limited": len(refs) > 800 or any(len(names) > 128 for _, _, names in refs[:800])}
                        except (ValueError, LookupError, RuntimeError, RecursionError):
                            parsed = {"status": "ERROR", "blocks": [], "import_status": "ERROR", "imports": []}
                        if language in syntax.SUPPORTED:
                            db.add(ContextSyntax(key=cache_key, payload=parsed))
                    elif language in syntax.SUPPORTED:
                        reused += 1
                    cache[cache_key] = parsed
                    syntax_status[parsed["status"]] += 1
                    graph_status[parsed["import_status"]] += 1
                    for item in parsed["blocks"]:
                        if len(blocks) == MAX_BLOCKS:
                            block_limited = True
                            break
                        item = {**item, "file": path, "language": language}
                        db.add(ContextBlock(import_id=import_id, position=len(blocks),
                                            content_key=item["content_key"], payload=item))
                        blocks.append(item)
                    remaining = MAX_DECLARATIONS - len(declarations)
                    if parsed.get("imports_limited") or len(parsed["imports"]) > remaining:
                        import_limited = True
                    declarations.extend((path, *ref) for ref in parsed["imports"][:remaining])
                    after = path
                    processed += 1
                db.execute(update(IntelligenceRun).where(IntelligenceRun.import_id == import_id)
                           .values(processed=processed))
                db.commit()
        graph = architecture.graph_for(files, declarations, python_externals)
        graph["limited"] |= import_limited
        clones = syntax.syntactic_groups(blocks)
        semantic, state = embedding_results(blocks, embeddings.model_key(), get_settings().semantic_threshold, deadline)
        with Session(engine) as db:
            job = db.get(IntelligenceRun, import_id)
            job.status = "completed"
            job.result = {"graph": graph, "clones": clones, "semantic_candidates": semantic, "semantics": state,
                          "coverage": {"syntax": dict(syntax_status), "imports": dict(graph_status),
                                       "block_limit": block_limited, "file_limit": processed < job.total,
                                       "syntax_reused": reused, "blocks": len(blocks)}}
            db.commit()
    except Exception:
        with Session(engine) as db:
            db.execute(update(IntelligenceRun).where(IntelligenceRun.import_id == import_id).values(
                status="failed", result={"error": "Snapshot intelligence indexing failed."}))
            db.commit()
    finally:
        slots.release()


def ranked_search(db, import_id, query, semantic_coverage):
    query = syntax.safe_text(query).strip().replace("\\", "/")
    exact = query.casefold().removeprefix("./")
    terms = syntax.words(query) - GENERIC
    vectors = {}
    backend = None
    semantic_status = "UNAVAILABLE"
    model = semantic_coverage.get("model")
    if model and model == embeddings.model_key():
        try:
            vector = embeddings.encode([query])[0]
            vectors, backend = embeddings.nearest(db, import_id, model, vector)
            semantic_status = semantic_coverage["status"] if vectors else "UNAVAILABLE"
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
            pass

    def rank(block, cosine=None):
        path, name = block["file"].casefold(), block["name"].casefold()
        if path == exact:
            tier = 4
        elif name == exact and block["kind"] != "file":
            tier = 3
        elif path.rsplit("/", 1)[-1] == exact:
            tier = 2
        else:
            tier = 0
        text = block["text"]
        names = syntax.words(block["name"])
        searchable = names | syntax.words(block["file"] + " " + text)
        lexical = bool(terms and terms <= searchable)
        if not tier and lexical:
            tier = 1
        if not tier and (cosine is None or cosine < 0.75 or "/" in query or not terms):
            return None
        keyword = float(lexical or tier >= 2)
        score = min(1.0, 0.7 * keyword + 0.2 * bool(terms and terms <= names)
                    + 0.1 * max(0.0, cosine or 0.0))
        return tier, score, keyword, cosine, block

    rows = db.execute(select(ContextBlock.position, ContextBlock.payload).where(
        ContextBlock.import_id == import_id).order_by(ContextBlock.position).execution_options(yield_per=32))
    scored = []
    indexed = set()
    for position, block in rows:
        indexed.add((block["file"], block["name"], block["start_line"]))
        if hit := rank(block, vectors.get(position)):
            scored.append(hit)

    def order(hit):
        return -hit[0], -hit[1], not bool(hit[4]["text"]), hit[4]["file"], hit[4]["start_line"] or 0

    paths = select(RepositoryFile.path, RepositoryFile.language, RepositoryFile.analysis).where(
        RepositoryFile.import_id == import_id).execution_options(yield_per=24)
    for path, language, index in db.execute(paths):
        for item in index.get("symbols") or []:
            name = syntax.safe_text(item["name"])
            if (path, name, item["start_line"]) not in indexed:
                item = {**item, "name": name, "file": path, "language": language, "text": ""}
                if hit := rank(item):
                    scored.append(hit)
        item = {"file": path, "name": syntax.safe_text(path.rsplit("/", 1)[-1]), "kind": "file",
                "language": language, "start_line": None, "end_line": None, "text": ""}
        if hit := rank(item):
            scored.append(hit)
        if len(scored) > 200:
            scored = sorted(scored, key=order)[:30]

    scored.sort(key=order)
    highest = scored[0][0] if scored else 0
    results = []
    visible = [hit for hit in scored if hit[0] >= (highest if highest >= 2 else min(highest, 1))]
    files_with_blocks = {hit[4]["file"] for hit in visible if hit[4]["kind"] != "file"}
    for _, weight, keyword, score, block in visible:
        if block["kind"] == "file" and block["file"] in files_with_blocks:
            continue
        lines = block["text"].splitlines()
        index = next((i for i, line in enumerate(lines) if terms and terms <= syntax.words(line)), 0)
        start = max(0, index - 2)
        snippet = "\n".join(lines[start:start + 9])[:1100] or None
        results.append({**syntax.location(block), "language": block["language"], "snippet": snippet,
                        "snippet_start": block["start_line"] + start if snippet else None,
                        "keyword_score": keyword, "similarity": round(score, 4) if score is not None else None,
                        "rank_score": round(weight, 4)})
        if len(results) == 30:
            break
    return {"results": results, "semantic_status": semantic_status, "vector_backend": backend}
