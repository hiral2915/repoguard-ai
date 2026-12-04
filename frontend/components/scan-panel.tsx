"use client";

import Link from "next/link";
import { Activity, Download, Play, Search, Shield, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { VerificationPanel } from "@/components/verification-panel";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api/scans";
const severities = ["critical", "high", "medium", "low", "info"];
const barColors = ["#991b1b", "#dc2626", "#d97706", "#7c3aed", "#0284c7"];
const thresholds = { cyclomatic: 10, cognitive: 15, nesting: 4, function_loc: 50, fan_out: 10, comment_overlap: 70 };
const control = "glass min-w-0 px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const action = "glass inline-flex min-w-0 whitespace-normal items-center justify-center gap-2 px-4 py-2 text-sm font-medium hover:bg-violet-500/10 disabled:opacity-50";
const panel = "glass min-w-0 space-y-4 p-4 sm:p-6";

type Dependency = {
  package?: string; ecosystem?: string; installed_version?: string;
  advisories: string[]; cwe: string[]; fixed_versions: string[]; severity_source?: string | null;
};
type DependencyCoverage = {
  opted_in?: boolean | null; candidate_entries?: number | null; osv_checked?: number | null;
  registry_checked?: number | null; unsupported_entries?: number | null; reasons?: string[] | null;
};
type MetricOverview = {
  files: number; loc: number; callables: number; mean_cyclomatic: number | null;
  mean_cognitive: number | null; peak_nesting: number | null; mean_maintainability: number | null;
  maintainability_files: number; documented: number; eligible: number;
  mean_fan_out: number | null; fan_out_files: number;
};
type Finding = {
  title: string; security_category?: string; dependency?: Dependency;
  measurement?: { value: number; threshold: number | null; unit: string };
  id: string; category: string; rule_id: string; severity: string; confidence: string; language: string;
  file: string; start_line: number | null; end_line: number | null; evidence: string;
  explanation: string; impact: string; remediation: string; verification_status: string; detector: string;
};
type Scan = {
  import_id: string;
  id: string; repository: string | null; source_kind: string; status: string; created_at: string;
  processed: number; total: number; cancel_requested: boolean; snapshot: string; error: string | null;
  coverage: {
    quality: Record<string, number>; builtin_security: Record<string, number>;
    tools: Record<string, string>; ingest_skipped: number; findings_limited: boolean;
    dependency?: DependencyCoverage | null; dependency_details?: "RECORDED" | "UNVERIFIED";
  };
  breakdown?: Record<string, number>; matches?: number; findings?: Finding[];
  security?: {
    categories: Record<string, number>; confirmed: number; review: number;
    affected_dependencies: number; advisory_entries: number; dependencies: Finding[];
  } | null;
};
type Metric = {
  file: string; language: string; loc: number; maintainability: number | null; fan_out: number | null;
  documentation: { eligible: number; documented: number } | null; unsupported: string[];
  functions: { start_line: number; end_line: number; cyclomatic: number; cognitive: number; nesting: number; function_loc: number }[];
};
const active = (scan?: Scan) => scan?.status === "queued" || scan?.status === "running";
const label = (value: string) => value.replaceAll("_", " ");
const fallbackName = { github: "GitHub", folder: "Local folder", zip: "ZIP archive" };

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const result = await fetch(API + path, options);
  if (!result.ok) {
    const error = await result.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : `HTTP ${result.status}`);
  }
  return result.json();
}

