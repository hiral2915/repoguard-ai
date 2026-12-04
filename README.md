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

## Commit defect risk

T07-A uses Mustafa Abdullah Kus's [git-jit-defects](https://huggingface.co/datasets/amazeng-co/git-jit-defects), an April 2026 CC BY 4.0 release with 360,463 commit rows from 48 projects dated 2005-09-20 through 2026-04-18. Its heuristic SZZ labels identify suspected inducing commits. Recent commits are censored and fix-like subjects are excluded by the publisher.

From `backend`, install and download once, then train offline. Use the same Python environment for scoring.

```powershell
python -m pip install -r requirements-defect-risk.txt
python download_defect_dataset.py
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
python defect_risk_train.py train .defect-risk/commits.parquet
python defect_risk_train.py score C:/path/to/trusted/checkout --limit 50
```

The downloader verifies the reviewed 20.7 MB Parquet file by SHA-256. Training reads only the metadata, label, and selected input columns. It saves versioned preprocessing pipelines, metrics, and provenance under ignored `backend/.defect-risk/`. Use only locally generated model files. The application reads JSON artifacts and never loads model pickles or trains during scans. Set `REPOGUARD_DEFECT_RISK_DIR=.defect-risk` in the backend environment, then restart.

Import the same checkout as a local folder to see both commit rankings in **Quality** and the four scan exports. The rankings identify the Git HEAD used during scoring. They describe that local Git history separately from the imported file snapshot. **Research** shows the dataset, holdout details, comparison charts, model importance, and confusion matrices. ZIP and GitHub archive imports lack matching local history. Missing or mismatched artifacts produce `UNAVAILABLE`.

The original three-feature experiment remains available through `train --legacy` (use a separate `--out` directory). It dropped duplicate SHAs globally, used a fixed project-hash holdout with a 365-day embargo before January 2023, applied log1p preprocessing, and weighted training classes by inverse frequency. Training used 123,637 commits from 32 projects. Evaluation used 15,781 later commits from five unseen projects, including 2,281 positive labels.

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random Forest | 0.5673 | 0.2330 | 0.8698 | 0.3675 | 0.7777 | 0.3563 |
| AdaBoost | 0.5432 | 0.2251 | 0.8847 | 0.3589 | 0.7824 | 0.3610 |

