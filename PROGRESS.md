# RepoGuard AI - Progress and AI Handoff

## Current state

T01–T04 passed local verification on Windows with Python 3.12.10 in `backend/.venv`, Node.js 24.11.1, and SQLite. Live PostgreSQL/pgvector and optional isolated security-tool deployment remain unverified.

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

## T04 implementation batch

- Added migration `0005`, immutable snapshot intelligence jobs and reusable parser/embedding caches. ZIP snapshots use explicit lineage. New folder and GitHub imports derive lineage from their source.
- Added normalized AST fingerprints, ranked search, static NetworkX dependency graphs, drift and reverse dependency paths. Added React Flow, duplication views, and JSON/Markdown exports.
- The initial T04 migration and schema check passed and all 44 pre-existing backend tests passed. React Flow 13 uses CSS theme inheritance. Its removed `colorMode` prop was identified by typecheck and removed.
- The completed fixture suite has 54 tests, covering normalized and exact matching, unrelated blocks, snapshot isolation, redaction, embedding-cache reuse and version changes, graph cycles and unresolved imports, drift, transitive impact, and both report formats. SQLite reached `0005`, the schema check passed, and PostgreSQL migration DDL generated offline.
- Typecheck and the production build passed. Chrome verified indexing and keyword search, React Flow filters, node details, zoom, dark/light colors, linked ZIP comparison, impact traces, duplication evidence, and JSON/Markdown exports. The browser run used isolated SQLite fixtures with embeddings disabled.
- Live PostgreSQL/pgvector is unavailable on this host. The portable cosine path passed the fixture tests. Static resolution currently covers Python and JS/TS/TSX, and architecture policy evaluation supported by user-authored rules remains outside this batch.
- The Windows CPU runtime installed at Sentence Transformers 5.7.0 and `pip check` passed. The reviewed offline model emitted 384-dimensional vectors, scored the labeled similar pair at 0.7755 and the unrelated pair at 0.3420, and verified a semantic candidate, hybrid ranking, and reuse of all four embeddings after reindexing. The fixture threshold was 0.5588. The app default remains 0.85 and is configurable.
- A controlled 5,000-file graph with 4,999 edges returned 120 impact records with capped path lengths in 1.04 seconds. This was a local fixture measurement.
- Optional installation initially rejected a pip constraint containing extras. The matching requirements file and a bounded retry reused downloaded wheels and completed. For live pgvector verification, start PostgreSQL with the extension, migrate, configure the local model and set `REPOGUARD_USE_PGVECTOR=true`, then verify that a fixture query returns `pgvector` as its vector backend.
- T04 files include `backend/app/context_*.py`, `app/api/intelligence.py`, the existing repository and scan routes, settings and models, `alembic/versions/0005_intelligence.py`, backend requirements and fixtures, and the frontend `context-panel.tsx`, `dependency-graph.tsx`, shared repository workspace, Architecture, Quality, Reports, and lockfile.

## T04 manual-review follow-up

- Exact path and symbol hits suppress broader hits. Keyword results require all meaningful terms, and semantic-only results require higher confidence. Short supported functions now retain redacted snippets and can be embedded without entering clone groups. Reindex existing snapshots to apply extraction version 4.
- Redaction retains small integers and an allowlist of protocol and encoding constants when the block has no credential-like context. Windows ZIP separators are canonicalized before traversal, Windows alias, duplicate, and hierarchy validation.
- The real offline model scored the related pair 0.7890, unrelated pair 0.3571, and subtraction variant 0.8735. At the fixture threshold of 0.70, the shared-code and arithmetic checks retained the positive and rejected the high-cosine negative. The default remains 0.85.
- React Flow now groups connected modules into dependency columns and separates isolated nodes. Edges show importer-to-dependency arrows, long labels have full-path tooltips, and the initial fit leaves zoom headroom.
- 62 backend tests passed using the offline model. The regression reopened SQLite to read persisted candidates, verified cache reuse and model-version invalidation, and checked comparison exports. The focused export test also passed after adding Markdown evidence assertions. Alembic, frontend typecheck, and production build passed. A Python string-escaping error in the initial search edit was corrected before the passing run.
- Chrome verified arrows, dotted-module search, zoom, and dark/light colors against the locally served production build.

## T05 implementation

- Added migration `0006`, non-secret provider settings, four HTTP adapters, and snapshot-scoped retrieval with bounded evidence and structured, validated output. Stored results include model, reported token use, verified citation ranges, and approval state. Cloud requests require per-request consent. Declared hypotheses and remediation remain unverified AI output.
- Added Assistant and Settings pages, finding review links, and PDF and CSV downloads alongside expanded JSON and Markdown reports. Reports retain deterministic findings and coverage when providers are unavailable. Approved patches download for manual review and never modify the workspace.
- SQLite migrated to `0006`. `alembic check` and `pip check` passed. The full Python 3.12 suite passed 66 tests with the optional Ollama test skipped at first. The Ollama test passed separately against native Windows Ollama 0.40.19 and the checksum-verified Qwen 0.5B GGUF on CPU. It returned a citation to `numbers.py`, reported usage, and reused the cached response on the second request. Pytest needed access to its Windows temporary directory. Frontend typecheck and production build passed.
- The Ollama registry could not resolve on this host. A checksum-verified public Qwen GGUF imported into the official Windows runtime allowed the live test to complete. No repository source was sent to a cloud provider during testing.
- Main changes are in `backend/app/api/assistant.py`, `backend/app/llm_providers.py`, `backend/app/api/scans.py`, `backend/app/report_exports.py`, migration `0006_assistant.py`, `backend/tests/test_assistant.py`, and the frontend Assistant, Settings, and scan panels. Cloud completion calls require user-provided API keys and remain unverified. The README gives the local citation, approval, and export checks.

