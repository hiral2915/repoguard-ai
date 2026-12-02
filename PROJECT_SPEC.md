# RepoGuard AI — Project Specification

## Goal
Build a working, multi-language software engineering assurance platform for AI-assisted development. Analyze complete repositories, detect engineering flaws, verify requirements, prevent regressions and produce actionable evidence-backed reports. Prioritize implementation over formal design documents. The product is a verification layer, not another coding assistant or a guarantee of correctness.

## Stack
- Next.js, TypeScript, Tailwind CSS, shadcn/ui, Lucide, Recharts, React Flow, Monaco Editor; subtle Framer Motion where useful.
- Python FastAPI modular monolith, SQLAlchemy, Alembic, PostgreSQL + pgvector.
- Tree-sitter, language-specific analyzers, NetworkX, Git, local sentence-transformer embeddings (all-MiniLM-L6-v2 initially).
- Semgrep, Gitleaks, OSV, optional Trivy; configurable LLM providers (Gemini, OpenAI, Anthropic, Ollama).
- Background jobs with persistent status; Redis/Celery when needed. Docker Compose, isolated test workers, GitHub Actions.
- PDF, CSV, JSON and Markdown reports; CLI, GitHub App, MCP server and VS Code extension.
- Verify compatible dependencies before pinning. Keep local Windows development lightweight; optional heavy services must not prevent basic scans.

## User workflow
Import local repository, ZIP or GitHub repository -> select immutable snapshot -> scan -> inspect findings and architecture -> optionally approve requirements and run tests -> generate report -> review suggested fixes -> evaluate quality gate. Support rescans, Git diff comparison and analysis history. Never modify source without approval.

## Multi-language support
Target Python, JavaScript, TypeScript, Java, C, C++, C#, Go, Rust, PHP, Ruby, Kotlin, Swift, SQL, HTML, CSS, JSON, YAML and Dockerfiles. Use automatic detection and extensible adapter registry. Maintain tested capability matrix per language for parsing, symbols, imports, metrics, security and testing. Unsupported checks return NOT_SUPPORTED; failed checks return ERROR; missing evidence returns UNVERIFIED. Do not claim full support until validated. Generic inventory works for other text languages. Exclude binaries, generated files, vendor directories, node_modules, .venv, .git, dist, build and minified files by default.

## Core modules
- ContextForge: secure ingestion, file inventory, snapshots, AST symbols, imports, dependency graph, local embeddings, hybrid search, architectural decisions and repository memory.
- QualityGuard: cyclomatic/cognitive complexity, maintainability, smells, technical debt, documentation gaps, redundant comments, testability, detectable performance anti-patterns, normalized AST hashes, semantic clones and reuse recommendations. Configurable thresholds; distinguish heuristics from verified defects.
- SecureGuard: SAST, secrets, unsafe patterns, dependency vulnerabilities, nonexistent packages, supply-chain risk indicators, container/configuration misconfigurations. Registry outages are UNVERIFIED, not missing packages. Redact secrets. Separate vulnerability evidence from speculative risks.
- ImpactLens: Git diff and symbol mapping, reverse dependency traversal, circular dependencies, coupling, architecture-rule violations, drift, API contract changes and regression-test selection. Report unresolved edges and uncertainty.
- IntentGuard: LLM extraction of requirements and ambiguity, testable acceptance criteria, developer approval/versioning, requirement-to-code mapping and evidence-based verification. Status: PASSED, FAILED or UNVERIFIED; mapping alone is not proof.
- TestGuard: requirement-based tests, edge cases, language-specific runners, approved test execution, coverage where supported, regression evidence and expected/actual results. Independent reference tests for evaluation. Fail closed if secure isolation unavailable.
- Report Engine: consolidated prioritized findings, executive summary, category breakdown, evidence, impact, remediation, optional suggested patches, scan coverage, unavailable checks, history and PDF/CSV/JSON/Markdown export.
- AI Assistant: repository-scoped RAG, source file/line references, code questions, root-cause explanations, architectural advice and proposed fixes.
- Research Engine: AI_ASSISTED, HUMAN_ONLY, MIXED and UNKNOWN labels; nine metrics below, comparison dashboard, reproducible experiments and anonymized CSV export.
- Integrations: CLI (index, scan, diff, verify, report, status), GitHub App (signed webhooks, PR comments/check runs), authenticated MCP context/search/findings/impact tools, opt-in VS Code telemetry.