function MetricFiles({ scan }: { scan: Scan }) {
  const [offset, setOffset] = useState(0);
  const [files, setFiles] = useState<Metric[]>();
  const [overview, setOverview] = useState<MetricOverview>();
  const [error, setError] = useState("");
  const [shownOffset, setShownOffset] = useState(-1);
  useEffect(() => {
    const controller = new AbortController();
    api<{ files: Metric[]; overview: MetricOverview | null }>(`/${scan.id}/metrics?offset=${offset}`, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) { setFiles(data.files); if (data.overview) setOverview(data.overview); setShownOffset(offset); setError(""); } })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [scan.id, offset]);

  return <section className={panel}>
    <h2 className="text-lg font-semibold">Quality measurements</h2>
    {overview && <dl className="grid grid-cols-2 gap-2 lg:grid-cols-3">
      <Stat name="Mean cyclomatic complexity" value={overview.mean_cyclomatic} note={`${overview.callables} measured callables`} />
      <Stat name="Mean cognitive complexity" value={overview.mean_cognitive} note={`Peak nesting ${overview.peak_nesting ?? "unavailable"}`} />
      <Stat name="Mean maintainability" value={overview.mean_maintainability} note={`${overview.maintainability_files} measured files`} />
      <Stat name="Documentation coverage" value={overview.eligible ? `${(100 * overview.documented / overview.eligible).toFixed(1)}%` : null}
        note={`${overview.documented} / ${overview.eligible} eligible declarations`} />
      <Stat name="Mean import fan-out" value={overview.mean_fan_out} note={`Testability proxy · ${overview.fan_out_files} measured files`} />
      <Stat name="Nonblank LOC" value={overview.loc} note={`${overview.files} measured files`} />
    </dl>}
    <h3 className="font-semibold">File metrics</h3>
    {error ? <p role="alert">{error}</p> : shownOffset !== offset
      ? <p role="status" className="muted">Loading metrics…</p>
      : !files?.length ? <p className="muted">No file metrics recorded.</p>
      : files.map(file => <details className="glass p-3 text-sm" key={file.file}>
        <summary className="cursor-pointer break-all font-medium">{file.file} <span className="muted">· {file.language}</span></summary>
        <dl className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div><dt className="muted">Nonblank LOC</dt><dd>{file.loc}</dd></div>
          <div><dt className="muted">Maintainability</dt><dd>{file.maintainability ?? "Unavailable"}</dd></div>
          <div><dt className="muted">Import fan-out</dt><dd>{file.fan_out ?? "Unavailable"}</dd></div>
          <div><dt className="muted">Documented declarations</dt><dd>{file.documentation ? `${file.documentation.documented} / ${file.documentation.eligible}` : "Unavailable"}</dd></div>
        </dl>
        {!!file.unsupported.length && <p className="muted mt-3">Unavailable metrics: {file.unsupported.join(", ")}</p>}
        {!!file.functions.length && <ul className="mt-3 space-y-1 border-t border-[var(--bd)] pt-2">
          {file.functions.map((fn, index) => <li key={index}>
            Lines {fn.start_line}–{fn.end_line} · Cyclomatic {fn.cyclomatic} · Cognitive {fn.cognitive} · Nesting {fn.nesting} · LOC {fn.function_loc}
          </li>)}
        </ul>}
      </details>)}
    {scan.processed > 20 && <div className="flex flex-wrap gap-2">
      <button className={action} onClick={() => setOffset(offset - 20)} disabled={offset === 0}>Previous files</button>
      <button className={action} onClick={() => setOffset(offset + 20)} disabled={offset + 20 >= scan.processed}>Next files</button>
    </div>}
  </section>;
}

function Stat({ name, value, note }: { name: string; value: string | number | null; note?: string }) {
  return <div className="glass min-w-0 p-3">
    <dt className="muted text-xs">{name}</dt>
    <dd className="mt-1 text-xl font-semibold tabular-nums">{value ?? "Unavailable"}</dd>
    {note && <dd className="muted mt-1 text-xs">{note}</dd>}
  </div>;
}

function DependencyDetails({ item }: { item: Finding }) {
  const dependency = item.dependency;
  if (!dependency) return null;
  return <dl className="grid min-w-0 gap-x-4 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
    {[
      ["Package", dependency.package && [dependency.ecosystem, dependency.package].filter(Boolean).join(" · ")],
      ["Installed", dependency.installed_version], ["Advisory fixes", dependency.fixed_versions.join(", ")],
      ["Advisories / CVE", dependency.advisories.join(", ")], ["CWE", dependency.cwe.join(", ")],
    ].map(([name, value]) => <div key={name} className="min-w-0">
      <dt className="muted text-xs">{name}</dt><dd>{value || "Unavailable"}</dd>
    </div>)}
  </dl>;
}

