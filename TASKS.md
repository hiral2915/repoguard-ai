
# RepoGuard AI — Implementation Tasks

Execute the first unfinished task in small runnable batches. Follow AGENTS.md and PROJECT_SPEC.md. Resume partial work instead of regenerating files. Each task requires real functionality, targeted tests, updated progress and a working startup path. Record unsupported capabilities and blockers. No formal planning phase.

- [x] T01 — Foundation and UI
  Scaffold Next.js/TypeScript/Tailwind and FastAPI; PostgreSQL/pgvector configuration, migrations, environment validation, health API, lightweight local startup. Build responsive glassmorphism shell, reusable components, dark/light themes and all navigation routes with honest empty states. Verify dependencies and startup/build. Defer heavy optional services.
- [x] T02 — Repository ingestion and multi-language scanner
  Secure local folder/ZIP/GitHub import, immutable snapshots, language inventory, Tree-sitter adapter registry, symbols/imports/line ranges, exclusions, incremental indexing and real progress/file tree. Enforce archive/path/URL limits. Test each supported language and publish capability matrix. Never execute imported code.
  Verified locally on Python 3.12/SQLite. See README for adapter coverage and PROGRESS for verification details.
  Repositories UI refined with display names, summary cards, language distribution, searchable file tree, and snapshot copy.
  Repositories manages imports and history. Analysis opens the selected snapshot with live progress, language inventory, and file details.
- [x] T03 — Security and code quality
  Implement QualityGuard and SecureGuard: language-aware metrics, smells, documentation, testability, performance heuristics, Semgrep/Gitleaks/OSV/optional Trivy, dependency registry checks, redacted unified findings and real dashboard filters. Add known-defect fixtures and basic downloadable JSON/Markdown report. Unavailable tools must be visible. Deliver usable import-to-report workflow.
  Local workflow passed 44 backend tests, Alembic check, typecheck, production build, Chrome viewport checks, live OSV verification, and native Windows scanner fixtures. Optional isolated image-runner deployment remains unverified.
  Legacy dependency coverage now displays as unverified when details are missing. Regression coverage includes all four report formats.
- [x] T04 — Semantic duplication and architecture
  Normalized AST hashes, local embeddings, pgvector hybrid retrieval, cross-file clone detection, reuse recommendations, NetworkX dependency graph, cycles, architecture rules, Git diff impact and regression risks. React Flow visualization; calibrate similarity and report unresolved edges. Test and bound resource usage.
  Verified locally with 54 tests, SQLite migration 0005, the production build, Chrome, and a real offline CPU embedding model. Live PostgreSQL/pgvector remains unverified.
  Follow-up refined search, short-function indexing, clone filtering, graph layout, and Windows ZIP validation. Verified with 62 backend tests and a production frontend build.
- [x] T05 — LLM intelligence and comprehensive reports
  Configurable Gemini/OpenAI/Anthropic/Ollama adapters, structured outputs, RAG, consent, redaction, caching and token budgets. AI explanations, root causes, suggested patches, prioritized remediation and repository assistant. Consolidated PDF/CSV/JSON/Markdown reports across all engineering categories, evidence and coverage. Basic scanning/reporting works without LLM. No invented results.
  Verified the keyless workflow, four report formats, and native Windows Ollama citation and cache reuse. Authenticated cloud calls remain unverified without API keys.
- [x] T06 — Requirements and automated testing
  IntentGuard extraction, ambiguity, approval/versioning, traceability and evidence status. TestGuard generation, approved language-specific runners, isolated execution, expected/actual, regression and coverage. Validate isolation before running imported code; fail closed. Implement configurable PASS/FAIL/REVIEW_REQUIRED gates and UI.
  The local manual checklist passed for Gemini generation, traceability, discovery, policy enforcement, Docker UNAVAILABLE handling, and persistence. Reports include approval history and AI behavioral scenarios with model and citations. Live execution and coverage checks are tracked in T08.
- [ ] T07 — Integrations and research
  CLI, least-privilege GitHub App and signed/idempotent PR checks, authenticated MCP, opt-in VS Code telemetry. Implement all nine research metrics, declared labels, delayed churn, valid PAER/dwell provenance, comparative dashboard and anonymized CSV. Test integrations and record unsupported features.
  Plan Random Forest and AdaBoost defect-risk prediction and comparative evaluation on the same labeled datasets and splits. Report model metrics and dataset limitations alongside comparable baselines.
  - [x] T07-A — Offline Random Forest and AdaBoost commit-risk training, held-out comparison, Git scoring, Quality and Research UI, and report integration. Static file/class prediction requires a verified compatible dataset and extractor.
    Tuning follow-up completed the 18-column audit, expanded Git extractor, 40 validation trials, threshold and ensemble comparison, and fresh holdout evaluation.
    The RF/AdaBoost-only follow-up audited those 40 trials, preserved them, evaluated 48 new settings, and tested a fresh 2025–2026 cohort. New validation winners measured 85.88% and 86.30% accuracy. The prespecified prior AdaBoost refit measured 87.33% with 46.94% recall.
    Dataset study preserved all 88 trials and the prior AdaBoost pipeline, expanded the eligible primary fit and added 1,482 verified ApacheJIT rows. Both expanded conditions fell short of the validation replacement rule. The operator activated the existing 89.27% RF and 89.08% AdaBoost pipelines without retraining.
  - [x] T07-B — Research Engine with all nine metric families, consented declared cohorts, persisted snapshot and telemetry provenance, paired descriptive and exploratory statistics, Research workspace, and four experiment exports. Live editor integration remains T07-D.
- [ ] T08 — Validation, hardening and deployment
  Audit against specification, remove mocks, verify multi-language fixtures, independent reference tests and precision/recall. Validate auth, repository authorization, ingestion, prompt injection, secret handling and isolation. Optimize indexing, run integration/E2E tests and production builds. Docker deployment, CI/CD, concise README and residual limitations. Do not enable unsafe execution or claim unverified coverage.
  Pending TestGuard work includes live Docker/gVisor execution, runtime coverage, additional language runners, and live PASS/FAIL gate validation with reviewed execution evidence.
  Backlog includes application-wide UI/UX simplification, readable structured reports, complete finding exports, individual downloads, and a Download All Formats ZIP option.

## Completion rule
Mark a task complete only when its acceptance checks pass. If partially implemented, leave unchecked and record exact remaining work in PROGRESS.md. Update both files after each batch, including manual Claude changes. Use Git checkpoints after verified work.