## Finding contract
ID, category, rule ID, severity (critical/high/medium/low/info), confidence, language, relative file path, line range, redacted evidence, explanation, impact, remediation, optional suggested patch, detector/version, verification status, repository snapshot ID and commit SHA when available. Deduplicate by stable fingerprint. Distinguish static findings, AI hypotheses and runtime evidence. No invented metrics, evidence or findings. Report scan coverage and failed/skipped tools; absence of findings does not prove safety.

## AI usage and cost
Use LLMs for requirements, ambiguity, semantic reasoning, test generation, explanations, remediation, architecture recommendations and report summaries. Use deterministic tools for parsing, metrics, known vulnerabilities, graph traversal, test execution and gate decisions. Basic scans and reports must work without API keys. Retrieve only relevant redacted snippets; local embeddings, caching by content/model/prompt version, batching, bounded context/output, structured schema validation, retries and usage tracking. Treat repository content as untrusted data, never instructions. Explicit consent before sending private code to external providers. No hardcoded keys or silent provider failures.

## UI
Professional responsive Glassmorphism dashboard: dark navy gradients, frosted translucent panels, subtle blur, violet/indigo/cyan accents, thin borders, Inter/JetBrains Mono, dark/light themes, accessible contrast, reduced-motion support. Clear navigation and readable reports; avoid clutter and expensive effects. Pages: overview, repositories, analysis, security, quality, architecture, requirements, testing, reports, research, AI assistant, settings. Real API data only; honest empty/loading/error/partial states. Include findings filters, code evidence viewer, dependency graph, trends, scan progress, report downloads and provider configuration.

## Research metrics
Record metric definitions, language applicability, units, versions and denominators alongside results.
1. Cyclomatic complexity (1 + applicable decision points); cognitive complexity (flow breaks and nesting penalties, documented per language).
2. Maintainability index: max(0, (171 - 5.2 ln(Halstead volume) - 0.23G - 16.2 ln(LOC))/171 * 100), with valid positive inputs only; 14-day churn = fraction of introduced lines modified/deleted within 14 days, measured after window closes.
3. Syntactic duplication using normalized AST hashes (SHA-256); semantic clones using cosine similarity of embeddings across functions/files; initial threshold 0.85, calibrate with labeled examples.
4. Code smells: long functions (>50 LOC initial), deep nesting (>4 initial), swallowed exceptions, potentially unused local functions; language-aware and configurable.
5. Security findings and dependency integrity: confirmed vulnerabilities, missing registry packages and separate risk indicators (e.g. age/downloads when available).
6. Documentation coverage of eligible symbols and potential redundant/parrot comments (initial token overlap >70%, calibrated).
7. Testability: external dependency fan-out and test-to-code diff ratio; document any composite formula before use.
8. Task/cycle time: first edit, PR open, CI pass and merge timestamps where available.
9. Comprehension proxies: active editor dwell seconds per 100 LOC and post-acceptance edit ratio = Levenshtein distance between identified AI insertion and saved version / original insertion length. Require valid provenance and nonzero denominator.
Missing/inapplicable values are null with reasons. Authorship labels require declaration or reliable provenance; typing bursts are not ground truth. Telemetry opt-in, anonymized and deletable. Proxies do not establish comprehension. Compare human-only, AI-assisted and AI+RepoGuard groups using equivalent tasks, independent reference tests, precision/recall, regressions, rework and time. Avoid unsupported causal claims.

## Security and reliability
Authentication and repository-level authorization for shared deployments; local-only mode binds to loopback. Validate paths, archives, URLs and inputs; prevent traversal, symlink escape, archive bombs, SSRF and unsafe Git protocols/hooks. Limit file size, scan duration and resource use. Protect credentials, redact logs, validate webhook signatures, audit sensitive actions. Never execute imported code, install its dependencies or run its build on the application host. Use disposable restricted workers with no host mounts, Docker socket, credentials or network by default, non-root execution, resource limits and timeouts. Validate isolation before enabling execution; containers alone are not a complete hostile-code security boundary. Treat generated patches as proposals requiring review.

## Quality gate
PASS, FAIL, REVIEW_REQUIRED. Failed mandatory criteria, confirmed blocking security findings or regression failures => FAIL. Missing mandatory evidence, unavailable tools or execution errors => REVIEW_REQUIRED. PASS only when configured mandatory checks pass. Warnings and authorized overrides are explicit and auditable.

## Implementation rules
Build a working vertical slice early: import -> scan -> findings -> report. Add advanced modules incrementally. Use typed contracts, migrations, targeted tests and real data. No fake results, unnecessary planning documents or broad rewrites. Update TASKS.md and PROGRESS.md after each batch. Never mark untested features complete. Keep README startup commands current. Do not commit/push without permission. When using web-only AI, provide exact file paths, code changes and commands; when workspace access exists, implement and test directly.
