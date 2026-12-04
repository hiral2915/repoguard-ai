"use client";

import { FormEvent, useEffect, useState } from "react";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api";
const input = "glass w-full min-w-0 px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const action = "glass px-3 py-2 text-sm hover:bg-violet-500/10 disabled:opacity-50";
const groups: Record<string, string> = { HUMAN_ONLY: "Human-only", AI_ONLY: "AI-only", AI_REPOGUARD: "AI+RepoGuard" };
const categories = ["Complexity", "Maintainability and churn", "Duplication", "Code smells",
  "Security and dependency integrity", "Documentation", "Testability", "Cycle time", "Comprehension proxies"];
const title = (value: string) => value.replaceAll("_", " ");
const show = (value: number | null | undefined) => value == null ? "Unavailable" : new Intl.NumberFormat(undefined, { maximumFractionDigits: 5 }).format(value);

type Experiment = { id: string; title: string };
type Snapshot = { id: string; name: string | null; repository_id: string; created_at: string; status: string; snapshot: string | null };
type Metric = { category: number; value: number | null; unit: string; kind: string; formula: string; denominator: number | null;
  coverage: string; reason: string | null; source: string | null; version: string; applicability: string };
type Observation = { id: string; task: string; cohort: string; metrics: Record<string, Metric>;
  provenance: { snapshot_hash: string; scan_id: string | null }; telemetry?: { verification: string };
  snapshot_comparison?: { metrics: Record<string, { before: number | null; after: number | null; delta: number | null; reason: string | null }> } };
type Group = { n: number; mean: number | null; median: number | null; sd: number | null; values: number[] };
type Pair = { left: string; right: string; paired_n: number; incompatible_n: number; non_tied_n: number;
  percent_change: number | null; median_delta: number | null; sign_effect: number | null; p_value: number | null; test: string };
type Dossier = { observations: Observation[]; comparisons: Record<string, { groups: Record<string, Group>; pairs: Pair[] }>; limitations: string };

