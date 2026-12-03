# RepoGuard AI - Progress and AI Handoff

## Current state

T01 and T02 passed local verification on Windows with Python 3.12.10 in `backend/.venv`, Node.js 24.11.1, and SQLite. T03 local scanning is implemented. See the verification status below.

## T01 verification

- CORS defaults and examples already covered both localhost and 127.0.0.1. Git ignored local environment files, and the npm lockfile was already tracked.
- The four foundation tests passed. Live Uvicorn health reported SQLite healthy. Next.js started from the production build.
- Headless Chrome clicked all 12 navigation routes, checked active navigation, and verified light-theme persistence on reload and switching back to dark.

## T02 implementation and verification

- Repositories now manages imports, history, and snapshot selection. Analysis uses the same workspace component and API to show the selected snapshot's progress, counts, language chart, and searchable file tree with declaration types and line ranges.
- Updated both routes, Overview, shared pending-state copy, navigation metadata, and README. The frontend route audit found no remaining task-number placeholders. Security, quality, architecture, and other future features remain pending.
- Backend verification passed with 35 tests and the existing Starlette/AnyIO deprecation warning. Frontend typecheck and the production build passed, including both routes.

- Refined the Repositories page with import-source icons, named history, summary cards, language distribution, responsive glass panels, searchable file tree, symbol and import line ranges, snapshot copy, and clearer status feedback.
- Migration `0003` adds an optional display name. Older imports use source type and timestamp. The existing detail endpoint accepts a file path query and returns a match count across the snapshot.
- SQLite upgrade and Alembic schema check passed. Backend suite passed with 35 tests and the existing Starlette/AnyIO warning. The new regression test covers name persistence, search beyond the first page, and literal wildcard matching.
- Frontend typecheck and production build passed after the UI refinement.

- Added bounded local folder, ZIP, and public GitHub imports, persistent job progress and restart recovery, immutable captured files and manifest digests, hash-based analysis reuse, and the glassmorphism repository file tree.
- Added Tree-sitter parsing and fixture coverage for 20 language identifiers, including TSX, with explicit unsupported and error states. The README records the tested capability matrix and import limits.
- `pip check` passed. SQLite upgraded from 0001 to 0002, and `alembic check` found no new upgrade operations after aligning the AppMeta model with the original migration's nullable timestamp.
- Backend suite passed with 34 tests and one existing Starlette/AnyIO deprecation warning. TypeScript and the production build passed. The browser displayed the live file tree. The public octocat/Hello-World GitHub import completed with one indexed README.
- The default package index lacked the grammar wheels. Direct PyPI installation succeeded. The Windows sandbox blocked Next.js worker spawning and pytest temporary files. The checks passed with escalation. Two language fixture failures identified missing C/C++ symbol cases, which were corrected.

## Changed files

- Backend: `backend/.env.example`, `backend/requirements.txt`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/models.py`, `backend/app/ingestion.py`, `backend/app/scanner.py`, `backend/app/api/repositories.py`, `backend/alembic/versions/0002_repository_imports.py`, `backend/tests/test_ingestion.py`.
- Frontend: `frontend/app/repositories/page.tsx`.
- Documentation: `README.md`, `TASKS.md`, `PROGRESS.md`.

## T03 implementation

- Added migration `0004`, single-worker snapshot scans with persisted cancellation, progress and restart recovery, per-file quality metrics, deduplicated redacted findings and tool coverage.
- Analysis starts scans and tracks progress. Security and Quality filter persisted findings. Quality shows per-file metrics. Reports exports JSON and Markdown.
- Backend changes include `app/qualityguard.py`, `app/secureguard.py`, `app/findings.py`, `app/dependency_checks.py`, `app/tool_scans.py`, `app/scan_jobs.py`, `app/api/scans.py`, model/config/router changes, migration `0004`, and T03 fixtures and tests. Frontend changes include `components/scan-panel.tsx`, the Analysis workspace, and Security, Quality, and Reports routes.
- The live OSV and PyPI check for public fixture PyYAML 5.3.1 passed. Two OSV aliases resolved to one confirmed CVE. Only public package metadata was sent.
- Headless Chrome passed ZIP upload, snapshot selection, Analysis scan, Security redaction, Quality metrics, both report endpoints, and light-theme switching against a fresh SQLite database. Default ports were occupied, so the smoke test used isolated servers on 3013 and 8013.
- `pip check` passed. SQLite upgraded through `0004` with no Alembic schema drift. All 42 backend tests passed with one existing Starlette/AnyIO deprecation warning. Frontend typecheck and production build passed. PostgreSQL T03 DDL compiled offline via Alembic's PostgreSQL dialect. The standard migration environment requires a live connection even for its SQL flag, so live PostgreSQL remains unverified.

## Remaining verification and next steps

- On a host with Docker/PostgreSQL, start `docker compose up -d db`, set the PostgreSQL URL documented in README, run `alembic upgrade head` and `alembic check`, then verify health and a ZIP import against PostgreSQL.
- Imports are local-only and designed for one backend worker. Public GitHub imports capture default-branch content and record its digest. Branch selection, private repositories, and commit SHA provenance are pending.
- Live execution through the optional isolated image runner remains unverified on this host. Windows native checks ran directly against trusted fixtures. RepoGuard jobs report other scanners as unavailable when an isolated runner is unconfigured. Trivy's native vulnerability mode with a pre-seeded database was not exercised.
- Quality metrics are language-specific. Dependency coverage is limited to exact PyPI requirements and npm lockfile versions. Trivy requires an offline cache seeded in the image. Test execution and dependency graph resolution remain future work.

## T03 Windows and dashboard follow-up

- The Next.js development log identified third-party attributes on `body` before hydration. Added a body-level hydration exception while keeping the development overlay enabled.
- Analysis, Security, Quality and Reports share a responsive width. Deep file tree indentation is bounded. Security shows advisory and package detail. Quality shows aggregates and file-level measurements. Both exports use the same normalized findings as the dashboard.
- Read the persisted 52-file run without changing it. It had 118 candidate dependency entries against the old 50-entry OSV limit, plus two unsupported requirements entries and a manifest the old coverage logic counted separately. A complete job can have confirmed findings and partial security coverage. New runs record query counts, skip reasons, affected coordinates and advisory metadata where available.
- Native Semgrep 1.187.0 found the trusted shell-enabled fixture at line 6 after moving it outside an ignored virtual environment path. Gitleaks 8.30.1 found two synthetic secrets with redacted JSON. Trivy 0.77.0 reported three failing checks using embedded policies and updates disabled.
- An isolated live OSV fixture completed with one confirmed CVE and one unsupported dependency declaration. OSV correctly remained `UNVERIFIED`. JSON and Markdown both included the CVE and redacted the fixture credential.
- Follow-up code touched shared scan presentation and layout, the four scan routes, OSV metadata and coverage, scan API/report views, optional tool coverage, and backend regression tests. No migration was needed.
- The 44-test backend suite, Alembic schema check, typecheck, and production build passed. Chrome verified all four development routes at 320, 768, and 1440 pixels with a deeply nested path, persisted scan data, no horizontal overflow, no hydration warnings in a clean profile, and light-theme persistence.