## Legacy dependency coverage fix

- Security handles missing or null dependency details and reasons. The shared scan API and all four exports explicitly identify incomplete details as `UNVERIFIED` while retaining recorded scanner results and known counts.
- All 13 scan tests passed, including four legacy coverage cases through the Security and Quality APIs and report exports. Frontend typecheck and production build passed. The build needed an unsandboxed retry and an explicit Node heap limit after worker spawn and memory errors.

## T06 implementation

- Added snapshot-scoped requirement drafts, versioned revisions, ambiguity resolution, approval, acceptance criteria, and file/line traceability. Explicit declaration targets are checked against captured symbols. T04 retrieval supplies trace candidates. Static testing discovers files across supported languages and reports mapping gaps. Optional Gemini calls use T05 consent, redaction, settings, provider limits, validated output, and caching.
- Added the approved Docker/gVisor Python unittest runner, persistent outcomes and review, expected behavior and observed run status, and configurable quality gates. Requirements, Testing, Analysis, and Reports consume the persisted API results. JSON, Markdown, CSV, and PDF include verification evidence.
- Backend changes include `app/api/verification.py`, `app/verification.py`, `app/test_runner.py`, configuration, models, router and report integration, migration `0007_verification.py`, and `tests/test_verification.py`. Frontend changes include `components/verification-panel.tsx`, `components/scan-panel.tsx`, and the Requirements and Testing routes. Documentation and the backend environment example were updated.
- SQLite upgraded to `0007`, passed the Alembic schema check, downgraded to `0006`, and upgraded again. The initial Windows sandbox denied access to pytest's temporary directory and Next.js worker spawning. Escalated runs address those limits. A report regression caught a Markdown state escaped as an entity. The exporter now emits the exact gate enum.
- The backend suite passed 75 tests with 3 skipped and the existing Starlette/AnyIO warning. A final focused run after allowing explicit links to bypass filename heuristics passed 5 T06 tests with 2 live Docker cases skipped. Frontend typecheck and the production build passed.
- Docker is unavailable in this environment, so no imported code ran. On a Linux Docker/gVisor host, configure a reviewed Python image as documented in README and run `python -m pytest tests/test_verification.py -k live_gvisor` to verify the restricted runner and gate transitions. For Gemini, configure the key and model, grant consent, and verify the criteria and test proposals against captured evidence. Instrumented and independent reference coverage remain unverified. Additional language runners remain pending.
- T07 now includes planned Random Forest and AdaBoost defect-risk prediction and comparative evaluation.

### T06 Gemini proposal schema fix

- Reproduced acceptance-criteria failure with the configured `gemini-3.5-flash-lite` model and the division-by-zero requirement. Gemini returned valid JSON with test objects at `tests[0]` and `tests[1]`. Strict validation expected strings. The adapter sent a JSON MIME type without the supplied schema, and the prompt requested fields for both modes.
- T06 now supplies separate Gemini structured JSON schemas for criteria and test proposals. Local validation remains strict and checks text limits and citation bounds. Malformed, truncated, and schema-invalid output gets one concise retry within the configured per-attempt output limit. Errors distinguish the response failure without returning provider payloads. Consent, redaction, human approval, and the form's existing failure behavior remain intact.
- Changed `backend/app/llm_providers.py`, `backend/app/api/verification.py`, and `backend/tests/test_verification.py`. The focused T06 suite passed 7 tests, including live Gemini acceptance criteria and cited TestGuard proposals using a synthetic calculator snapshot. The two Docker-only tests skipped. Re-run live verification from `backend` with `REPOGUARD_VERIFY_GEMINI=1` and `python -m pytest tests/test_verification.py -k live_gemini` using the configured Gemini model.
- The existing assistant suite passed 4 tests, with the optional Ollama test skipped.

### T06 manual-testing follow-up

- The user confirmed the local manual checklist passed for Gemini generation, traceability, discovery, policy enforcement, Docker `UNAVAILABLE` handling, and persistence.
- Gate reasons now use requirement names and criterion numbers. JSON, CSV, Markdown, and PDF include current approval state, past revisions, and snapshot-scoped Gemini test proposals with their model and file/line citations, including proposals already saved before this change. The UI and exports identify AI output as behavioral scenarios. Markdown escapes report values, and PDF rows allow long verification content to flow across pages.
- Updated `backend/app/verification.py`, `backend/app/api/verification.py`, `backend/app/api/scans.py`, `backend/app/report_exports.py`, `backend/tests/test_verification.py`, and the frontend verification panel.
- The full backend suite passed 77 tests with 4 optional live cases skipped. The focused suite passed 7 tests with 3 skipped. Its export regression reopened persisted records and checked snapshot isolation, approval status, proposal content and citations, Markdown escaping, and multipage PDF content. A separate live Gemini test passed against the configured model with the synthetic calculator snapshot.
- T06 local acceptance is complete. T08 tracks live Docker/gVisor execution, runtime coverage, additional language runners, and live `PASS`/`FAIL` gate validation. On a configured worker, run the README live gVisor checks and validate both gate transitions with reviewed execution evidence.
- Frontend typecheck and production build passed.
