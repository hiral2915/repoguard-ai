from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import context_embeddings, context_jobs, context_syntax, scan_jobs
from app.api import repositories
from app.config import get_settings
from app.db import Base, make_engine
from app.main import app
from app.models import ContextBlock, ContextEmbedding, IntelligenceRun
from .test_ingestion import make_zip

FIXTURE = Path(__file__).parent / "fixtures" / "t04"
ROOT = "/api/intelligence"


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = make_engine(f"sqlite:///{tmp_path / 'context.db'}")
    Base.metadata.create_all(db)
    for module in (repositories, context_jobs, scan_jobs):
        monkeypatch.setattr(module, "engine", db)
    monkeypatch.setattr(get_settings(), "embedding_model_dir", "")
    monkeypatch.setattr(get_settings(), "embedding_model_version", "")

    async def loopback(scope, receive, send):
        await app(dict(scope, client=("127.0.0.1", 50000)), receive, send)

    with TestClient(loopback, base_url="http://127.0.0.1") as client:
        yield client
    db.dispose()


def upload(client, files, *, baseline=None, name="project.zip"):
    params = {"filename": name, **({"base_import": baseline} if baseline else {})}
    response = client.post("/api/repositories/imports/zip", params=params, content=make_zip(*files),
                           headers={"Content-Type": "application/zip"})
    assert response.status_code == 202
    return response.json()["id"]


def start(client, import_id, view="architecture"):
    assert client.post(f"{ROOT}/{import_id}").status_code == 202
    result = client.get(f"{ROOT}/{import_id}", params={"view": view}).json()
    assert result["status"] == "completed", result
    return result


def test_exact_renamed_unrelated_and_redacted_search(client):
    exact = (FIXTURE / "exact.py").read_bytes()
    files = [(path.name, path.read_bytes()) for path in FIXTURE.iterdir()]
    files.extend([("copy.py", exact), ("notes.txt", "outside supported syntax"),
                  ("credentials.py", 'def known_marker():\n    password = "synthetic-token-for-fixture"\n'
                                     '    # do not display fixture credentials\n    numeric_key = 296481079\n'
                                     '    label = password.upper()\n    return label + str(numeric_key)\n')])
    import_id = upload(client, files)
    result = start(client, import_id, "quality")
    assert result["semantics"]["status"] == "UNAVAILABLE"
    assert result["coverage"]["syntax"]["NOT_SUPPORTED"] == 1
    assert len(result["clones"]) == 1
    group = result["clones"][0]
    assert {item["file"] for item in group["members"]} == {"exact.py", "copy.py", "renamed.py"}
    assert len(group["fingerprint"]) == 64 and group["members"][0]["start_line"] == 1
    query = client.post(f"{ROOT}/{import_id}/search", json={"query": "known marker"}).json()
    assert query["results"][0]["name"] == "known_marker"
    text = query["results"][0]["snippet"]
    assert "[REDACTED]" in text and not any(value in text for value in
                                           ("synthetic-token-for-fixture", "display fixture", "296481079"))
    metadata = client.post(f"{ROOT}/{import_id}/search", json={"query": "notes"}).json()["results"]
    assert metadata[0]["file"] == "notes.txt" and metadata[0]["snippet"] is None
    another = upload(client, [("different.py", (FIXTURE / "unrelated.py").read_bytes())])
    start(client, another)
    assert not client.post(f"{ROOT}/{another}/search", json={"query": "known marker"}).json()["results"]
    with Session(context_jobs.engine) as db:
        assert db.get(IntelligenceRun, import_id).status == "completed"
        assert db.scalar(select(func.count()).select_from(ContextBlock).where(ContextBlock.import_id == import_id)) >= 5


