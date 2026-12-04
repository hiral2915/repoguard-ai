# RepoGuard AI

## Install and migrate

Windows PowerShell, with Python 3.12 and Node.js. Reuse the existing backend virtual environment if present.

```powershell
cd backend
# First setup only: py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
# First setup only: Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m alembic upgrade head

cd ..\frontend
npm.cmd ci
# First setup only: Copy-Item .env.example .env.local
```

## Start

From the repository root, use two terminals.

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.main
```

```powershell
cd frontend
npm.cmd run dev
```

Open the dashboard at http://127.0.0.1:3000 and API docs at http://127.0.0.1:8000/docs.

## Import and index a repository

Open **Repositories**, select a ZIP, a public GitHub repository URL, or a local folder, and submit. For folder imports, set `REPOGUARD_IMPORT_ROOT` in `backend/.env` to a trusted local directory, restart the backend, and enter an absolute path inside that directory. Public GitHub imports capture the default branch. Select an import in history and choose **Open analysis** to see its scan counts, language distribution, searchable file tree, and extracted declarations. Submit a source again to capture a new snapshot and reuse unchanged file analysis.

The single-worker local importer stores captured UTF-8 files in the configured database. The limits are 16 MiB for ZIP uploads/downloads, 32 MiB for expanded archives or captured folder content, 512 KiB per indexed file, and 5,000 entries. Common vendor, generated, minified, key, and environment files are skipped. ZIPs are read directly without extracting to disk. Imported code is never executed. Treat the database as repository data because eligible files can contain sensitive content.

### Tested language capabilities

Each row with parsing support has at least one passing Tree-sitter fixture. Symbols and imports cover selected declaration forms and carry 1-based line ranges. Imports are syntax records. Resolution, metrics, security checks, and test execution are outside this batch.

| Language | Inventory | Parse | Symbols | Imports |
| --- | --- | --- | --- | --- |
| Python, JavaScript, TypeScript, TSX | Yes | Yes | Yes | Yes |
| Java, C, C++, C#, Go, Rust | Yes | Yes | Yes | Yes |
| PHP, Kotlin, Swift | Yes | Yes | Yes | Yes |
| Ruby | Yes | Yes | Yes | NOT_SUPPORTED |
| CSS | Yes | Yes | NOT_SUPPORTED | Yes |
| SQL, HTML, JSON, YAML, Dockerfile | Yes | Yes | NOT_SUPPORTED | NOT_SUPPORTED |
| Other UTF-8 text | Yes | NOT_SUPPORTED | NOT_SUPPORTED | NOT_SUPPORTED |

Parser failures and syntax errors appear as `ERROR`. Capped extraction appears as `UNVERIFIED`. Import status describes the capture job independently of file parse status.

## Test and build

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic check
```

```powershell
cd frontend
npm.cmd run typecheck
npm.cmd run build
```

Local verification covered 34 backend tests, SQLite migration 0002, TypeScript and the production build, 12 dashboard routes, theme persistence, and a live public GitHub import.

## Optional PostgreSQL and pgvector

Run `docker compose up -d db` from the repository root and configure `REPOGUARD_DATABASE_URL` in `backend/.env` using the PostgreSQL example. Run the same Alembic upgrade from `backend`. Live PostgreSQL and pgvector connectivity remain unverified.

## Scan an immutable snapshot

In **Analysis**, select a completed import and click **Run quality and security scan**. Adjust thresholds before starting. The scan reads persisted files. Review findings in **Security** and **Quality**, and download the scan status, coverage and findings from **Reports**. Cancel from Analysis. Failed and cancelled exports can contain partial results.

### QualityGuard v1

| Metric | Coverage and formula |
| --- | --- |
| LOC | Nonblank physical lines in every captured text file. Callable LOC uses its inclusive line range. |
| Cyclomatic complexity | Python and JS/TS/TSX callable baseline 1 plus recognized decisions. Python counts branches, loops, handlers, match arms, comprehensions and extra Boolean operands. JS/TS counts branches, loops, catch, switch cases, ternaries and short-circuit operators. Nested callables are counted separately. |
| Cognitive complexity and nesting | Sum of decisions plus the enclosing control-flow depth at each nesting decision. Nesting is the peak control-flow depth. This definition is local to RepoGuard. |
| Maintainability | Python only. Project formula using file LOC and file-wide decisions. Halstead volume is token count times log2 of distinct tokens, treating Python punctuation/operators as operators and names, literals and keywords as operands. Recorded only for positive volume and LOC. |
| Documentation coverage | Documented / eligible Python functions, methods and classes whose names do not begin with an underscore. |
| Fan-out | Distinct import declaration texts where T02 import extraction passed. Module resolution and testability beyond this proxy are pending. |
| Heuristics | Threshold breaches, Python pass-only exception handlers, potentially repeated nested sorts, and comments with configured token overlap against nearby code. |

