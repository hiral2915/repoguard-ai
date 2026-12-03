"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { Code, GitCompare, Network, Search } from "lucide-react";
import { useEffect, useState } from "react";
import type { Graph } from "@/components/dependency-graph";

const GraphView = dynamic(() => import("@/components/dependency-graph").then(module => module.DependencyGraph), { ssr: false });
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const ROOT = "/api/intelligence";
const panel = "glass min-w-0 space-y-4 p-4 sm:p-6";
const control = "glass min-w-0 max-w-full px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const button = "glass inline-flex items-center justify-center gap-2 px-4 py-2 text-sm font-medium hover:bg-violet-500/10 disabled:opacity-50";

type Snapshot = { id: string; name: string | null; status: string; kind: string; created_at: string; repository_id: string };
type Location = { file: string; name: string; kind: string; start_line: number; end_line: number };
type Clone = { type: string; similarity?: number; fingerprint?: string; match?: string; evidence: string; recommendation?: string; members: Location[] };
type Result = {
  status: string; processed: number; total: number; snapshot: string; error?: string;
  overview?: Record<string, number>;
  coverage?: { syntax: Record<string, number>; imports: Record<string, number>; block_limit: boolean; file_limit: boolean; syntax_reused: number; blocks: number };
  semantics?: { status: string; threshold: number; reason?: string; embedded?: number; candidates?: number };
  graph_limited?: boolean; graph?: Graph; clones?: Clone[]; semantic_candidates?: Clone[];
};
type SearchHit = Omit<Location, "start_line" | "end_line"> & {
  start_line: number | null; end_line: number | null; snippet: string | null; snippet_start: number | null;
  similarity: number | null; keyword_score: number; rank_score: number;
};
type SearchResult = { results: SearchHit[]; semantic_status: string; vector_backend: string | null };
type Comparison = {
  interpretation: string; files: Record<string, (string | string[])[]>; symbols: Record<string, (string | string[])[]>;
  modules: Record<string, (string | string[])[]>; edges: Record<string, (string | string[])[]>;
  new_cycles: { path: string[] }[];
  new_cycle_edges: string[][];
  coverage: { symbols_limited: boolean; graph_limited: boolean };
  coupling: { file: string; before: number[] | null; after: number[] | null }[];
};
type Impact = { total: number; interpretation: string; limited: boolean; affected: { file: string; distance: number; path: string[]; path_limited: boolean }[] };
const active = (value?: Result) => value && ["queued", "running"].includes(value.status);