async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch(API + path, { signal, ...(body && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }) });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(typeof result.detail === "string" ? result.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

export function ResearchWorkspace() {
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [selected, setSelected] = useState("");
  const [loaded, setLoaded] = useState<{ id: string; data: Dossier }>();
  const [titleText, setTitleText] = useState("");
  const [task, setTask] = useState("");
  const [cohort, setCohort] = useState("HUMAN_ONLY");
  const [snapshot, setSnapshot] = useState("");
  const [baseline, setBaseline] = useState("");
  const [createConsent, setCreateConsent] = useState(false);
  const [consent, setConsent] = useState(false);
  const [metricKey, setMetricKey] = useState("cyclomatic");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [initialized, setInitialized] = useState(false);
  const data = loaded?.id === selected ? loaded.data : undefined;
  const experimentPath = `/research/experiments/${selected}`;

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([request<Experiment[]>("/research/experiments", undefined, controller.signal),
      request<Snapshot[]>("/repositories/imports", undefined, controller.signal)]).then(([items, imports]) => {
      if (controller.signal.aborted) return;
      setExperiments(items); setSelected(items[0]?.id ?? "");
      const completed = imports.filter(row => row.status === "completed");
      setSnapshots(completed); setSnapshot(completed[0]?.id ?? "");
    }).catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setInitialized(true); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    request<Dossier>(experimentPath, undefined, controller.signal).then(result => {
      if (!controller.signal.aborted) setLoaded({ id: selected, data: result });
    }).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [experimentPath, selected]);

  async function run(work: () => Promise<void>) {
    setBusy(true); setError("");
    try { await work(); }
    catch (err) { setError(err instanceof Error ? err.message : "Request failed"); }
    finally { setBusy(false); }
  }

  async function reload() {
    setLoaded({ id: selected, data: await request<Dossier>(experimentPath) });
  }

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const row = await request<Experiment>("/research/experiments", { title: titleText, consent: createConsent });
      setExperiments(prev => [row, ...prev]); setSelected(row.id); setTitleText(""); setCreateConsent(false);
    });
  }

  const current = snapshots.find(row => row.id === snapshot);
  const eligible = snapshots.filter(row => current && row.repository_id === current.repository_id &&
    row.id !== current.id && new Date(row.created_at) < new Date(current.created_at));
  const definition = data?.observations[0]?.metrics[metricKey];
  const comparison = data?.comparisons[metricKey];
  return <>
    {error && <p className="glass p-4" role="alert">{error}</p>}
    <section className="glass space-y-4 p-4 sm:p-6">
      <h2 className="text-lg font-semibold">Opt-in experiments</h2>
      {!initialized && <p role="status">Loading experiments…</p>}
      <form className="grid max-w-xl gap-3" onSubmit={create}>
        <label className="grid gap-1 text-sm">Experiment title
          <input className={input} value={titleText} maxLength={160} required onChange={event => setTitleText(event.target.value)} />
        </label>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={createConsent}
          onChange={event => setCreateConsent(event.target.checked)} /> Opt in to storing aggregated research observations</label>
        <button className={`${action} justify-self-start`} disabled={busy || !initialized || !createConsent}>Create experiment</button>
      </form>
      {experiments.length > 0 && <label className="grid max-w-xl gap-1 text-sm">Experiment
        <select className={input} value={selected} disabled={busy}
          onChange={event => { setSelected(event.target.value); setError(""); }}>
          {experiments.map(row => <option value={row.id} key={row.id}>{row.title}</option>)}
        </select>
      </label>}
      {selected && <div className="flex flex-wrap gap-2">
        {["json", "csv", "markdown", "pdf"].map(format => <a className={action} key={format}
          href={`${API}${experimentPath}/report/${format}`}>Download {format.toUpperCase()}</a>)}
        <button className={action} disabled={busy} onClick={() => {
          if (!window.confirm("Delete this experiment and all its observations and telemetry?")) return;
          void run(async () => {
            await request(`${experimentPath}/delete`, {});
            const remaining = experiments.filter(row => row.id !== selected);
            setExperiments(remaining); setSelected(remaining[0]?.id ?? ""); setLoaded(undefined);
          });
        }}>Delete experiment</button>
      </div>}
    </section>
    {selected && <section className="glass space-y-4 p-4 sm:p-6">
      <h2 className="text-lg font-semibold">Record a snapshot observation</h2>
      <p className="muted text-sm">Use the same anonymous task code for equivalent work across groups. Group membership is self-declared.</p>
      {!snapshots.length && <p>Import a completed snapshot to record an observation.</p>}
      <form className="grid gap-3" onSubmit={event => {
        event.preventDefault();
        void run(async () => {
          await request(`${experimentPath}/observations`, { task, cohort, import_id: snapshot, baseline_id: baseline || null, consent });
          setConsent(false); await reload();
        });
      }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1 text-sm">Anonymous task code
            <input className={input} required pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,63}" value={task} onChange={event => setTask(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm">Declared group
            <select className={input} value={cohort} onChange={event => setCohort(event.target.value)}>
              {Object.entries(groups).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm">Snapshot
            <select className={input} value={snapshot} onChange={event => { setSnapshot(event.target.value); setBaseline(""); }}>
              {snapshots.map(row => <option key={row.id} value={row.id}>{row.name ?? "Repository"} · {row.snapshot?.slice(0, 12)}</option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm">Earlier snapshot of the same repository
            <select className={input} value={baseline} onChange={event => setBaseline(event.target.value)}>
              <option value="">No baseline</option>
              {eligible.map(row => <option key={row.id} value={row.id}>{row.name ?? "Repository"} · {row.snapshot?.slice(0, 12)}</option>)}
            </select>
          </label>
        </div>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={consent}
          onChange={event => setConsent(event.target.checked)} /> Confirm the declared group and consent to capture snapshot measures</label>
        <button className={`${action} justify-self-start`} disabled={busy || !consent || !snapshot}>Record observation</button>
      </form>
      {data && !data.observations.length && <p className="muted text-sm">No observations have been recorded.</p>}
    </section>}
    {data && data.observations.length > 0 && <section className="glass space-y-4 p-4 sm:p-6">
      <h2 className="text-lg font-semibold">Group comparison</h2>
      <p className="muted text-sm">{data.limitations}</p>
      <label className="grid max-w-xl gap-1 text-sm">Measure
        <select className={input} value={metricKey} onChange={event => setMetricKey(event.target.value)}>
          {categories.map((name, i) => <optgroup key={name} label={name}>
            {Object.entries(data.observations[0].metrics).filter(([, value]) => value.category === i + 1)
              .map(([key]) => <option value={key} key={key}>{title(key)}</option>)}
          </optgroup>)}
        </select>
      </label>
      {definition && <p className="muted text-sm">{definition.kind} · {definition.unit} · {definition.formula} · {definition.applicability}</p>}
      {comparison && <>
        <div className="grid gap-2 md:grid-cols-3">
          {Object.entries(comparison.groups).map(([key, group]) => <div key={key} className="glass space-y-2 p-3 text-sm">
            <h3 className="font-medium">{groups[key]}</h3>
            <p>n = {group.n} · mean {show(group.mean)} · median {show(group.median)} · SD {show(group.sd)}</p>
            <details><summary className="cursor-pointer">Distribution</summary>
              <p className="break-words">{group.values.length ? group.values.map(show).join(", ") : "No measured values"}</p>
            </details>
          </div>)}
        </div>
        <div className="space-y-2">
          <h3 className="font-medium">Paired task comparisons</h3>
          {comparison.pairs.map(pair => <div className="rounded-lg border border-current/10 p-3 text-sm" key={pair.left + pair.right}>
            <p>{groups[pair.right]} compared with {groups[pair.left]} · {pair.paired_n} compatible pairs · {pair.incompatible_n} incompatible</p>
            <p className="muted">Median delta {show(pair.median_delta)} · Change % {show(pair.percent_change)} · Sign effect {show(pair.sign_effect)} · p {show(pair.p_value)}</p>
            <p className="muted">{pair.test} · {pair.non_tied_n} non-tied pairs</p>
          </div>)}
        </div>
      </>}
      <h3 className="font-medium">Recorded evidence</h3>
      {data.observations.map(row => {
        const value = row.metrics[metricKey];
        const delta = row.snapshot_comparison?.metrics[metricKey];
        return <details className="rounded-lg border border-current/10 p-3 text-sm" key={row.id}>
          <summary className="cursor-pointer break-words">{row.task} · {groups[row.cohort]} · {show(value?.value)}</summary>
          <p className="mt-2 break-all">Snapshot {row.provenance.snapshot_hash} · Scan {row.provenance.scan_id ?? "unavailable"}</p>
          {value && <p>{value.coverage} · {value.source ?? "No source"} · {value.version} · denominator {show(value.denominator)}{value.reason && ` · ${value.reason}`}</p>}
          {delta && <p>Baseline {show(delta.before)} · Current {show(delta.after)} · Delta {show(delta.delta)}{delta.reason && ` · ${delta.reason}`}</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {row.telemetry && <button className={action} disabled={busy} onClick={() => {
              if (window.confirm("Delete the telemetry for this observation?")) void run(async () => {
                await request(`${experimentPath}/observations/${row.id}/telemetry/delete`, {}); await reload();
              });
            }}>Delete telemetry</button>}
            <button className={action} disabled={busy} onClick={() => {
              if (window.confirm("Delete this observation and its telemetry?")) void run(async () => {
                await request(`${experimentPath}/observations/${row.id}/delete`, {}); await reload();
              });
            }}>Delete observation</button>
          </div>
        </details>;
      })}
    </section>}
  </>;
}
