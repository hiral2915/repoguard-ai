"use client";

import Link from "next/link";
import { ScanPanel } from "@/components/scan-panel";
import { ContextPanel } from "@/components/context-panel";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, Check, ChevronRight, Code, Copy, FileText, Folder, GitFork, Search, Settings2, ScanSearch, FolderGit2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api/repositories/imports";
const sources = {
  github: { label: "GitHub", icon: GitFork, field: "Public repository URL", placeholder: "https://github.com/owner/repository" },
  folder: { label: "Local folder", icon: Folder, field: "Absolute folder path", placeholder: "C:/projects/repository" },
  zip: { label: "ZIP archive", icon: Archive, field: "Repository archive", placeholder: "" },
};
type Kind = keyof typeof sources;
type Entry = { name: string; kind: string; start_line: number; end_line: number };
type IndexedFile = {
  path: string; language: string; parse: string; symbols_status: string; imports_status: string;
  symbols: Entry[]; imports: Entry[];
};
type Job = {
  id: string; name: string | null; kind: Kind; status: string; indexed: number; skipped: number; reused: number;
  snapshot: string | null; error: string | null; languages: Record<string, number> | null;
  created_at: string; files?: IndexedFile[]; matches?: number;
};
type Branch = { dirs: Map<string, Branch>; files: IndexedFile[] };
const colors = ["#8b5cf6", "#0891b2", "#ec4899", "#059669", "#ea580c", "#6366f1"];
const button = "glass cursor-pointer px-3 py-2 text-sm hover:bg-violet-500/10 disabled:cursor-default disabled:opacity-50";
const field = "glass w-full min-w-0 px-3 py-2 text-sm";
const activeJob = (job?: Job) => job?.status === "running" || job?.status === "queued";

