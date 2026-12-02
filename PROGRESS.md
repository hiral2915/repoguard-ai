# RepoGuard AI - Progress and AI Handoff

## Current state

T01 and T02 passed local verification on Windows with Python 3.12.10 in `backend/.venv`, Node.js 24.11.1, and SQLite. T03 is next.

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

## Remaining verification and next steps

- On a host with Docker/PostgreSQL, start `docker compose up -d db`, set the PostgreSQL URL documented in README, run `alembic upgrade head` and `alembic check`, then verify health and a ZIP import against PostgreSQL.
- Imports are local-only and designed for one backend worker. Public GitHub imports capture default-branch content and record its digest. Branch selection, private repositories, and commit SHA provenance are pending.
- Adapter fixtures cover representative syntax. Dependency resolution, metrics, security scanning, and test execution remain pending. Start T03 by reading the captured files through the snapshot ID and adding deterministic quality/security detectors and evidence-backed findings.
