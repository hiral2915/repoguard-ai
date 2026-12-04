"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api";
const field = "glass min-w-0 w-full px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const button = "glass px-3 py-2 text-sm font-medium hover:bg-violet-500/10 disabled:opacity-50";
const panel = "glass min-w-0 space-y-4 p-4 sm:p-6";
const tools = ["semgrep", "gitleaks", "trivy", "osv", "registry"];
const levels = ["critical", "high", "medium", "low", "info"];

type Evidence = { file: string; start_line: number; end_line: number; snippet?: string; test?: boolean };
type Run = { id: string; criterion: number; status: string; expected: string; actual: string; test: Evidence; reviewed_at: string | null };
type Target = { file: string; symbol: string };
type Criterion = {
  expected: string; code: Evidence[]; tests: Evidence[]; implementation: string; status: string; latest_run: Run | null;
  target?: (Target & { status: string; reason: string }) | null; target_evidence?: Evidence | null;
};
type Revision = {
  id: string; version: number; requirement: string; mandatory: boolean; approved_at: string | null;
  ambiguities: string[]; criteria: Criterion[]; implementation: string; runs: Run[];
};
type Policy = { require_scan: boolean; require_requirements: boolean; required_tools: string[]; blocking_severities: string[] };
type Data = {
  gate: { status: string; failures: string[]; gaps: string[] }; policy: Policy;
  requirements: Revision[]; revision_history: Revision[]; retrieval_ready: boolean;
  traceability_note: string; coverage: string; coverage_reason: string; unmapped_tests: number;
  tests: { file: string; language: string; execution: string; parse: string; locations: (Evidence & { name: string })[] }[];
};
type Proposal = { criteria: string[]; ambiguities: string[]; tests: string[]; citations: Evidence[]; model: string };
type DraftCriterion = { expected: string; code: string; tests: string; target: Target };
type Draft = { requirement: string; mandatory: boolean; ambiguities: string; criteria: DraftCriterion[]; previous_id?: string };
type Snapshot = { id: string; name: string | null; kind: string; status: string; snapshot: string | null };
type Mode = "requirements" | "testing" | "analysis" | "reports";

const blankCriterion = () => ({ expected: "", code: "", tests: "", target: { file: "", symbol: "" } });
const blankDraft = (): Draft => ({ requirement: "", mandatory: true, ambiguities: "", criteria: [blankCriterion()] });
const position = (ref: Evidence) => `${ref.file}:${ref.start_line}-${ref.end_line}`;
const lines = (value: string) => value.split("\n").map(line => line.trim()).filter(Boolean);

function links(value: string) {
  return lines(value).map(line => {
    const match = /^(.*):(\d+)-(\d+)$/.exec(line);
    if (!match) throw new Error("Enter evidence as path:start-end, one range per line.");
    return { file: match[1], start_line: Number(match[2]), end_line: Number(match[3]) };
  });
}

async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await fetch(API + path, {
    signal,
    ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail)
      ? detail.map(item => `${item.loc.slice(1).join(".")} — ${item.msg}`).join(" · ") : `HTTP ${response.status}`);
  }
  return data;
}