Scan settings and metrics are persisted. The Quality page lists unavailable metrics by file. Extracted callable metrics are capped at 500 per file. Findings are capped at 5,000 per scan with explicit partial coverage.

### SecureGuard and optional tools

Built-in checks flag credential-like literals in captured text, Python shell-enabled subprocess and pickle deserialization calls, and floating Dockerfile latest tags. Evidence omits raw source snippets and secret values. Static matches are review items. OSV exact-version matches confirm advisory applicability to the declared version. They do not establish runtime reachability.

Dependency lookup is off by default. Opting in sends only package coordinates to OSV, PyPI, and npm. It supports pinned Python requirements and npm lockfile v2/v3 entries. Public-registry 404s are review signals. Failed lookups and other manifests leave coverage incomplete.

Security shows exposure categories and advisory metadata where available. Quality shows measured complexity, maintainability, documentation coverage, and import fan-out separately from threshold violations. JSON and Markdown include coverage, quality aggregates, redacted findings, and recorded advisory details. Completed means the scan job finished. OSV may confirm an affected version while overall coverage remains `UNVERIFIED` due to unsupported inputs, the 50-coordinate limit, or incomplete responses. New scans record lookup counts and reasons. Earlier scans can recover exact-line PyPI coordinates from their captured manifests. Rescan with lookup enabled to collect missing advisory metadata.

### Native Windows scanner verification

Docker is optional for the local workflow and native fixture checks. Install Semgrep into a separate Python environment with `python -m pip install semgrep`. Gitleaks and Trivy publish native Windows ZIPs with release checksums. Use reviewed Semgrep rules with telemetry and version checks disabled, Gitleaks with `--redact=100`, and Trivy config checks with updates disabled when checking trusted fixtures. Automated scanning of imported snapshots uses the existing isolated image runner when configured. Native binaries were checked directly on trusted fixtures and are not auto-started by the application.

For the optional isolated runner, configure trusted local image IDs in `backend/.env.example`. Semgrep requires reviewed local rules. Trivy vulnerability scanning requires a pre-seeded offline cache at `/var/lib/repoguard-trivy`. The runner mounts input read-only, disables networking, and limits CPU, memory, runtime and output. Missing scanners and partial checks appear in Coverage.