function SecurityOverview({ scan }: { scan: Scan }) {
  const security = scan.security;
  if (!security) return null;
  const entries = Object.entries(security.categories);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  return <section className={panel}>
    <h2 className="text-lg font-semibold">Exposure overview</h2>
    <dl className="grid grid-cols-2 gap-2 lg:grid-cols-3">
      <Stat name="Confirmed findings" value={security.confirmed} />
      <Stat name="Findings for review" value={security.review} />
      <Stat name="Identified affected package versions" value={security.affected_dependencies} />
    </dl>
    {!!total && <ul className="grid gap-2 md:grid-cols-2">
      {entries.map(([name, count]) => <li className="glass p-3 text-sm" key={name}>
        <div className="mb-2 flex justify-between gap-2"><span>{name}</span><strong>{count}</strong></div>
        <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-violet-500/15">
          <div className="h-full bg-violet-500" style={{ width: `${100 * count / total}%` }} />
        </div>
      </li>)}
    </ul>}
    <h3 className="font-semibold">Affected dependencies</h3>
    {!security.dependencies.length && <p className="muted text-sm">No confirmed dependency advisories were recorded.</p>}
    {security.dependencies.map(item => <article key={item.id} className="glass min-w-0 space-y-2 p-3 sm:p-4">
      <p className="font-medium">{item.title} <span className="muted text-sm capitalize">· {item.severity}</span></p>
      <DependencyDetails item={item} />
    </article>)}
    {security.advisory_entries > security.dependencies.length && <p className="muted text-sm">
      Showing {security.dependencies.length} of {security.advisory_entries} advisory entries. See findings or the full report.
    </p>}
  </section>;
}

function Coverage({ scan, quality }: { scan: Scan; quality: boolean }) {
  const dependency = scan.coverage.dependency;
  const missingDependencyDetails = scan.coverage.dependency_details !== "RECORDED";
  const partial = missingDependencyDetails || scan.coverage.findings_limited || scan.coverage.ingest_skipped > 0 ||
    Object.entries(scan.coverage.builtin_security).some(([state, count]) => count > 0 && state !== "PASSED") ||
    ["semgrep", "gitleaks", "osv", "registry"].some(tool =>
      !["PASSED", "NOT_SUPPORTED"].includes(scan.coverage.tools[tool]));
  return <section className={panel}>
    <h2 className="flex items-center gap-2 text-lg font-semibold"><Shield size={18} />{quality ? "Metric coverage" : "Scanner coverage"}</h2>
    {!quality && <>
      <p className="muted text-sm">
        {active(scan) ? "Checks are in progress." : partial ? "Security coverage is incomplete." : "The configured checks returned results."}
        {" "}Processing status and security verification are separate.
      </p>
      <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3 xl:grid-cols-5">
        {["semgrep", "gitleaks", "osv", "registry", "trivy"].map(tool => <div className="glass min-w-0 p-3" key={tool}>
          <dt className="capitalize">{tool}{tool === "trivy" && " (optional)"}</dt>
          <dd className="muted mt-1">{label(scan.coverage.tools[tool] ?? "UNVERIFIED")}</dd>
        </div>)}
      </dl>
      {dependency && <div className="space-y-1 text-sm">
        {dependency.opted_in && dependency.osv_checked != null && dependency.candidate_entries != null &&
          <p>OSV queried {dependency.osv_checked} of {dependency.candidate_entries} supported package versions.</p>}
        {dependency.opted_in && dependency.unsupported_entries != null &&
          <p>{dependency.unsupported_entries} unsupported declarations or manifests.</p>}
        {dependency.opted_in && dependency.registry_checked != null && <p>Registry responses {dependency.registry_checked}.</p>}
        {dependency.reasons?.map(reason => <p key={reason} className="muted">{reason}</p>)}
      </div>}
      {!active(scan) && missingDependencyDetails && <p className="muted text-sm">
        Dependency coverage details are incomplete or were not recorded. Confirmed advisories still apply to the versions OSV matched.
      </p>}
    </>}
    <p className="muted text-sm">{scan.coverage.ingest_skipped} entries skipped by ingestion.</p>
    {Object.entries(quality ? scan.coverage.quality : scan.coverage.builtin_security).map(([state, value]) =>
      <p className="muted text-sm" key={state}>{quality ? "Metrics" : "Built-in security"} · {label(state)} {value} files</p>)}
    {scan.coverage.findings_limited && <p role="status">Finding limit reached. Results are partial.</p>}
  </section>;
}