def test_real_semantic_calibration_short_embeddings_and_cache(client, monkeypatch):
    model = Path(__file__).resolve().parents[1] / ".venv" / "t04-model"
    if not (model / "model.safetensors").is_file() or not (model / "revision.txt").is_file():
        pytest.skip("Pinned offline T04 fixture model is unavailable")
    settings = get_settings()
    monkeypatch.setattr(settings, "embedding_model_dir", str(model))
    monkeypatch.setattr(settings, "embedding_model_version", (model / "revision.txt").read_text().strip())
    monkeypatch.setattr(settings, "semantic_threshold", 0.70)
    files = {path.name: path.read_bytes() for path in FIXTURE.glob("*.py")}
    files["opposite.py"] = files["exact.py"].replace(b"price_total", b"opposite_total").replace(b"amount + tax", b"amount - tax")
    files["short.py"] = b"def clamp_min(value):\n    return max(value, 0)\n"
    blocks = {name: context_syntax.extract("python", raw)["blocks"][0] for name, raw in files.items()}
    vectors = dict(zip(blocks, context_embeddings.encode([item["text"] for item in blocks.values()]), strict=True))
    positive = context_embeddings.similarity(vectors["exact.py"], vectors["similar.py"])
    unrelated = context_embeddings.similarity(vectors["exact.py"], vectors["unrelated.py"])
    opposite = context_embeddings.similarity(vectors["exact.py"], vectors["opposite.py"])
    print(f"Fixture cosine: related={positive:.4f}, unrelated={unrelated:.4f}, arithmetic negative={opposite:.4f}")
    assert unrelated < settings.semantic_threshold <= min(positive, opposite)

    import_id = upload(client, list(files.items()))
    first = start(client, import_id, "quality")
    assert first["semantics"]["status"] == "PASSED"
    assert first["semantics"]["embedded"] == len(files)
    pairs = [frozenset(item["file"] for item in pair["members"]) for pair in first["semantic_candidates"]]
    assert frozenset(("exact.py", "similar.py")) in pairs
    assert all(not pair & {"short.py", "unrelated.py", "opposite.py"} for pair in pairs)
    assert len(pairs) == len(set(pairs))
    rank = client.post(f"{ROOT}/{import_id}/search", json={"query": "clamp_min"}).json()
    assert rank["vector_backend"] == "portable cosine"
    assert [item["name"] for item in rank["results"]] == ["clamp_min"]
    assert "max(value, 0)" in rank["results"][0]["snippet"]
    assert rank["results"][0]["similarity"] is not None
    reopened = make_engine(str(context_jobs.engine.url))
    try:
        with Session(reopened) as db:
            assert db.get(IntelligenceRun, import_id).result["semantic_candidates"] == first["semantic_candidates"]
            assert db.scalar(select(func.count()).select_from(ContextEmbedding)) == len(files)
    finally:
        reopened.dispose()
    second = start(client, import_id, "quality")
    assert second["semantics"]["reused"] == len(files)
    monkeypatch.setattr(settings, "embedding_model_version", settings.embedding_model_version + "-next")
    assert start(client, import_id, "quality")["semantics"]["reused"] == 0


def test_exact_path_and_symbol_prioritize_redacted_short_snippets(client):
    job = upload(client, [
        ("src/lookup.py", 'def resolve_item():\n    return "GET", 2\n'),
        ("other/lookup.py", 'def resolve():\n    return "private string"\n'),
        ("comment.py", 'def describe():\n    return "resolve_item"\n'),
        ("credentials.py", 'def pin():\n    return 42\n'),
    ])
    start(client, job)

    def search(query):
        return client.post(f"{ROOT}/{job}/search", json={"query": query}).json()["results"]

    path = search(r"src\lookup.py")
    assert [hit["file"] for hit in path] == ["src/lookup.py"]
    assert '"GET", 2' in path[0]["snippet"]
    symbol = search("resolve_item")
    assert [hit["name"] for hit in symbol] == ["resolve_item"]
    assert search("resolve unknown") == []
    assert "42" not in search("pin")[0]["snippet"]