async function read<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`);
  }
  return response.json();
}
function post<T>(path: string, value: unknown): Promise<T> {
  return read(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
}
function snapshotLabel(item: Snapshot) {
  const names: Record<string, string> = { folder: "Local folder", github: "GitHub", zip: "ZIP archive" };
  const name = item.name || names[item.kind] || "Repository";
  return `${name} · ${new Date(item.created_at).toLocaleString()}`;
}
function Downloads({ id, baseline, changedFile, changedSymbol }: { id: string; baseline?: string; changedFile?: string; changedSymbol?: string }) {
  const params = new URLSearchParams();
  if (baseline) params.set("baseline", baseline);
  if (changedFile) params.set("changed_file", changedFile);
  if (changedSymbol) params.set("changed_symbol", changedSymbol);
  const query = params.size ? `?${params}` : "";
  return <div className="flex flex-wrap gap-2">
    {["json", "markdown"].map(format => <a key={format} className={button} href={`${API}${ROOT}/${id}/report/${format}${query}`}>
      Download {format === "json" ? "JSON" : "Markdown"}
    </a>)}
  </div>;
}
function SourceSearch({ id }: { id: string }) {
  const [query, setQuery] = useState("");
  const [response, setResponse] = useState<SearchResult>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <section className={panel}>
    <h2 className="flex items-center gap-2 text-lg font-semibold"><Search size={18} />Repository code search</h2>
    <form className="flex flex-wrap gap-2" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError("");
      try { setResponse(await post<SearchResult>(`${ROOT}/${id}/search`, { query: query.trim() })); }
      catch (err) { setError((err as Error).message); }
      finally { setBusy(false); }
    }}>
      <input aria-label="Search code" className={`${control} flex-1`} required minLength={2} maxLength={200}
        type="search" placeholder="Symbol, path, or code terms" value={query} onChange={event => setQuery(event.target.value)} />
      <button className={button} disabled={busy || query.trim().length < 2}>{busy ? "Searching…" : "Search"}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {response && <p className="muted text-sm">
      {response.results.length} results · Semantic search {response.semantic_status.toLowerCase()}
      {response.vector_backend && ` · ${response.vector_backend}`}
    </p>}
    {response?.results.map(hit => <article key={`${hit.file}:${hit.start_line}:${hit.name}`} className="glass min-w-0 space-y-2 p-3">
      <h3 className="font-semibold">{hit.name} <span className="muted text-xs">{hit.kind.replaceAll("_", " ")}</span></h3>
      <p className="muted text-xs">{hit.file}{hit.start_line ? `:${hit.start_line}–${hit.end_line}` : ""} · Keyword {hit.keyword_score}
        {hit.similarity === null ? "" : ` · Cosine ${hit.similarity}`} · Rank {hit.rank_score}</p>
      {hit.snippet ? <pre className="mono whitespace-pre-wrap break-all rounded-lg bg-violet-500/10 p-3 text-xs">
        {`Lines from ${hit.snippet_start}\n${hit.snippet}`}
      </pre> : <p className="muted text-xs">Source snippet unavailable for this index entry.</p>}
    </article>)}
  </section>;
}
function CloneGroups({ title, groups }: { title: string; groups: Clone[] }) {
  const [limit, setLimit] = useState(20);
  return <section className={panel}>
    <h2 className="text-lg font-semibold">{title} <span className="muted text-sm">{groups.length}</span></h2>
    {!groups.length && <p className="muted text-sm">No groups recorded.</p>}
    {groups.slice(0, limit).map((group, i) => <details className="glass p-3 text-sm" key={group.fingerprint || i}>
      <summary className="cursor-pointer font-medium">
        {group.members[0].name} · {group.members.length} locations{group.match ? ` · ${group.match}` : ""}
        {group.similarity === undefined ? "" : ` · Cosine ${group.similarity}`}
      </summary>
      <p className="muted mt-2">{group.evidence}</p>
      {group.recommendation && <p className="muted mt-1">{group.recommendation}</p>}
      {group.fingerprint && <p className="mono muted text-xs">SHA-256 {group.fingerprint}</p>}
      <ul className="mt-2 space-y-1">{group.members.map(member => <li key={`${member.file}:${member.start_line}:${member.name}`}>
        {member.file}:{member.start_line}–{member.end_line} · {member.name}
      </li>)}</ul>
    </details>)}
    {groups.length > limit && <button className={button} onClick={() => setLimit(limit + 20)}>Show more groups</button>}
  </section>;
}
function ChangeViews({ id, graph, siblings }: { id: string; graph: Graph; siblings: Snapshot[] }) {
  const [file, setFile] = useState("");
  const [symbol, setSymbol] = useState("");
  const [baseline, setBaseline] = useState("");
  const [comparison, setComparison] = useState<Comparison>();
  const [impact, setImpact] = useState<Impact>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  return <>
    <GraphView graph={graph} selected={file} onSelect={path => { setFile(path); setSymbol(""); setImpact(undefined); }} />
    <section className={panel}>
      <h2 className="text-lg font-semibold">Change impact</h2>
      <form className="grid gap-2 sm:grid-cols-2" onSubmit={async event => {
        event.preventDefault(); setBusy("impact"); setError("");
        try { setImpact(await post<Impact>(`${ROOT}/${id}/impact`, { files: [file], symbol: symbol.trim() || null })); }
        catch (err) { setError((err as Error).message); setImpact(undefined); }
        finally { setBusy(""); }
      }}>
        <label className="grid min-w-0 gap-1 text-sm">Changed file
          <select className={control} required value={file} onChange={event => { setFile(event.target.value); setSymbol(""); setImpact(undefined); }}>
            <option value="">Select a file</option>{graph.nodes.map(node => <option value={node.id} key={node.id}>{node.id}</option>)}
          </select>
        </label>
        <label className="grid min-w-0 gap-1 text-sm">Changed symbol (optional)
          <input className={control} maxLength={120} value={symbol} onChange={event => { setSymbol(event.target.value); setImpact(undefined); }} />
        </label>
        <button className={button} disabled={!file || !!busy}>Trace impact</button>
      </form>
      {impact && <div className="space-y-2 text-sm">
        <p className="muted">{impact.interpretation}</p>
        {impact.limited && <p className="muted">Graph coverage is limited.</p>}
        <p>{impact.total} potentially affected files{impact.total > impact.affected.length ? ` · Showing ${impact.affected.length}` : ""}</p>
        {impact.affected.map(item => <p className="glass p-2" key={item.file}>
          <strong>{item.distance === 1 ? "Direct" : "Transitive"}</strong> · {item.path.join(" → ")}
          {item.path_limited && " → …"}
        </p>)}
        <Downloads id={id} changedFile={file} changedSymbol={symbol.trim()} />
      </div>}
    </section>
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold"><GitCompare size={18} />Snapshot comparison</h2>
      {siblings.length ? <form className="flex flex-wrap items-end gap-2" onSubmit={async event => {
        event.preventDefault(); setBusy("compare"); setError("");
        try { setComparison(await read<Comparison>(`${ROOT}/${id}/compare?baseline=${encodeURIComponent(baseline)}`)); }
        catch (err) { setError((err as Error).message); setComparison(undefined); }
        finally { setBusy(""); }
      }}>
        <label className="grid min-w-0 flex-1 gap-1 text-sm">Baseline snapshot
          <select className={control} required value={baseline} onChange={event => { setBaseline(event.target.value); setComparison(undefined); }}>
            <option value="">Select a baseline</option>{siblings.map(item => <option value={item.id} key={item.id}>{snapshotLabel(item)}</option>)}
          </select>
        </label>
        <button className={button} disabled={!baseline || !!busy}>Compare snapshots</button>
      </form> : <p className="muted text-sm">Import another snapshot of this repository, then index both snapshots.</p>}
      {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
      {comparison && <div className="space-y-3">
        <p className="muted text-sm">{comparison.interpretation}</p>
        {(comparison.coverage.symbols_limited || comparison.coverage.graph_limited) &&
          <p className="muted text-sm">Comparison coverage is limited by indexing limits.</p>}
        {(["files", "symbols", "modules", "edges"] as const).map(category => <details className="glass p-3 text-sm" key={category}>
          <summary className="cursor-pointer capitalize">{category} · {Object.entries(comparison[category]).map(([key, values]) => `${values.length} ${key}`).join(" · ")}</summary>
          {Object.entries(comparison[category]).map(([key, values]) => values.length > 0 && <div key={key} className="mt-2">
            <h3 className="font-semibold capitalize">{key}</h3>
            {values.slice(0, 40).map((item, i) => <p key={i}>{Array.isArray(item) ? item.join(" · ") : item}</p>)}
            {values.length > 40 && <p className="muted">Showing 40 of {values.length}.</p>}
          </div>)}
        </details>)}
        <p className="text-sm">New circular components {comparison.new_cycles.length} · New cyclic edges {comparison.new_cycle_edges.length} · Coupling changes {comparison.coupling.length}</p>
        {comparison.new_cycles.slice(0, 30).map(cycle => <p className="text-sm" key={cycle.path.join(":")}>{cycle.path.join(" → ")}</p>)}
        <details className="glass p-3 text-sm">
          <summary className="cursor-pointer">Fan-in and fan-out changes</summary>
          {comparison.coupling.slice(0, 40).map(item => <p key={item.file}>
            {item.file} · {item.before?.join(" / ") ?? "Absent"} → {item.after?.join(" / ") ?? "Absent"}
          </p>)}
        </details>
        <Downloads id={id} baseline={baseline} />
      </div>}
    </section>
  </>;
}

export function ContextPanel({ mode, importId }: { mode: "architecture" | "analysis" | "quality" | "reports"; importId?: string }) {
  const [imports, setImports] = useState<Snapshot[]>([]);
  const [selected, setSelected] = useState("");
  const [job, setJob] = useState<Result>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [starting, setStarting] = useState(false);
  const id = importId || selected || imports[0]?.id;
  const current = imports.find(item => item.id === id);
  const view = mode === "architecture" || mode === "quality" ? mode : "summary";

  useEffect(() => {
    if (importId) { setLoading(false); return; }
    const controller = new AbortController();
    read<Snapshot[]>("/api/repositories/imports", { signal: controller.signal })
      .then(data => {
        if (controller.signal.aborted) return;
        const completed = data.filter(item => item.status === "completed");
        const requested = new URLSearchParams(window.location.search).get("import");
        setImports(completed);
        if (requested && completed.some(item => item.id === requested)) setSelected(current => current || requested);
      })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [importId, refresh]);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await read<Result>(`${ROOT}/${id}?view=${view}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setJob(result);
        setError("");
        if (active(result)) timer = setTimeout(poll, 850);
      } catch (err) { if (!controller.signal.aborted) setError((err as Error).message); }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, refresh, view]);

  async function start() {
    if (!id) return;
    setStarting(true); setError("");
    try {
      await read(`${ROOT}/${id}`, { method: "POST" });
      setRefresh(value => value + 1);
    } catch (err) { setError((err as Error).message); }
    finally { setStarting(false); }
  }

  return <div className="min-w-0 space-y-4">
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        {mode === "quality" ? <Code size={18} /> : <Network size={18} />}
        {mode === "quality" ? "Cross-file duplication" : mode === "reports" ? "Repository intelligence exports" : "Snapshot intelligence"}
      </h2>
      {!importId && !!imports.length && <label className="grid max-w-xl gap-1 text-sm">Repository snapshot
        <select className={control} value={id} onChange={event => { setJob(undefined); setSelected(event.target.value); }}>
          {imports.map(item => <option value={item.id} key={item.id}>{snapshotLabel(item)}</option>)}
        </select>
      </label>}
      {!id && !loading && !error && <p className="muted text-sm">Import a snapshot in <Link className="underline" href="/repositories">Repositories</Link>.</p>}
      {(loading || !!id && !job && !error) && <p role="status" className="muted text-sm">Loading snapshot intelligence…</p>}
      {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
      {job?.error && <p role="alert" className="text-red-700 dark:text-red-300">{job.error}</p>}
      {job && id && mode !== "reports" && <button className={button} disabled={starting || !!active(job)} onClick={() => void start()}>
        {job.status === "completed" ? "Reindex intelligence" : "Index snapshot"}
      </button>}
      {job?.status === "not_started" && <p className="muted text-sm">This snapshot has no intelligence index.</p>}
      {active(job) && job && <div role="status" className="space-y-1 text-sm">
        <p>{job.processed}/{job.total} files indexed</p>
        <progress className="h-2 w-full accent-violet-600" aria-label="Indexing snapshot"
          max={Math.max(1, job.total)} value={job.processed} />
      </div>}
      {job?.overview && <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        {[
          ["Files", job.overview.files], ["Internal", job.overview.internal ?? 0], ["External", job.overview.external ?? 0],
          ["Unresolved", job.overview.unresolved ?? 0], ["Circular groups", job.overview.cycles], ["Syntactic clones", job.overview.clones],
        ].map(([label, value]) => <div className="glass p-3" key={label}><dt className="muted text-xs">{label}</dt><dd className="text-lg font-semibold">{value}</dd></div>)}
      </dl>}
      {job?.semantics && <p className="muted text-sm">Semantic coverage {job.semantics.status}.
        {job.semantics.embedded !== undefined ? ` Embedded ${job.semantics.embedded} / ${job.semantics.candidates} unique blocks.` : ""}
        {job.semantics.reason ? ` ${job.semantics.reason}` : ""}</p>}
      {job?.coverage && <div className="muted space-y-1 text-sm">
        <p>{job.coverage.blocks} indexed blocks · {job.coverage.syntax_reused} cached files reused</p>
        <p>Syntax {Object.entries(job.coverage.syntax).map(([state, n]) => `${state} ${n}`).join(" · ") || "No files"}</p>
        <p>Imports {Object.entries(job.coverage.imports).map(([state, n]) => `${state} ${n}`).join(" · ") || "No files"}</p>
        {(job.coverage.block_limit || job.coverage.file_limit || job.graph_limited) && <p>Results are partial due to indexing limits.</p>}
      </div>}
      {job?.status === "completed" && id && mode === "reports" && <Downloads id={id} />}
      {job?.status === "completed" && id && mode === "analysis" &&
        <Link className={button} href={`/architecture?import=${id}`}>Open architecture</Link>}
    </section>
    {id && job?.status === "completed" && mode === "analysis" && <SourceSearch id={id} key={id} />}
    {id && job?.graph && mode === "architecture" &&
      <ChangeViews key={id} id={id} graph={job.graph} siblings={imports.filter(item => item.id !== id && item.repository_id === current?.repository_id)} />}
    {job?.status === "completed" && mode === "quality" && <>
      <CloneGroups title="Syntactic clone groups" groups={job.clones ?? []} key={id + ":syntax"} />
      <CloneGroups title="Semantic similarity candidates" groups={job.semantic_candidates ?? []} key={id + ":semantic"} />
    </>}
  </div>;
}