function FindingCard({ item, scan }: { item: Finding; scan: Scan }) {
  return <details className="glass min-w-0 p-3 text-sm sm:p-4">
    <summary className="cursor-pointer">
      <span className="font-semibold">{item.title}</span>
      <span className="muted ml-2 capitalize">{item.severity} · {label(item.verification_status)}</span>
      <span className="muted block pl-4 text-xs">{item.file}{item.start_line ? `:${item.start_line}–${item.end_line}` : ""}</span>
    </summary>
    <div className="mt-3 space-y-3">
      {item.dependency && <DependencyDetails item={item} />}
      <dl className="space-y-2">
        <div><dt className="muted">Rule and confidence</dt>
          <dd>{item.rule_id} · {item.confidence} · {item.detector} · {item.security_category || item.language}</dd></div>
        {item.measurement && <div><dt className="muted">Measured against threshold</dt>
          <dd>{item.measurement.value} {item.measurement.unit} · Limit {item.measurement.threshold ?? "Unavailable"}</dd></div>}
        <div><dt className="muted">Evidence</dt><dd>{item.evidence}</dd></div>
        <div><dt className="muted">Explanation</dt><dd>{item.explanation}</dd></div>
        <div><dt className="muted">Impact</dt><dd>{item.impact}</dd></div>
        <div><dt className="muted">Remediation</dt><dd>{item.remediation}</dd></div>
      </dl>
      <Link className={action} href={`/assistant?import=${scan.import_id}&scan=${scan.id}&finding=${item.id}`}>Review with assistant</Link>
    </div>
  </details>;
}