Native installation and CLI documentation are available from the projects. [Semgrep Windows installation](https://semgrep.dev/products/community-edition/), [Semgrep CLI](https://docs.semgrep.dev/cli-reference), [Gitleaks releases](https://github.com/gitleaks/gitleaks/releases), [Trivy Windows installation](https://trivy.dev/docs/v0.57/getting-started/installation/).

## Snapshot intelligence and architecture

Upgrade SQLite with `alembic upgrade head` and install frontend dependencies with `npm.cmd ci`. T04 adds NetworkX to the backend requirements and React Flow to the frontend lockfile. The default workflow uses SQLite and keyword search with no model, Docker, or paid API.

1. Import a repository in **Repositories**. For a second ZIP, use **ZIP repository** to link it to a completed import of the same repository. New GitHub and folder imports derive lineage from their canonical source. Older folder and GitHub imports lack lineage. Import both captures again to compare them.
2. Open **Analysis**, select a completed snapshot, and choose **Index snapshot** under Snapshot intelligence. Reindex older snapshots to apply the T04 follow-up. Search for a file, symbol, or code term. Comments, arbitrary strings, larger numbers, and recognizable credentials are redacted. Small integers and a limited set of protocol and encoding constants remain visible outside credential-like blocks. File and symbol metadata can match when a source snippet is unavailable.
3. In **Architecture**, search or filter the React Flow graph, select a node, and examine its fan-in, fan-out, and import evidence. Select a file and optionally an indexed symbol, then choose **Trace impact**. Dashed edges represent inferred or unresolved relationships. Impact paths describe possible static effects. Preview limits are displayed in the UI.
4. Index both linked snapshots, select the newer one, pick the older snapshot under **Snapshot comparison**, and choose **Compare snapshots**. View file, symbol, module, edge, cycle, and coupling changes. Comparisons record observed drift. Architectural policy evaluation and runtime confirmation are outside this batch.
5. **Quality** shows cross-file AST clone groups and semantic similarity candidates. **Reports** downloads snapshot intelligence. Architecture exports can include the selected comparison or impact path. T03 exports include T04 results when the same snapshot has a completed intelligence index.

### Coverage and bounds

| Feature | Coverage |
| --- | --- |
| AST fingerprints | Python, JavaScript, TypeScript, TSX, Java, Go, Rust, and C# for supported nontrivial functions, methods, and classes. Normalization preserves syntax, operators, literal identity, and direct callee names. It canonicalizes plain identifier occurrences and ignores comments and whitespace. |
| Dependency resolution | Python imports and JS/TS/TSX static ESM imports and re-exports. Python relative modules resolve in captured packages. Absolute module roots, pinned package-name matches, JS package specifiers and extension/index lookups are inferred. Dynamic imports, CommonJS, build aliases, and other languages' resolvers are outside coverage. |
| Similarity | Local cosine similarity over normalized vectors. The default threshold is 0.85. Candidates also need shared code identifiers and matching arithmetic-operator sets. Short supported functions can be embedded for search. Clone detection retains its nontrivial-block requirement. |
| Hybrid search | Exact paths, symbols and basenames take precedence. Other keyword results require every meaningful term. Semantic-only results are a fallback at cosine 0.75 or higher. Each query returns up to 30 scored records. |

Syntax and dependency extraction are reused by file digest and algorithm version. Embeddings are reused by redacted code content and configured model revision. A job indexes up to 2,400 eligible code blocks, 10,000 graph relationships, and 180 unique embedded blocks. Per-file extraction, diff symbols, graph previews, and impact paths also have limits. Coverage labels distinguish unsupported languages, incomplete indexing, and unavailable embeddings.

ZIP imports normalize Windows backslashes to forward slashes before validation. Drive, UNC, parent-traversal, device, stream and conflicting paths are rejected. Archives are still read without filesystem extraction.

### Optional local embeddings

From `backend`, install the optional CPU stack and download a reviewed safetensors model revision. This explicit install downloads model artifacts. RepoGuard loads the model locally and sends no code or queries to the model host.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-embeddings.txt
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Kodikalaiyarasan/all-MiniLM-L6-v2-tech-code-search', revision='e4f57b4b0c3d94fd7eca971b7748391d51e86f58', allow_patterns=['*.json','model.safetensors','vocab.txt'], local_dir='.venv/t04-model')"
'e4f57b4b0c3d94fd7eca971b7748391d51e86f58' | Set-Content -Encoding ascii .venv/t04-model/revision.txt
```

Set `REPOGUARD_EMBEDDING_MODEL_DIR=.venv/t04-model` and `REPOGUARD_EMBEDDING_MODEL_VERSION=e4f57b4b0c3d94fd7eca971b7748391d51e86f58` in `backend/.env`. Restart the backend and reindex the snapshot. Adjust `REPOGUARD_SEMANTIC_THRESHOLD` for the selected model. Update the revision setting when changing weights. Missing or incompatible models report `UNAVAILABLE`. The loader accepts reviewed standard Sentence Transformers modules and up to 512 MiB of safetensors weights, with remote code disabled. [Example code-search model](https://huggingface.co/Kodikalaiyarasan/all-MiniLM-L6-v2-tech-code-search)

For PostgreSQL with the vector extension installed, set `REPOGUARD_USE_PGVECTOR=true` to use database cosine distance for semantic retrieval. The same embedding cache uses portable JSON and SQLite falls back to application cosine. The optional PostgreSQL path uses exact distance over scoped cached vectors. [pgvector cosine distance](https://github.com/pgvector/pgvector#querying)

### Reproduce the architecture check

From the repository root, create two scratch ZIPs.

```powershell
$rgFixture = Join-Path $env:TEMP ("repoguard-t04-" + [guid]::NewGuid())
New-Item -ItemType Directory (Join-Path $rgFixture "pkg") -Force
Copy-Item backend/tests/fixtures/t04/* $rgFixture
'import pkg.a' | Set-Content (Join-Path $rgFixture "entry.py")
'from .b import helper' | Set-Content (Join-Path $rgFixture "pkg/a.py")
@('def helper(value):', '    total = value + 2', '    return total') |
  Set-Content (Join-Path $rgFixture "pkg/b.py")
Compress-Archive (Join-Path $rgFixture '*') ($rgFixture + "-baseline.zip")
@('from . import a', 'def helper(value):', '    total = value + 4', '    return total') |
  Set-Content (Join-Path $rgFixture "pkg/b.py")
Compress-Archive (Join-Path $rgFixture '*') ($rgFixture + "-changed.zip")
```

Import the baseline ZIP, then import the changed ZIP linked to the baseline. Index both. On the changed snapshot, verify a circular component containing `pkg/a.py` and `pkg/b.py`. Trace `pkg/b.py` and verify the transitive path from `entry.py` through `pkg/a.py`. Compare against the baseline and verify the modified file, changed dependency edge, and new cycle. In Quality, expand the normalized clone group for `price_total` and `adjusted_total`. In Analysis, search for `price total` and verify a redacted code snippet. Download the comparison and impact reports and check the same paths in the exports.

For an optional model check, use the pinned model and set `REPOGUARD_SEMANTIC_THRESHOLD=0.70`, then restart and reindex. In the updated fixture the similar and unrelated pairs scored 0.7890 and 0.3571. A subtraction variant scored 0.8735 and was excluded by the operator check. The fixture demonstrates why cosine needs supporting evidence. The normal default remains 0.85.

## AI assistant and consolidated reports

From `backend`, install `requirements.txt` and run `alembic upgrade head`. Migration `0006` adds non-secret provider preferences, scoped responses, and approval state. T01-T04 scans and every report format work without a provider or API key.

### Local verification

1. Install Ollama for your platform. Start it on `127.0.0.1:11434` with cloud disabled. For a Windows PowerShell terminal launching Ollama directly, set `$env:OLLAMA_NO_CLOUD = "1"` and `$env:OLLAMA_HOST = "127.0.0.1:11434"`, then run `ollama serve`. In a second terminal, run `ollama pull qwen2.5:0.5b`. [Ollama Windows installation](https://docs.ollama.com/windows)
2. Open **Settings**, select **Ollama** and `qwen2.5:0.5b`, check local models, and save. The app only sends local requests to a model listed by the loopback service.
3. Import and index a snapshot in **Analysis**. In **AI Assistant**, select that snapshot and ask about an indexed symbol by name. Open a citation and compare the path and lines against the snapshot. Repeat the same question to check the cache.
4. Run a deterministic scan on the same snapshot. In **Quality** or **Security**, open a finding and use **Review with assistant**. Confirm the answer and possible root causes are labeled unverified. If a proposal appears, review the replacement, approve the download, and inspect the patch. RepoGuard never applies a patch. Only exact cited source ranges can be exported.
5. In **Reports**, select the completed scan and download PDF, CSV, JSON, and Markdown. Check the snapshot, severity totals, evidence, scan coverage, quality metrics, and T04 sections. Any saved finding reviews appear separately from deterministic findings. The PDF limits detailed entries per section. JSON, CSV, and Markdown retain full deterministic details.

### Cloud setup

Choose a supported model identifier in **Settings** and set the corresponding backend environment variable in `backend/.env`. Restart the backend. API keys remain server-side. Each cloud request requires explicit consent to send the question and its bounded, redacted snapshot evidence. Credentials and model errors are never included verbatim in responses.

| Provider | Backend credential |
| --- | --- |
| Gemini | `REPOGUARD_GEMINI_API_KEY` |
| OpenAI | `REPOGUARD_OPENAI_API_KEY` |
| Anthropic | `REPOGUARD_ANTHROPIC_API_KEY` |

The assistant uses snapshot-scoped T04 retrieval, validates structured output and citation IDs, caches successful responses by snapshot, provider, model, prompt version, and evidence, and records provider-reported usage where available. Repository text is treated as evidence and providers receive no application tools. Input is bounded conservatively by UTF-8 bytes and output by the configured token cap. Source questions and live provider errors can be retried from the UI.

Verification covered the keyless scan and four exports and a live citation and cache test on native Windows Ollama 0.40.19 with Qwen 0.5B on CPU. Authenticated cloud completions require API keys and remain unverified.

Use the provider model documentation when choosing an identifier with JSON-compatible output. [Gemini API](https://ai.google.dev/api/generate-content), [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat), [Anthropic Messages](https://platform.claude.com/docs/en/api/messages), [Ollama Chat](https://docs.ollama.com/api/chat).

## Requirements and testing

Run `alembic upgrade head` from `backend` to apply migration `0007`. Requirements, test approvals, review history, policy, and run results are stored per immutable import. Static discovery and traceability work with SQLite and without API keys or Docker.

1. Import a snapshot. In **Analysis**, build the context index and run a scan. Open **Requirements**, paste a requirement, and add observable acceptance criteria. Enter exact `path:start-end` links or use indexed candidates. Each criterion accepts up to six code locations and one test range. Resolve recorded ambiguities in a new revision, then approve the current revision. Editing creates a new draft with fresh verification evidence.
2. Optionally enter an expected source path and declaration name. RepoGuard checks the captured index, links a matching declaration with file and lines, and reports explicitly absent targets. Missing can also indicate absent code links. Partial indicates incomplete criteria or test links. Open **Testing** for path-based test candidates, captured declarations, and unmapped files. Criteria stay unverified until their tests pass and a reviewer confirms that the tests evaluate the criteria.
3. For optional Gemini proposals, set the backend Gemini key, select Gemini and a model in **Settings**, and grant consent for each request. **Requirements** can propose criteria and ambiguities. **Testing** proposes behavioral scenarios with inputs, expected outcomes, and indexed citations. Execution requires a separate captured test file and explicit approval.
4. In **Testing**, explicitly approve execution of a linked file. Review the recorded outcome and confirm that the test evaluates the criterion. When the runner is unavailable, the attempt records `UNAVAILABLE`. Other languages retain static discovery with `NOT_SUPPORTED` for execution. Runtime code coverage and independent reference coverage are `UNVERIFIED`.
5. Review the quality gate in **Analysis** or **Reports**. The default policy requires a completed scan and mandatory requirement evidence. You can configure mandatory scanners and blocking confirmed security severities. Reviewed regression failures and confirmed blocking findings fail the gate. Unavailable mandatory checks and incomplete evidence require review. Gate reasons identify requirements by name and criterion number. All four scan export formats include approval status, revision history, trace locations, recorded results, and AI test scenarios with model and citations.

The local manual checklist passed for Gemini generation, traceability, test discovery, policy enforcement, Docker `UNAVAILABLE` handling, and persistence. Live Docker/gVisor execution, runtime coverage, additional language runners, and live `PASS`/`FAIL` validation with execution evidence are tracked in T08.

### Optional isolated runner

Use a trusted local Linux Docker daemon with gVisor registered as `runsc`. Provide a reviewed local Python image with an updated Python 3.12 or later at `/usr/local/bin/python`, `/usr/bin/env`, and no volumes or embedded credentials. Set `REPOGUARD_TEST_IMAGE` to the image's full local `sha256:` ID in the backend environment. The runner checks the runtime and image and probes the restricted container before transferring files. It uses Docker's standard local socket and only runs images already present on the daemon.

The runner uses no external network, host mounts, or injected credentials. It stages captured files through stdin into a capped tmpfs, with a read-only root filesystem, dropped capabilities, non-root UID, one CPU, 256 MiB RAM, 64 PIDs, and a 30-second execution deadline. Credential exclusions and a built-in literal-pattern check run before staging completes. The runner discards raw test output. It runs Python standard-library `unittest` against one linked `test*.py` file with captured and preinstalled dependencies. Tests that rely on pytest discovery, package installation, external services, or other languages require separate tooling. Container results remain subject to human review.

To verify a configured worker, run `python -m pytest tests/test_verification.py -k live_gvisor` from `backend` with `REPOGUARD_TEST_IMAGE` exported. The fixtures check passing and failing assertions, approval, run evidence, and gate transitions.