def test_graph_drift_transitive_impact_and_both_exports(client):
    old = [("pkg/a.py", "from .b import helper\nimport not_in_snapshot\nimport json\n"),
           ("pkg/b.py", "def helper(value):\n    result = value + 2\n    return result\n"),
           ("entry.py", "import pkg.a\n"), ("obsolete.txt", "remove"),
           ("web/index.ts", 'import { load } from "./loader";\nimport thing from "npm-dependency";\n'
                            'import protectedSource from "https://user:fixture-password@invalid.example/module";\n'),
           ("web/loader.ts", "export function load() { const x = 21 * 2; return x + 1; }")]
    new = [(path, value) for path, value in old if path not in {"pkg/b.py", "obsolete.txt"}]
    new.extend([("pkg/b.py", "from . import a\ndef helper(value):\n    result = value + 4\n    return result\n"),
                ("new_module.py", "def new_feature(value):\n    intermediate = value - 5\n    return intermediate\n")])
    before_id = upload(client, old)
    after_id = upload(client, new, baseline=before_id)
    first, second = start(client, before_id), start(client, after_id)
    assert first["graph"]["cycles"] == []
    assert second["graph"]["cycles"][0]["members"] == ["pkg/a.py", "pkg/b.py"]
    edges = second["graph"]["edges"]
    assert any(e["dependency"] == "not_in_snapshot" and e["kind"] == "unresolved" for e in edges)
    assert any(e["dependency"] == "json" and e["kind"] == "external" for e in edges)
    assert any(e["target"] == "web/loader.ts" and e["confidence"].startswith("inferred") for e in edges)
    assert any(e["dependency"] == "[REDACTED]" and e["kind"] == "unresolved" for e in edges)
    assert "fixture-password" not in str(edges)
    assert any(e["target"] == "pkg/b.py" and e["confidence"] == "resolved" for e in edges)
    delta = client.get(f"{ROOT}/{after_id}/compare", params={"baseline": before_id}).json()
    assert delta["files"] == {"added": ["new_module.py"], "removed": ["obsolete.txt"], "modified": ["pkg/b.py"]}
    assert delta["new_cycles"] and delta["new_cycle_edges"] and delta["coupling"]
    assert any(item[:2] == ["pkg/b.py", "helper"] for item in delta["symbols"]["modified"])
    assert delta["modules"]["added"] == ["new_module.py"]
    impact = client.post(f"{ROOT}/{after_id}/impact", json={"files": ["pkg/b.py"], "symbol": "helper"}).json()
    targets = {item["file"]: item for item in impact["affected"]}
    assert targets["pkg/a.py"]["distance"] == 1
    assert targets["entry.py"]["path"] == ["entry.py", "pkg/a.py", "pkg/b.py"]
    assert client.post(f"{ROOT}/{after_id}/impact", json={"files": ["../outside"]}).status_code == 422
    unrelated = upload(client, old)
    start(client, unrelated)
    assert client.get(f"{ROOT}/{after_id}/compare", params={"baseline": unrelated}).status_code == 422
    report = client.get(f"{ROOT}/{after_id}/report/json", params={"baseline": before_id}).json()
    assert report["drift"]["files"]["modified"] == ["pkg/b.py"]
    assert any(e["target"] == "web/loader.ts" for e in report["graph"]["edges"])
    markdown = client.get(f"{ROOT}/{after_id}/report/markdown", params={"baseline": before_id})
    assert markdown.is_success and "## Snapshot comparison" in markdown.text
    assert "- files modified | pkg/b.py" in markdown.text
    assert "- New cycle pkg/a.py -> pkg/b.py -> pkg/a.py" in markdown.text
    assert "fixture-password" not in markdown.text
    export = client.get(f"{ROOT}/{after_id}/report/json", params={"changed_file": "pkg/b.py", "changed_symbol": "helper"})
    assert export.json()["impact"]["total"] == 2
    scan = client.post("/api/scans", json={"import_id": after_id}).json()["id"]
    assert client.get(f"/api/scans/{scan}/report/json").json()["intelligence"]["graph"]["cycles"]


@pytest.mark.parametrize(("language", "source", "kind"), [
    ("javascript", "function sum(a,b) { const result = a+b; const next = result*2; return next + 5; }", "function_declaration"),
    ("typescript", "class Engine { calc(a: number) { const first=a+5; return first*2; } identity(){return this;} }", "class_declaration"),
    ("java", "class Motor { int adjust(int input) { int first=input+5; return first*2; } }", "method_declaration"),
    ("go", "package sample\nfunc adjust(input int) int { first := input + 5; return first*2 }", "function_declaration"),
    ("rust", "fn adjust(input: i32) -> i32 { let first = input + 5; return first * 2; }", "function_item"),
    ("csharp", "class Motor { int Adjust(int input) { int first=input+5; return first*2; } }", "method_declaration"),
])
def test_language_aware_ast_blocks(language, source, kind):
    result = context_syntax.extract(language, source.encode())
    assert result["status"] == "PASSED"
    assert any(block["kind"] == kind for block in result["blocks"])


def test_different_literals_and_operators_do_not_match():
    raw = (FIXTURE / "exact.py").read_bytes()
    docs = [context_syntax.extract("python", data)["blocks"][0] for data in
            (raw, raw.replace(b" + 5", b" - 5"), raw.replace(b" + 5", b" + 6"))]
    assert len({item["fingerprint"] for item in docs}) == 3
    assert not context_syntax.extract("python", b"def trivial():\n    return 1\n")["blocks"][0]["clone_eligible"]