async function read<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`);
  }
  return response.json();
}

function fileTree(files: IndexedFile[]): Branch {
  const root: Branch = { dirs: new Map(), files: [] };
  for (const file of files) {
    let branch = root;
    for (const dir of file.path.split("/").slice(0, -1)) {
      if (!branch.dirs.has(dir)) branch.dirs.set(dir, { dirs: new Map(), files: [] });
      branch = branch.dirs.get(dir)!;
    }
    branch.files.push(file);
  }
  return root;
}

function Entries({ title, status, entries }: { title: string; status: string; entries: Entry[] }) {
  return <section className="min-w-0 space-y-1">
    <h4 className="font-semibold">{title} <span className="muted font-normal">· {status.toLowerCase().replaceAll("_", " ")}</span></h4>
    {entries.length ? <ul className="divide-y divide-violet-500/15">{entries.map((entry, i) =>
      <li key={i} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2">
        <div className="min-w-0"><code className="break-all">{entry.name}</code>
          <p className="muted text-xs">{entry.kind.replaceAll("_", " ")}</p></div>
        <span className="muted whitespace-nowrap text-xs">{entry.start_line === entry.end_line
          ? `Line ${entry.start_line}` : `Lines ${entry.start_line}–${entry.end_line}`}</span>
      </li>)}</ul> : <p className="muted text-xs">No entries.</p>}
  </section>;
}

function Tree({ branch, depth = 0, expanded = false }: { branch: Branch; depth?: number; expanded?: boolean }) {
  return <ul className={depth > 0 && depth <= 5 ? "ml-1.5 space-y-1 border-l border-violet-500/25 pl-1.5 sm:ml-3 sm:pl-2" : "space-y-1"}>
    {Array.from(branch.dirs, ([name, child]) => <li key={name}>
      <details open={expanded || undefined}>
        <summary className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 hover:bg-violet-500/10 [&::-webkit-details-marker]:hidden">
          <ChevronRight size={14} className="shrink-0 [[open]>&]:rotate-90" /><Folder size={16} className="shrink-0 text-violet-600 dark:text-violet-300" />
          <span className="break-all font-medium">{name}</span>
        </summary>
        <Tree branch={child} depth={depth + 1} expanded={expanded} />
      </details>
    </li>)}
    {branch.files.map(file => {
      const Icon = file.language === "text" ? FileText
        : ["json", "yaml", "dockerfile"].includes(file.language) ? Settings2 : Code;
      const functions = file.symbols.filter(entry => /function|method/.test(entry.kind));
      const classes = file.symbols.filter(entry => /class/.test(entry.kind));
      const other = file.symbols.filter(entry => !/function|method|class/.test(entry.kind));
      return <li key={file.path}><details>
        <summary className="flex cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 rounded-lg px-2 py-2 hover:bg-violet-500/10 [&::-webkit-details-marker]:hidden">
          <ChevronRight size={14} className="shrink-0 [[open]>&]:rotate-90" />
          <Icon size={16} className="shrink-0 text-cyan-700 dark:text-cyan-300" />
          <span className="break-all">{file.path.split("/").at(-1)}</span>
          <span className="muted ml-auto text-xs">{file.language}</span>
        </summary>
        <div className="glass mx-2 mb-2 space-y-3 p-3 text-sm sm:p-4">
          <p className="muted break-all text-xs">{file.path} · Parse {file.parse.toLowerCase().replaceAll("_", " ")}</p>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="min-w-0 space-y-3">
              {!!functions.length && <Entries title="Functions and methods" status={file.symbols_status} entries={functions} />}
              {!!classes.length && <Entries title="Classes" status={file.symbols_status} entries={classes} />}
              {(!!other.length || !file.symbols.length) && <Entries title="Symbols" status={file.symbols_status} entries={other} />}
            </div>
            <Entries title="Imports" status={file.imports_status} entries={file.imports} />
          </div>
        </div>
      </details></li>;
    })}
  </ul>;
}

function Distribution({ languages }: { languages: Record<string, number> | null }) {
  const items = Object.entries(languages ?? {}).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const total = items.reduce((sum, [, count]) => sum + count, 0);
  return <section className="glass space-y-4 p-4 sm:p-5">
    <h3 className="font-semibold">Language distribution</h3>
    {total ? <>
      <div aria-hidden="true" className="flex h-3 overflow-hidden rounded-full">
        {items.map(([name, count], i) => <div key={name} style={{ width: `${100 * count / total}%`, backgroundColor: colors[i % colors.length] }} />)}
      </div>
      <ul className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 xl:grid-cols-3">
        {items.map(([name, count], i) => <li className="flex items-center gap-2" key={name}>
          <span aria-hidden="true" className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: colors[i % colors.length] }} />
          <span className="capitalize">{name === "text" ? "Other text" : name}</span>
          <span className="muted ml-auto tabular-nums">{count} · {(100 * count / total).toLocaleString(undefined, { maximumFractionDigits: 1 })}%</span>
        </li>)}
      </ul>
    </> : <p className="muted text-sm">No indexed files to chart.</p>}
  </section>;
}

function Snapshot({ hash }: { hash: string }) {
  const [message, setMessage] = useState("");
  return <div className="flex flex-wrap items-center gap-2 text-sm">
    <span className="muted">Snapshot</span>
    <code title={hash}>{hash.slice(0, 12)}…</code>
    <button type="button" className={button} aria-label="Copy full snapshot hash" onClick={async () => {
      try { await navigator.clipboard.writeText(hash); setMessage("Copied"); }
      catch { setMessage("Clipboard unavailable"); }
    }}><Copy size={14} /></button>
    <span role="status" className="muted">{message}</span>
  </div>;
}

export function RepositoryWorkspace({ view }: { view: "repositories" | "analysis" }) {
  const analysis = view === "analysis";
  const router = useRouter();
  const selected = useSearchParams().get("import") ?? "";
  const [kind, setKind] = useState<Kind>("zip");
  const [zipBaseline, setZipBaseline] = useState("");
  const [history, setHistory] = useState<Job[]>([]);
  const [job, setJob] = useState<Job>();
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [sending, setSending] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [loadedPage, setLoadedPage] = useState("");
  const source = sources[kind];

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const options = { signal: controller.signal };
    const poll = async () => {
      try {
        const jobs = await read<Job[]>(API, options);
        if (controller.signal.aborted) return;
        setHistory(jobs);
        const current = selected || jobs[0]?.id;
        const params = new URLSearchParams({ offset: String(offset), q: search });
        const summary = jobs.find(item => item.id === current);
        if (current && !/^[a-f0-9]{32}$/.test(current)) throw new Error("Snapshot unavailable");
        const detail = current && (analysis || !summary)
          ? await read<Job>(`${API}/${current}?${params}`, options) : summary;
        if (controller.signal.aborted) return;
        setJob(detail);
        setLoadedPage(JSON.stringify([current, offset, search]));
        setLoadError("");
        if (jobs.some(activeJob) || activeJob(detail)) timer = setTimeout(poll, 800);
      } catch (err) {
        if (!controller.signal.aborted) setLoadError((err as Error).message);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [analysis, selected, offset, search, refresh]);

  useEffect(() => {
    const timer = setTimeout(() => { setSearch(query.trim()); setOffset(0); }, 220);
    return () => clearTimeout(timer);
  }, [query]);

  function choose(id: string) {
    router.replace(`/${view}?import=${encodeURIComponent(id)}`, { scroll: false });
    setOffset(0);
    setQuery("");
    setSearch("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("source");
    if (!value || (value instanceof File && !value.name)) return;
    setSending(true);
    setSubmitError("");
    try {
      const params = new URLSearchParams();
      if (value instanceof File) {
        params.set("filename", value.name);
        if (zipBaseline) params.set("base_import", zipBaseline);
      }
      const suffix = params.size ? `?${params}` : "";
      const result = await read<{ id: string }>(`${API}/${kind}${suffix}`, {
        method: "POST",
        headers: { "Content-Type": kind === "zip" ? "application/zip" : "application/json" },
        body: kind === "zip" ? value : JSON.stringify({ source: String(value).trim() }),
      });
      choose(result.id);
    } catch (err) {
      setSubmitError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  const current = job && (!selected || job.id === selected) ? job : undefined;
  const treeLoading = current && loadedPage !== JSON.stringify([current.id, offset, search]);
  const matches = current?.matches ?? 0;
  const PageIcon = analysis ? ScanSearch : FolderGit2;
  const linkedView = analysis ? "repositories" : "analysis";
  return <div className="repository-layout space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="flex items-center gap-3 text-3xl font-semibold tracking-tight">
        <PageIcon className="text-violet-600 dark:text-violet-300" size={26} />{analysis ? "Analysis" : "Repositories"}
      </h1>
      <Link className={button} href={current ? `/${linkedView}?import=${encodeURIComponent(current.id)}` : `/${linkedView}`}>
        {analysis ? "Manage repositories" : "Open analysis"}
      </Link>
    </header>
    {!analysis && <section className="glass space-y-4 p-4 sm:p-6">
      <h2 className="text-lg font-semibold">Import a repository</h2>
      <form onSubmit={submit} className="space-y-4">
        <div role="group" aria-label="Import source" className="flex flex-wrap gap-2">
          {(Object.keys(sources) as Kind[]).map(key => {
            const { icon: Icon, label } = sources[key];
            return <button key={key} type="button" aria-pressed={kind === key}
              className={`${button} flex items-center gap-2 ${kind === key ? "bg-violet-500/20 font-semibold ring-1 ring-violet-500/45" : ""}`}
              onClick={() => { setKind(key); setSubmitError(""); }}><Icon size={17} />{label}</button>;
          })}
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="grid min-w-0 flex-1 gap-1.5 text-sm font-medium">
            {source.field}
            <input key={kind} required type={kind === "zip" ? "file" : kind === "github" ? "url" : "text"}
              accept={kind === "zip" ? ".zip" : undefined} placeholder={source.placeholder}
              name="source" className={`${field} file:mr-3 file:cursor-pointer file:font-semibold`} />
          </label>
          <button disabled={sending || history.some(activeJob)} className="cursor-pointer rounded-xl bg-violet-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-violet-800 disabled:cursor-default disabled:opacity-60">
            {sending ? "Submitting…" : "Import and index"}
          </button>
        </div>
        {kind === "zip" && history.some(item => item.kind === "zip" && item.status === "completed") &&
          <label className="grid max-w-xl gap-1.5 text-sm font-medium">ZIP repository
            <select className={`${field} [&>option]:bg-[var(--bg1)]`} value={zipBaseline} onChange={event => setZipBaseline(event.target.value)}>
              <option value="">Create a separate repository</option>
              {history.filter(item => item.kind === "zip" && item.status === "completed").map(item =>
                <option value={item.id} key={item.id}>Link to {item.name || "ZIP archive"} · {new Date(item.created_at).toLocaleString()}</option>)}
            </select>
          </label>}
      </form>
      {submitError && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{submitError}</p>}
    </section>}
    <section className="glass space-y-4 p-4 sm:p-6">
      <h2 className="text-lg font-semibold">{analysis ? "Select a snapshot" : "Import history"}</h2>
      {(loading || (selected && !current && !loadError)) && <p role="status" className="muted text-sm">Loading imports…</p>}
      {loadError && <div className="flex flex-wrap items-center gap-2 text-sm">
        <p role="alert" className="text-red-700 dark:text-red-300">Could not load imports. {loadError}</p>
        <button className={button} onClick={() => setRefresh(refresh + 1)}>Retry</button>
      </div>}
      {!loading && !history.length && !loadError && <p className="muted text-sm">No repositories imported yet.</p>}
      {!!history.length && <label className="grid max-w-xl gap-1.5 text-sm font-medium">Repository snapshot
        <select className={`${field} [&>option]:bg-[var(--bg1)]`} value={history.some(item => item.id === selected) ? selected : selected ? "" : history[0].id}
          onChange={event => choose(event.target.value)}>
          {selected && !history.some(item => item.id === selected) && <option value="">
            {current ? current.name || sources[current.kind].label : loadError ? "Snapshot unavailable" : "Loading selected import…"}
          </option>}
          {history.map(item => <option key={item.id} value={item.id}>
            {item.name || sources[item.kind].label} · {new Date(item.created_at).toLocaleString()}
          </option>)}
        </select>
      </label>}
      {analysis && !loading && !history.length && !current && !loadError && <Link className={button} href="/repositories">Import a repository</Link>}
      {current && <>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p role="status" className={`flex items-center gap-2 text-sm font-medium ${current.status === "completed" ? "text-emerald-700 dark:text-emerald-300" : current.status === "failed" ? "text-red-700 dark:text-red-300" : "muted"}`}>
            {current.status === "completed" && <Check size={16} />}
            {current.status === "completed" ? "Indexing complete" : current.status === "failed" ? "Import failed" : current.status === "queued" ? "Waiting to index…" : "Indexing files…"}
          </p>
          {current.snapshot && <Snapshot key={current.id} hash={current.snapshot} />}
        </div>
        {activeJob(current) && <progress aria-label="Indexing files" className="h-2 w-full accent-violet-600" />}
        {current.error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{current.error}</p>}
        <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[
            ["Indexed files", current.indexed], ["Skipped files", current.skipped], ["Reused analyses", current.reused],
            ["Detected languages", current.languages ? Object.keys(current.languages).filter(name => name !== "text").length : "—"],
          ].map(([label, value]) => <div key={label} className="glass p-3 sm:p-4">
            <dt className="muted text-sm">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">{value.toLocaleString()}</dd>
          </div>)}
        </dl>
      </>}
    </section>
    {analysis && current?.status === "completed" && <>
      <ContextPanel key={`context:${current.id}`} mode="analysis" importId={current.id} />
      <ScanPanel key={current.id} mode="analysis" importId={current.id} />
      <Distribution languages={current.languages} />
      <section className="glass space-y-4 p-4 sm:p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h3 className="font-semibold">File tree {!treeLoading && <span className="muted ml-1 text-sm font-normal">{matches.toLocaleString()} files</span>}</h3>
          <label className="relative w-full sm:w-72">
            <span className="sr-only">Search file paths</span>
            <Search size={16} aria-hidden="true" className="muted absolute left-3 top-1/2 z-10 -translate-y-1/2" />
            <input type="search" maxLength={200} className={`${field} pl-9`} placeholder="Search file paths"
              value={query} onChange={event => setQuery(event.target.value)} />
          </label>
        </div>
        {treeLoading ? <p role="status" className="muted text-sm">{loadError ? "File results unavailable." : "Loading files…"}</p>
          : current.files?.length ? <Tree key={`${current.id}:${search}:${offset}`} branch={fileTree(current.files)} expanded={!!search} />
          : <p className="muted text-sm">{search ? "No files match this search." : "No files were indexed."}</p>}
        {!treeLoading && matches > 50 && <div className="flex flex-wrap items-center gap-2">
          <button className={button} disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button>
          <span className="muted px-1 text-sm">{offset + 1}–{Math.min(offset + 50, matches)} of {matches}</span>
          <button className={button} disabled={offset + 50 >= matches} onClick={() => setOffset(offset + 50)}>Next</button>
        </div>}
      </section>
    </>}
  </div>;
}
