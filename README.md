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