PR-AUC is average precision. Classification metrics use a fixed 0.5 score threshold. An always-clean baseline would achieve 0.8555 accuracy on this split, with zero positive recall. Scores rank recent changes and are uncalibrated. These measurements apply to one pooled holdout against noisy labels. They do not establish per-language or AI-authorship performance. Static file/class risk remains unavailable pending a compatible labelled dataset and matching extractor. [SQuaD](https://doi.org/10.5281/zenodo.17566690) documents multi-granularity metrics and issue data, and [PyDefectData](https://github.com/kapserahul74/PyDefectData) publishes Python file datasets. Neither has a verified, matching static feature and label contract in this implementation.

### Dataset column audit

Definitions follow the publisher's feature code. Parent directory counts use full parent paths. Subject-derived fields are available at commit time but can reflect the publisher's subject-based label construction. Evaluate them only against the same observed SZZ target.

| Column | Definition and inference decision |
| --- | --- |
| `repo` | Repository identifier. Available as metadata, used for splitting only. Identity could let models memorize project prevalence. |
| `sha` | Commit identifier. Available from Git, used for global deduplication only. |
| `t` | Author Unix timestamp. Available, used for chronology only. |
| `author` | Truncated SHA-1 of author email. Derivable, excluded as identity and personal metadata. |
| `subj` | Commit subject. Available from Git. Raw text excluded due to identity, privacy and label-proxy concerns. |
| `nfiles` | Git name-only changed path count. Used. |
| `la` | Added patch rows, excluding rows beginning with `+++`. Used. |
| `ld` | Removed patch rows, excluding rows beginning with `---`. Used. |
| `hunks` | Zero-context unified-diff hunk headers. Used. |
| `ndirs` | Distinct changed-path parent directories, including root. Used. |
| `nexts` | Distinct final filename extensions, including missing extension as a category. Used. |
| `test_ratio` | Share of changed paths matching the publisher's test path regex. Used. |
| `a_prior_n` | Earlier commits by the author across the publisher's complete non-merge ref history. Potentially available on identical refs and ordering. Excluded because a local checkout cannot establish identical ref coverage or ordering of equal timestamps. |
| `a_prior_rate` | Publisher's smoothed inducing count among earlier author commits. Uses retrospective labels that may have been discovered after prediction time. Excluded. |
| `a_days` | Days since author's first commit in publisher history. Excluded for history-coverage and equal-timestamp parity limitations. |
| `msg_len` | Subject character count. Used. |
| `msg_ref` | Subject contains a hash followed by digits. Used. |
| `y` | Publication's retrospective SZZ target. Training and evaluation label only. |

The tuned experiment adds churn, churn per file, deletion share, and hunks per file to the nine observable inputs. It excludes publication-derived label rates and never substitutes per-file scan metrics. A deterministic project hash assigns training, validation, and test projects. Training precedes the 2022 validation window. Final testing starts in 2024 with project buckets disjoint from development and excludes projects used by the earlier test. Each temporal boundary has a 365-day embargo.

Randomized search evaluates five settings per classifier with both feature sets and both class-weight treatments, using one CPU thread. Validation selects the expanded model and highest-accuracy score threshold with at least 25% recall and positive MCC. Final test labels are used after all selections are frozen. An equal-weight ensemble is eligible only if it improves validation accuracy by more than 0.2 percentage points while matching or exceeding the best individual MCC. The evaluation artifact retains all validation trials, fixed-threshold results, a same-split refit of the original models, an always-clean baseline, and the earlier published scores.

### Previous tuning results

Version `314a39a4a3874c05` used 67,510 training commits from 20 projects, 8,344 validation commits from ten projects, and 20,986 final test commits from ten different projects. The 2024–2026 holdout contained 3,572 inducing labels. Peak process working set was 384 MiB on Windows.

| Fresh holdout model | Accuracy | Precision | Recall | F1 | Balanced accuracy | MCC | ROC-AUC | PR-AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuned Random Forest | .8280 | .4928 | .3541 | .4121 | .6397 | .3204 | .8008 | .4164 |
| Tuned AdaBoost | .8271 | .4861 | .2741 | .3505 | .6073 | .2739 | .7983 | .4119 |
| Always clean | .8298 | .0000 | .0000 | .0000 | .5000 | .0000 | .5000 | .1702 |

Confusion matrices use rows for observed clean and inducing commits and columns for predicted clean and inducing commits. Random Forest produced `[[16112,1302],[2307,1265]]` at threshold .818578. AdaBoost produced `[[16379,1035],[2593,979]]` at threshold .818111. Random Forest emphasized added lines, churn, and hunks. AdaBoost emphasized added lines and test-path share. These are impurity importances.

The 87% target remains unmet. Both tuned models ranked better than their three-feature refits on this holdout. Random Forest moved from .7826 to .8008 ROC-AUC and .3896 to .4164 average precision. AdaBoost moved from .7809 to .7983 ROC-AUC and .3858 to .4119 average precision. At the fixed .5 threshold the tuned models achieved 61.38% and 58.43% accuracy with 86.59% and 89.45% recall. The validation-selected thresholds traded recall for precision and accuracy.

On validation, the best expanded unweighted runs reached 84.04% and 83.21% accuracy for Random Forest and AdaBoost. Balanced versions reached 84.12% and 83.84%. The best size-only runs reached 83.63% and 83.69%. The equal-weight ensemble reached 84.06% validation accuracy and .3450 MCC, below Random Forest's 84.12% accuracy and .3519 MCC, so the ensemble was excluded before final testing. The supplied 87% research figure has no matched dataset, split, or label protocol in this comparison.

### RF and AdaBoost optimization

The default training command audits all 40 prior validation trials from `backend/defect_risk_v2_evaluation.json`. To reproduce the previous protocol, use `train --v2` with a separate output directory. The new search uses four new parameter settings per classifier and compares 20 inputs against an 11-feature subset informed by the prior training importances. The seven additions are lines added and deleted per hunk, parent-directory and extension shares per changed file, test-path and non-test-path shares multiplied by total churn, and absolute net churn divided by total churn. The two path-share interactions are proxies. Git scoring uses the same formulas as training.

The search compares unweighted, inverse-frequency, and square-root inverse-frequency weights. Four project-disjoint cohorts separate fitting, calibration, threshold selection, and final testing. Calibration and threshold selection use separate projects in the same development window. Both are separated from training and the final test by a 365-day embargo. The final cohort uses previously unevaluated commits from 2025 onward and excludes projects from both earlier holdouts. Some of its projects contributed older commits to a historical training run. Their rows play no role in this run's development partitions.

For each candidate, a monotone odds adjustment matches mean score to defect prevalence on calibration projects. Validation Brier loss selects the raw or adjusted score. This arithmetic adjustment preserves ranking and uses no additional classifier. Validation thresholds maximize accuracy subject to at least 25% recall and positive MCC. Test metrics are computed after all decisions are frozen. Reports and the dashboard show raw versus adjusted Brier loss and ten-bin expected calibration error (ECE). The scores remain estimates against heuristic SZZ labels.

Version `705d01f3906068e4` used 46,394 fit rows, 11,696 calibration rows, 16,760 validation rows, and 14,364 final test rows across eight held-out projects. The final cohort had 2,124 inducing labels. The 48-trial run used one CPU thread and peaked at 310.5 MiB working set.

| Model on fresh holdout | Accuracy | Precision | Recall | F1 | MCC | Balanced accuracy | ROC-AUC | PR-AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Selected RF | .8588 | .5269 | .4426 | .4811 | .4021 | .6868 | .8221 | .4937 |
| Selected AdaBoost | .8630 | .5441 | .4529 | .4943 | .4182 | .6935 | .8287 | .5152 |
| Prior RF recipe refit | .8592 | .5257 | .4868 | .5055 | .4240 | .7053 | .8290 | .5172 |
| Prior AdaBoost recipe refit | .8733 | .5899 | .4694 | .5228 | .4548 | .7064 | .8226 | .4855 |
| Always clean | .8521 | .0000 | .0000 | .0000 | .0000 | .5000 | .5000 | .1479 |

The new winners fell short of 87%. The locked prior AdaBoost recipe exceeded it as a prespecified comparator. It was refit on the new train fold and used its previously published threshold of .818111. No production selection was changed after seeing final metrics. The tuned AdaBoost improved ranking over that comparator and lost accuracy and MCC at its selected threshold. The tuned RF did not improve over its comparator.

Selected RF used the compact feature set, unweighted training, and raw scores at threshold .445015. AdaBoost used all 20 features and balanced training with odds-adjusted scores at threshold .291241. Their confusion matrices were `[[11396,844],[1184,940]]` and `[[11434,806],[1162,962]]`. The prior AdaBoost refit produced `[[11547,693],[1127,997]]`.

AdaBoost's holdout Brier loss improved from .2142 to .1024 and ECE from .3244 to .0305 with the validation-selected adjustment. Its adjusted scores at the fixed .5 threshold caught zero inducing commits, illustrating why the frozen validation threshold matters. For RF, adjustment worsened Brier loss from .0993 to .1000 while ECE moved from .0235 to .0213. RF retained raw scores.

The strongest alternate RF weight treatments scored 85.10% (damped) and 85.11% (balanced) on validation, compared with 85.11% unweighted. AdaBoost's best unweighted and damped trials scored 84.67% and 84.75% versus 85.06% balanced. All trial settings, calibration data summaries, and failed alternatives are available in the local versioned evaluation. The prior 40-trial manifest remains archived in the repository.

### Dataset utilization and expansion study

The active models fit 46,394 of 360,463 primary rows (12.87%) from ten projects. Calibration used 11,696 rows, validation used 16,760, and final testing used 14,364. In total, 89,214 rows entered an active fold. The other 271,249 rows were outside those cohorts. Project separation, chronology, and the embargo control which rows can enter each phase.

The new study uses a fixed 2025–2026 primary holdout with projects disjoint from the study's fit and validation projects. It excludes the previous three tested project cohorts. Some of its projects appeared in earlier development with older commits. Neither those older rows nor prior test results select the new study's thresholds. RF and AdaBoost use the active recipes throughout. Fit sizes use nested SHA-ordered samples. Validation selects each operating point. The same untouched holdout compares the matched-size refit, all eligible primary rows, and primary plus external rows.

- **ApacheJIT** supplies SZZ-derived commit labels from 14 Apache projects. The downloaded total CSV matched the Zenodo MD5 under CC BY 4.0. Its published PyDriller metrics use a different extractor, so the study re-extracts features from pinned Zeppelin and ZooKeeper Git history with RepoGuard's scoring code. ApacheJIT labels include issue-linked fixes and filtering, while git-jit-defects uses subject-based fixes and different censoring. Results measure transfer across those label definitions. [ApacheJIT dataset](https://zenodo.org/records/5907002) · [ApacheJIT methods](https://arxiv.org/html/2203.00101)
- **ReDef** publishes function-change labels anchored by reverts. The study excluded it because mapping function labels to all changes in a commit would alter the target. [ReDef replication package](https://github.com/waroad/ReDef)
- **JIT-Fine** was reviewed as a commit/line-level candidate. The repository overview did not verify a dataset license for the relevant payload or an exact extractor contract, so the study excluded it. [JIT-Fine replication package](https://github.com/jacknichao/JIT-Fine)

From `backend`, use the optional defect-risk dependencies and existing ignored artifact directory. The two Git fetches use bounded bare histories with no checkout.

```powershell
python defect_risk_external.py download .defect-risk/apachejit-total.csv
python defect_risk_external.py fetch apache/zeppelin 7a472fe0fd63493e933d0549a808e21db38d68d8 .defect-risk/git-zeppelin.git
python defect_risk_external.py fetch apache/zookeeper d784e4dc8e042bd622500f861163bb315fa856fe .defect-risk/git-zookeeper.git
python defect_risk_external.py extract .defect-risk/apachejit-total.csv .defect-risk/apachejit-git-v1.parquet --zeppelin .defect-risk/git-zeppelin.git --zookeeper .defect-risk/git-zookeeper.git
python defect_risk_dataset_study.py .defect-risk/commits.parquet --external .defect-risk/apachejit-git-v1.parquet
```

The builder excludes external projects overlapping the primary corpus and removes shared or repeated commit IDs. The versioned study directory stores the cohort Parquet, its SHA-256, source manifests, all learning-curve pipelines, and evaluation JSON. Research draws learning curves using validation results. Quality and scan reports keep the dataset study separate from the active rankings. The study checks a preregistered validation rule of at least +0.5 percentage points accuracy with recall and MCC at least equal to the matched-size refit. It keeps the active artifacts in place.

The prior 87.33% AdaBoost comparator can be reconstructed with `python defect_risk_dataset_study.py .defect-risk/commits.parquet --archive-control`. The archive command verifies its recorded confusion matrix and average precision before saving the pipeline as a separate artifact.

Study `4c4ba4f3c00732ae` used 66,123 eligible primary fit rows across 16 projects, 16,752 validation rows across 10 projects, and 8,217 fresh test rows across eight projects. The test had 824 inducing labels. The expanded fit added 1,482 re-extracted ApacheJIT rows, including 673 positives. No overlapping project names or commit hashes were found. The resulting 92,574-row cohort Parquet includes fit, validation, and test rows and is versioned by its manifest. SHA comparison cannot detect equivalent changes recommitted under different hashes. Training peaked at 434.9 MiB working set on one CPU thread.

| Model | Fit condition | Fresh test accuracy | Recall | MCC | PR-AUC |
| --- | --- | ---: | ---: | ---: | ---: |
| Random Forest | Active-sized primary refit | 89.22% | 17.23% | .2165 | .2938 |
| Random Forest | Full primary | 89.36% | 16.87% | .2196 | .2962 |
| Random Forest | Full primary + ApacheJIT | 89.27% | 16.02% | .2082 | .2961 |
| AdaBoost | Active-sized primary refit | 89.21% | 15.29% | .1992 | .2942 |
| AdaBoost | Full primary | 89.33% | 14.08% | .1936 | .2883 |
| AdaBoost | Full primary + ApacheJIT | 89.08% | 15.29% | .1942 | .2937 |
| Always clean | No fit | 89.97% | 0.00% | .0000 | .1003 |

Neither expansion met the validation replacement criteria. The two externally expanded candidates beat 87% raw accuracy on the fresh split, but both trailed the always-clean accuracy and caught fewer than one in five inducing commits. From 46,394 to 67,605 training rows, validation average precision went from .4275 to .4305 for RF and from .4229 to .4333 for AdaBoost. Those validation gains did not meet the promotion criteria. On the fresh holdout, adding ApacheJIT to full primary reduced RF recall and MCC. AdaBoost recovered some recall and average precision versus full primary, with lower accuracy.

### Active expanded models

The operator activated the two saved `plus_apachejit` pipelines as version `4c4ba4f3c00732ae-apachejit`. This reused their exact model bytes, original input feature order, and validation-selected thresholds. Random Forest measured **89.27% accuracy and 16.02% recall**, and AdaBoost measured **89.08% accuracy and 15.29% recall**. The always-clean baseline was **89.97% accuracy and zero recall** on the same 8,217 commits. Activation was an explicit operator choice after the validation replacement rule was unmet. Scores remain uncalibrated predictions against SZZ labels.

To reproduce activation from the saved study on another trusted local checkout, run `python activate_defect_risk_study.py 4c4ba4f3c00732ae C:/path/to/trusted/checkout` from `backend`. It copies the two existing pipelines, scores that checkout, and publishes their evaluation. Existing datasets, experiments, and versioned results remain available. For another checkout, run `defect_risk_train.py score` against that checkout to refresh its version-specific rankings.

## Research experiments

Apply migration `0008` with `python -m alembic upgrade head` in `backend`. Import and scan a snapshot, then index it in **Analysis** to supply clone and dependency graph evidence. In **Research**, opt in and create an experiment. Enter an anonymous task code, explicitly declare **Human-only**, **AI-only**, or **AI+RepoGuard**, select a snapshot, and confirm consent. Use the same task code for equivalent work across groups. Each group can record one observation per task. An earlier completed snapshot of the same repository enables a line-diff ratio and comparable metric deltas. Capture freezes the latest completed scan and existing index evidence. To capture updated evidence, delete the old observation before recording it again.

The nine metric families cover complexity, maintainability and delayed churn, duplication, smells, security and dependency integrity, documentation, testability, cycle time, and comprehension proxies. Every measure includes its formula, version, unit, applicability, denominator, source, coverage and null reason. The groups panel shows sample sizes, descriptive distributions, and paired task comparisons. It uses an exact two-sided sign test, excluding ties, and reports median paired difference, change relative to the paired baseline mean, and the signed share of non-tied differences. Pairing checks the measurement protocol, including relevant scanner thresholds and semantic model settings. The p-values are exploratory and unadjusted. Comparable independent tasks are the experimenter's responsibility.

The local API is rooted at `/api/research/experiments`. Record observations with `POST /{experiment_id}/observations`. Attach a consented aggregate with `POST /{experiment_id}/observations/{observation_id}/telemetry`. Include an opaque 32-character hex `evidence_id` and a source. A single receipt per source can contribute non-overlapping measures to an observation.

| Source | Accepted evidence |
| --- | --- |
| `manual_aggregate` | Ordered Unix-second milestones in `milestones` with optional `first_edit`, `pr_open`, `ci_pass`, and `merge`. Optional `rework_seconds`. |
| `editor_aggregate` | `dwell` with `active_seconds` and `observed_loc`. `paer` with opaque `insertion_id` and `saved_revision_id`, `original_chars`, `saved_chars`, and `edit_distance`. |
| `git_line_trace` | `churn` with `introduced_at`, `observed_through`, `introduced_lines`, and unique `changed_within_14d` lines. The observation window must be closed. |
| `reference_suite` | `reference` with opaque `suite_id`, `independent: true`, true/false positives, false negatives, regression cases, and previously passing cases. |

Each receipt requires `consent: true`. Receipts are client-attested. RepoGuard validates consistency and computes formulas but needs the external observer to measure active time, link AI insertions, track changed lines, and establish independent reference results. Store only anonymous task codes and opaque evidence IDs. No raw editor text, keystrokes, or author identities are collected. The workspace can remove telemetry, observations, or an entire experiment. Use the experiment's download buttons for JSON, CSV, Markdown and PDF.

Complexity follows the Python and JS-family adapter rules, including Python boolean/comprehension decisions and JS logical operators. Documentation and redundant-comment checks are Python-only. Static graph fan-out counts inferred external dependencies and flags unresolved coverage. Snapshot diffs count added and deleted lines using a path-based test heuristic, without rename detection. Unsupported unused-local detection and dependency age/download signals stay null. Semantic candidates depend on the configured index and recorded threshold. Editor capture and VS Code integration are T07-D work. T07-A model rankings stay in their separate prediction panel and do not enter experiment statistics.
