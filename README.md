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