export function VerificationPanel({ mode, importId, scanId }: { mode: Mode; importId?: string; scanId?: string }) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!importId);
  useEffect(() => {
    if (importId) return;
    const controller = new AbortController();
    request<Snapshot[]>("/repositories/imports", undefined, controller.signal).then(rows => {
      const completed = rows.filter(row => row.status === "completed");
      setSnapshots(completed);
      const requested = new URLSearchParams(window.location.search).get("snapshot");
      setSelected(completed.find(row => row.id === requested)?.id ?? completed[0]?.id ?? "");
    }).catch(err => {
      if (!controller.signal.aborted) setError(err.message);
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [importId]);
  const id = importId ?? selected;
  return <>
    {!importId && <section className={panel}>
      {error ? <p role="alert">{error}</p> : loading ? <p role="status">Loading snapshots…</p> : snapshots.length
        ? <label className="grid max-w-xl gap-1.5 text-sm">Repository snapshot
            <select className={field} value={selected} onChange={event => setSelected(event.target.value)}>
              {snapshots.map(row => <option key={row.id} value={row.id}>{row.name ?? row.kind} · {row.snapshot?.slice(0, 12)}</option>)}
            </select>
          </label>
        : <p>Import a repository to review requirement and test evidence. <Link className="underline" href="/repositories">Repositories</Link></p>}
    </section>}
    {id && <Workspace key={id} id={id} mode={mode} scanId={scanId} />}
  </>;
}

function Workspace({ id, mode, scanId }: { id: string; mode: Mode; scanId?: string }) {
  const base = `/verification/${id}`;
  const summary = mode === "analysis" || mode === "reports";
  const [data, setData] = useState<Data>();
  const [draft, setDraft] = useState<Draft>(blankDraft);
  const [policy, setPolicy] = useState<Policy>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const [proposal, setProposal] = useState<Proposal>();
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<Evidence[]>();
  const [activeCriterion, setActiveCriterion] = useState(0);
  const [testFilter, setTestFilter] = useState("");
  const [runTarget, setRunTarget] = useState("");
  const reload = useCallback(async (signal?: AbortSignal) => {
    const params = new URLSearchParams({ summary: String(summary) });
    if (scanId) params.set("scan_id", scanId);
    const next = await request<Data>(`${base}?${params}`, undefined, signal);
    if (!signal?.aborted) setData(next);
    return next;
  }, [base, scanId, summary]);
  useEffect(() => {
    const controller = new AbortController();
    reload(controller.signal).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [reload]);
  const running = data?.requirements.some(row => row.criteria.some(item => item.latest_run?.status === "RUNNING"));
  useEffect(() => {
    if (!running) return;
    const controller = new AbortController();
    const poll = setInterval(() => reload(controller.signal)
      .catch(err => { if (!controller.signal.aborted) setError(err.message); }), 1600);
    return () => { clearInterval(poll); controller.abort(); };
  }, [running, reload]);

  async function action(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await work(); }
    catch (err) { setError(err instanceof Error ? err.message : "Request failed"); }
    finally { setBusy(false); }
  }

  const post = (path: string, body: object) => request(base + path, body);
  const revise = (row: Revision) => {
    setDraft({ requirement: row.requirement, mandatory: row.mandatory, previous_id: row.id,
      ambiguities: row.ambiguities.join("\n"),
      criteria: row.criteria.map(item => ({ expected: item.expected, code: item.code.map(position).join("\n"),
        target: { file: item.target?.file ?? "", symbol: item.target?.symbol ?? "" },
        tests: item.tests.map(position).join("\n") })) });
    setActiveCriterion(0);
    setProposal(undefined);
    document.getElementById("requirement-draft")?.scrollIntoView({ block: "start" });
  };
  const changeCriterion = (index: number, value: Partial<DraftCriterion>) =>
    setDraft(prev => ({ ...prev, criteria: prev.criteria.map((item, i) => i === index ? { ...item, ...value } : item) }));

  if (!data) return <section className={panel}><p role={error ? "alert" : "status"}>{error || "Loading verification evidence…"}</p>
    {error && <button className={button} disabled={busy} onClick={() => void action(async () => { await reload(); })}>Retry</button>}
  </section>;
  const gate = data.gate;
  const formPolicy = policy ?? data.policy;
  const consentField = <label className="flex items-start gap-2 text-sm">
    <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
    Allow Gemini to receive redacted requirement text and relevant indexed excerpts for this request
  </label>;
  const showRequirements = mode === "requirements" || mode === "testing";
  return <>
    <section className={panel}>
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 className="text-lg font-semibold">Quality gate</h2>
        <strong>{gate.status.replaceAll("_", " ")}</strong>
      </div>
      {!!(gate.failures.length || gate.gaps.length) && <ul className="list-disc space-y-1 pl-5 text-sm">
        {[...gate.failures, ...gate.gaps].map(reason => <li key={reason} className="break-words">{reason}</li>)}
      </ul>}
      <p className="muted text-sm">Runtime coverage {data.coverage.toLowerCase()}. {data.coverage_reason}.</p>
      {mode === "analysis" || mode === "reports" ? <div className="flex flex-wrap gap-2">
        <Link className={button} href={`/requirements?snapshot=${id}`}>Requirements</Link>
        <Link className={button} href={`/testing?snapshot=${id}`}>Testing</Link>
      </div> : <details className="space-y-3">
        <summary className="cursor-pointer text-sm font-medium">Configure mandatory checks</summary>
        <div className="grid gap-2 text-sm">
          <label><input type="checkbox" checked={formPolicy.require_scan}
            onChange={event => setPolicy({ ...formPolicy, require_scan: event.target.checked })} /> Completed scan</label>
          <label><input type="checkbox" checked={formPolicy.require_requirements}
            onChange={event => setPolicy({ ...formPolicy, require_requirements: event.target.checked })} /> At least one mandatory requirement</label>
          <fieldset className="flex flex-wrap gap-3">
            <legend>Required scanners</legend>
            {tools.map(tool => <label key={tool}><input type="checkbox" checked={formPolicy.required_tools.includes(tool)}
              onChange={event => setPolicy({ ...formPolicy, required_tools: event.target.checked
                ? [...formPolicy.required_tools, tool] : formPolicy.required_tools.filter(value => value !== tool) })} /> {tool}</label>)}
          </fieldset>
          <fieldset className="flex flex-wrap gap-3">
            <legend>Blocking confirmed security severities</legend>
            {levels.map(level => <label key={level}><input type="checkbox" checked={formPolicy.blocking_severities.includes(level)}
              onChange={event => setPolicy({ ...formPolicy, blocking_severities: event.target.checked
                ? [...formPolicy.blocking_severities, level] : formPolicy.blocking_severities.filter(value => value !== level) })} /> {level}</label>)}
          </fieldset>
        </div>
        <button className={button} disabled={!policy || busy} onClick={() => void action(async () => {
          await post("/policy", formPolicy); await reload(); setPolicy(undefined);
        })}>Save policy</button>
      </details>}
    </section>
    {error && <p className={panel} role="alert">{error}</p>}
    {mode === "requirements" && <form id="requirement-draft" className={panel} onSubmit={event => {
      event.preventDefault();
      void action(async () => {
        await post("/requirements", { ...draft, ambiguities: lines(draft.ambiguities),
          criteria: draft.criteria.map(item => ({ expected: item.expected, code: links(item.code), tests: links(item.tests),
            target: item.target.file.trim() || item.target.symbol.trim() ? item.target : null })) });
        setDraft(blankDraft()); setActiveCriterion(0); setProposal(undefined); await reload();
      });
    }}>
      <h2 className="text-lg font-semibold">{draft.previous_id ? "Revise requirement" : "Add requirement"}</h2>
      <label className="grid gap-1 text-sm">Requirement text
        <textarea className={field} required maxLength={2400} rows={3} value={draft.requirement}
          onChange={event => setDraft({ ...draft, requirement: event.target.value })} />
      </label>
      {consentField}
      <button type="button" className={button} disabled={busy || !consent || !draft.requirement.trim()} onClick={() => void action(async () => {
        const result = await request<Proposal>(`${base}/proposals`, { mode: "criteria", text: draft.requirement, external_consent: consent });
        setProposal(result);
      })}>Suggest acceptance criteria with Gemini</button>
      {proposal && <div className="space-y-2 text-sm">
        <p>Unverified suggestions from {proposal.model}</p>
        <ul className="list-disc pl-5">{[...proposal.criteria, ...proposal.ambiguities].map((item, index) => <li key={index}>{item}</li>)}</ul>
        <button type="button" className={button} onClick={() => {
          setDraft({ ...draft, ambiguities: proposal.ambiguities.join("\n"),
            criteria: proposal.criteria.map(expected => ({ ...blankCriterion(), expected })) });
          setActiveCriterion(0);
        }}>Use suggestions in draft</button>
      </div>}
      <label className="grid gap-1 text-sm">Unresolved ambiguities, one per line
        <textarea className={field} rows={2} value={draft.ambiguities}
          onChange={event => setDraft({ ...draft, ambiguities: event.target.value })} />
      </label>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={draft.mandatory}
        onChange={event => setDraft({ ...draft, mandatory: event.target.checked })} /> Mandatory criterion validation</label>
      {draft.criteria.map((criterion, index) => <fieldset key={index} className="grid gap-2 border-t border-current/10 pt-3">
        <legend className="text-sm font-medium">Criterion {index + 1}</legend>
        <label className="grid gap-1 text-sm">Expected behavior
          <input className={field} maxLength={600} required value={criterion.expected}
            onChange={event => changeCriterion(index, { expected: event.target.value })} />
        </label>
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1 text-sm">Code evidence, one path:start-end per line
            <textarea className={field} value={criterion.code} placeholder="src/example.py:3-8"
              onChange={event => changeCriterion(index, { code: event.target.value })} />
          </label>
          <label className="grid gap-1 text-sm">Test evidence, one path:start-end
            <input className={field} value={criterion.tests} placeholder="tests/test_example.py:4-9"
              onChange={event => changeCriterion(index, { tests: event.target.value })} />
          </label>
        </div>
        <details className="space-y-2 text-sm" open={!!criterion.target.file || undefined}>
          <summary className="cursor-pointer">Expected implementation target</summary>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="grid gap-1">Expected code path
              <input className={field} maxLength={1024} value={criterion.target.file}
                onChange={event => changeCriterion(index, { target: { ...criterion.target, file: event.target.value } })} />
            </label>
            <label className="grid gap-1">Expected declaration name
              <input className={field} maxLength={240} value={criterion.target.symbol}
                onChange={event => changeCriterion(index, { target: { ...criterion.target, symbol: event.target.value } })} />
            </label>
          </div>
        </details>
        {draft.criteria.length > 1 && <button type="button" className={`${button} justify-self-start`} onClick={() => {
          setDraft({ ...draft, criteria: draft.criteria.filter((_, i) => i !== index) }); setActiveCriterion(0);
        }}>Remove criterion {index + 1}</button>}
      </fieldset>)}
      <button type="button" className={button} disabled={draft.criteria.length >= 12}
        onClick={() => setDraft({ ...draft, criteria: [...draft.criteria, blankCriterion()] })}>Add criterion</button>
      <div className="space-y-2 border-t border-current/10 pt-3">
        <h3 className="text-sm font-medium">Find traceability candidates</h3>
        {!data.retrieval_ready && <p className="muted text-sm">Build the snapshot index in Analysis to search excerpts.</p>}
        <div className="flex flex-wrap gap-2">
          <input className={`${field} max-w-sm`} aria-label="Evidence query" maxLength={200} value={query}
            placeholder="Symbol, path or behavior" onChange={event => setQuery(event.target.value)} />
          <button type="button" className={button} disabled={busy || query.trim().length < 2 || !data.retrieval_ready}
            onClick={() => void action(async () => { setMatches(await request<Evidence[]>(`${base}/evidence`, { query })); })}>Find evidence</button>
        </div>
        {matches && <label className="grid max-w-xs gap-1 text-sm">Link candidates to
          <select className={field} value={activeCriterion} onChange={event => setActiveCriterion(Number(event.target.value))}>
            {draft.criteria.map((_, index) => <option key={index} value={index}>Criterion {index + 1}</option>)}
          </select>
        </label>}
        {matches?.length === 0 && <p className="muted text-sm">No matching excerpts.</p>}
        {matches?.map((ref, index) => <div className="space-y-2" key={index}>
          <EvidenceView evidence={ref} />
          <button type="button" className={button} onClick={() => {
            const item = draft.criteria[activeCriterion];
            if (ref.test) changeCriterion(activeCriterion, { tests: position(ref) });
            else if (!lines(item.code).includes(position(ref))) changeCriterion(activeCriterion, { code: [...lines(item.code), position(ref)].join("\n") });
          }}>Link as {ref.test ? "test" : "code"} evidence</button>
        </div>)}
      </div>
      <div className="flex gap-2">
        <button className={button} disabled={busy}>Save draft revision</button>
        {draft.previous_id && <button type="button" className={button} onClick={() => { setDraft(blankDraft()); setActiveCriterion(0); }}>Cancel revision</button>}
      </div>
    </form>}
    {showRequirements && <section className={panel}>
      <h2 className="text-lg font-semibold">{mode === "testing" ? "Requirement validation" : "Current revisions"}</h2>
      <p className="muted text-sm">{data.traceability_note}.</p>
      {mode === "testing" && consentField}
      {!data.requirements.length && <p className="muted text-sm">No requirements have been added to this snapshot.</p>}
      {data.requirements.map(row => <article className="space-y-3 border-t border-current/10 pt-4" key={row.id}>
        <h3 className="break-words font-medium">{row.requirement}</h3>
        <p className="muted text-sm">Version {row.version} · {row.approved_at ? "Approved" : "Draft"} · {row.mandatory ? "Mandatory" : "Optional"} · {row.implementation}</p>
        {!!row.ambiguities.length && <ul className="list-disc pl-5 text-sm">{row.ambiguities.map((item, index) => <li key={index}>{item}</li>)}</ul>}
        {row.criteria.map((criterion, index) => {
          const run = criterion.latest_run;
          const root = `/requirements/${row.id}`;
          const key = `${row.id}:${index}`;
          return <div className="space-y-2 rounded-lg border border-current/10 p-3 text-sm" key={index}>
            <p className="break-words font-medium">{criterion.expected} · {criterion.implementation} · {criterion.status}</p>
            {criterion.target && <p className="muted break-words">{criterion.target.file} · {criterion.target.symbol} · {criterion.target.reason}</p>}
            {criterion.target_evidence && !criterion.code.some(ref => position(ref) === position(criterion.target_evidence!)) &&
              <EvidenceView evidence={criterion.target_evidence} />}
            {criterion.code.map((ref, i) => <EvidenceView key={i} evidence={ref} />)}
            {criterion.tests.map((ref, i) => <EvidenceView key={i} evidence={ref} />)}
            {!criterion.tests.length && <p className="muted">No linked test evidence.</p>}
            {run && <RunView run={run} />}
            {mode === "testing" && <div className="flex flex-wrap gap-2">
              <button className={button} disabled={busy || !!running || !criterion.tests.length || !row.approved_at}
                onClick={() => void action(async () => { await post(`${root}/run`, { approve: true, criterion: index }); await reload(); })}>
                Approve and run linked test file
              </button>
              {run && !run.reviewed_at && ["PASSED", "FAILED"].includes(run.status) && <button className={button} disabled={busy}
                onClick={() => void action(async () => { await post(`${root}/runs/${run.id}/review`, { approve: true }); await reload(); })}>
                Confirm test evaluates criterion
              </button>}
              <button className={button} disabled={busy || !consent || !data.retrieval_ready}
                onClick={() => void action(async () => {
                  setProposal(await request<Proposal>(`${base}/proposals`, { mode: "tests",
                    text: [criterion.expected, row.requirement, ...criterion.code.map(ref => ref.file)].join("\n").slice(0, 2400),
                    external_consent: consent }));
                  setRunTarget(key);
                })}>Propose behavioral scenarios with Gemini</button>
            </div>}
            {mode === "testing" && proposal && runTarget === key && <div className="space-y-2">
              <p>Unverified behavioral scenarios from {proposal.model}. Executable tests require a captured test file.</p>
              <ul className="list-disc pl-5">{proposal.tests.map((item, i) => <li key={i}>{item}</li>)}</ul>
              {proposal.citations.map((ref, i) => <EvidenceView key={i} evidence={ref} />)}
            </div>}
          </div>;
        })}
        {mode === "requirements" && <div className="flex gap-2">
          <button className={button} onClick={() => revise(row)}>Revise</button>
          {!row.approved_at && <button className={button} disabled={busy || !!row.ambiguities.length}
            onClick={() => void action(async () => { await post(`/requirements/${row.id}/approve`, { approve: true }); await reload(); })}>
            Approve revision
          </button>}
        </div>}
        {mode === "testing" && row.runs.length > 0 && <details>
          <summary className="cursor-pointer text-sm">Recent runs</summary>
          <ul className="space-y-2 pt-2">{row.runs.map(run => <li key={run.id}><RunView run={run} /></li>)}</ul>
        </details>}
      </article>)}
    </section>}
    {mode === "requirements" && data.revision_history.length > 0 && <section className={panel}>
      <h2 className="text-lg font-semibold">Revision history</h2>
      {data.revision_history.map(row => <details key={row.id} className="break-words text-sm">
        <summary className="cursor-pointer">Version {row.version} · {row.approved_at ? "Approved" : "Draft"} · {row.requirement}</summary>
        {row.criteria.map((item, index) => <div key={index} className="space-y-1 pt-2">
          <p>{item.expected}</p>
          {[...item.code, ...item.tests].map((ref, i) => <EvidenceView key={i} evidence={ref} />)}
        </div>)}
      </details>)}
    </section>}
    {mode === "testing" && <section className={panel}>
      <h2 className="text-lg font-semibold">Discovered test files</h2>
      <p className="muted text-sm">{data.tests.length} path-based candidates · {data.unmapped_tests} without a requirement link</p>
      <input className={`${field} max-w-sm`} aria-label="Filter discovered test files" placeholder="Filter by path or language"
        value={testFilter} onChange={event => setTestFilter(event.target.value)} />
      <div className="max-h-96 space-y-2 overflow-auto">
        {data.tests.filter(item => `${item.file} ${item.language}`.toLowerCase().includes(testFilter.toLowerCase())).map(item => <details
          className="break-all text-sm" key={item.file}>
          <summary className="cursor-pointer">{item.file} · {item.language} · {item.execution.replaceAll("_", " ")}</summary>
          <p className="muted">Parse {item.parse.toLowerCase()}</p>
          {item.locations.map((ref, index) => <p key={index}>{ref.name} · {position(ref)}</p>)}
        </details>)}
      </div>
    </section>}
  </>;
}

function EvidenceView({ evidence }: { evidence: Evidence }) {
  return <details className="break-all text-sm">
    <summary className="cursor-pointer font-mono">{position(evidence)}</summary>
    {evidence.snippet && <pre className="mt-2 whitespace-pre-wrap break-all text-xs">{evidence.snippet}</pre>}
  </details>;
}

function RunView({ run }: { run: Run }) {
  return <div className="space-y-1 break-words text-sm">
    <p><strong>{run.status.replaceAll("_", " ")}</strong> · {run.actual}</p>
    <p className="muted">Expected behavior · {run.expected}</p>
    {run.reviewed_at && <p className="muted">Criterion mapping reviewed</p>}
  </div>;
}