export function ScanPanel({ mode, importId }: { mode: "analysis" | "security" | "quality" | "reports"; importId?: string }) {
  const [history, setHistory] = useState<Scan[]>([]);
  const [selected, setSelected] = useState("");
  const [result, setResult] = useState<Scan>();
  const [severity, setSeverity] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [lookup, setLookup] = useState(false);
  const [limits, setLimits] = useState(thresholds);
  const [waiting, setWaiting] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const category = mode === "security" || mode === "quality" ? mode : "";
  const currentId = selected || history[0]?.id;
  const scan = result?.id === currentId ? result : undefined;
  const verificationSnapshot = mode === "analysis" ? importId : mode === "reports" ? scan?.import_id : undefined;
  const count = scan?.matches ?? 0;
  const total = Object.values(scan?.breakdown ?? {}).reduce((sum, value) => sum + value, 0);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const scans = await api<Scan[]>(importId ? `?import_id=${encodeURIComponent(importId)}` : "", { signal });
        const id = selected || scans[0]?.id;
        const params = new URLSearchParams({ offset: String(offset), q: query });
        if (severity) params.set("severity", severity);
        if (category) params.set("category", category);
        const detail = id ? await api<Scan>(`/${id}?${params}`, { signal }) : undefined;
        if (signal.aborted) return;
        setHistory(scans);
        setResult(detail);
        setError("");
        if (scans.some(active) || active(detail)) timer = setTimeout(poll, 750);
      } catch (err) {
        if (!signal.aborted) setError((err as Error).message);
      } finally {
        if (!signal.aborted) setWaiting(false);
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [importId, selected, severity, query, offset, category, refresh]);

  async function mutate(cancel = false) {
    setSubmitting(true);
    setActionError("");
    try {
      if (cancel && scan) await api(`/${scan.id}/cancel`, { method: "POST" });
      else if (importId) {
        const job = await api<{ id: string }>("", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ import_id: importId, thresholds: limits, dependency_lookup: lookup }),
        });
        setOffset(0);
        setSelected(job.id);
      }
      setRefresh(value => value + 1);
    } catch (err) { setActionError((err as Error).message); }
    finally { setSubmitting(false); }
  }

  return <div className="space-y-5">
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Activity size={18} />Snapshot scans</h2>
      {mode === "analysis" && importId && <form className="space-y-3" onSubmit={event => { event.preventDefault(); void mutate(); }}>
        <label className="flex items-start gap-2 text-sm">
          <input className="mt-1" type="checkbox" checked={lookup} onChange={event => setLookup(event.target.checked)} />
          <span>Check public dependencies via OSV and package registries. Sends package names and versions.</span>
        </label>
        <details className="glass p-3 text-sm">
          <summary className="cursor-pointer font-medium">Quality thresholds</summary>
          <div className="mt-3 grid min-w-0 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(limits).map(([key, value]) => <label key={key} className="grid gap-1">
              {label(key)}{key === "comment_overlap" ? " (%)" : ""}
              <input className={`${control} w-full`} type="number" required min={0} max={key === "comment_overlap" ? 100 : 10000}
                value={value} onChange={event => setLimits({ ...limits, [key]: event.target.valueAsNumber })} />
            </label>)}
          </div>
        </details>
        <button className={action} disabled={submitting || history.some(active)}><Play size={16} />Run quality and security scan</button>
      </form>}
      {waiting && <p role="status" className="muted">Loading scans…</p>}
      {error && <div className="flex items-center gap-3">
        <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>
        <button className={action} onClick={() => setRefresh(value => value + 1)}>Retry</button>
      </div>}
      {actionError && <p role="alert" className="text-red-700 dark:text-red-300">{actionError}</p>}
      {!waiting && !error && !history.length && <p className="muted text-sm">No scans recorded. {mode !== "analysis" && <Link className="underline" href="/analysis">Run a scan in Analysis</Link>}</p>}
      {!!history.length && <label className="grid max-w-xl gap-1.5 text-sm">Scan
        <select className={`${control} w-full max-w-full`} value={history.some(item => item.id === currentId) ? currentId : ""}
          onChange={event => { setSelected(event.target.value); setOffset(0); }}>
          {selected && !history.some(item => item.id === selected) && <option value="">Loading selected scan…</option>}
          {history.map(item => <option key={item.id} value={item.id}>
            {item.repository || fallbackName[item.source_kind as keyof typeof fallbackName] || "Repository"} · {new Date(item.created_at).toLocaleString()} · {item.status}
          </option>)}
        </select>
      </label>}
      {scan && <>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p role="status" className="text-sm capitalize">{scan.status} · {scan.processed}/{scan.total} files processed</p>
          {active(scan) && mode === "analysis" && <button className={action} disabled={submitting || scan.cancel_requested} onClick={() => void mutate(true)}>
            <Square size={14} />{scan.cancel_requested ? "Cancelling…" : "Cancel scan"}
          </button>}
        </div>
        {active(scan) && <progress className="h-2 w-full accent-violet-600" aria-label="Snapshot files examined"
          max={Math.max(1, scan.total)} value={scan.processed} />}
        {scan.error && <p role="alert" className="text-red-700 dark:text-red-300">{scan.error}</p>}
        {mode === "reports" && <div className="flex flex-wrap gap-3">
          {active(scan) ? <p className="muted text-sm">Downloads are available when the scan finishes.</p>
            : Object.entries({ pdf: "PDF", csv: "CSV", json: "JSON", markdown: "Markdown" }).map(([format, label]) => <a className={action} key={format} href={`${API}/${scan.id}/report/${format}`}>
              <Download size={16} />Download {label}
            </a>)}
        </div>}
      </>}
    </section>
    {verificationSnapshot && (mode === "analysis" || mode === "reports") &&
      <VerificationPanel key={`${verificationSnapshot}:${scan?.id}:${scan?.status}`}
        mode={mode} importId={verificationSnapshot} scanId={scan?.id} />}
    {scan && <>
      {mode === "security" && <SecurityOverview scan={scan} />}
      {mode === "quality" && !active(scan) && <MetricFiles key={scan.id} scan={scan} />}
      <Coverage scan={scan} quality={mode === "quality"} />
      <section className={panel}>
        <h2 className="text-lg font-semibold">Findings</h2>
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          {severities.map(name => <div className="glass p-3" key={name}>
            <dt className="muted text-xs capitalize">{name}</dt>
            <dd className="mt-1 text-xl font-semibold tabular-nums">{scan.breakdown?.[name] ?? 0}</dd>
          </div>)}
        </dl>
        {total > 0 && <div aria-hidden="true" className="flex h-2 overflow-hidden rounded-full">
          {severities.map((name, i) => <div key={name} style={{ width: `${100 * (scan.breakdown?.[name] ?? 0) / total}%`, backgroundColor: barColors[i] }} />)}
        </div>}
        {mode !== "reports" && <>
          <div className="flex flex-col gap-2 sm:flex-row">
            <label className="relative min-w-0 flex-1">
              <Search size={16} className="muted absolute left-3 top-2.5 z-10" />
              <input aria-label="Findings file or rule" className={`${control} w-full pl-9`} placeholder="Search files or rules" type="search" maxLength={160}
                value={query} onChange={event => { setQuery(event.target.value); setOffset(0); }} />
            </label>
            <select aria-label="Severity filter" className={control} value={severity} onChange={event => { setSeverity(event.target.value); setOffset(0); }}>
              <option value="">All severities</option>
              {severities.map(name => <option value={name} key={name}>{name}</option>)}
            </select>
          </div>
          {!count && <p className="muted text-sm">No findings match the current view.</p>}
          {scan.findings?.map(item => <FindingCard item={item} scan={scan} key={item.id} />)}
          {count > 40 && <div className="flex flex-wrap gap-2">
            <button className={action} disabled={!offset} onClick={() => setOffset(offset - 40)}>Previous findings</button>
            <button className={action} disabled={offset + 40 >= count} onClick={() => setOffset(offset + 40)}>Next findings</button>
          </div>}
        </>}
      </section>

    </>}
  </div>;
}
