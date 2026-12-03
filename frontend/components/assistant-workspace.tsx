"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { Bot, Download, Settings2, ShieldCheck } from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const panel = "glass min-w-0 space-y-4 p-4 sm:p-6";
const input = "glass min-w-0 w-full px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const action = "glass inline-flex items-center gap-2 px-4 py-2 text-sm font-medium hover:bg-violet-500/10 disabled:opacity-50";
const providerNames: Record<string, string> = { ollama: "Ollama", openai: "OpenAI", gemini: "Gemini", anthropic: "Anthropic" };

type Profile = { provider: string; model: string; input_budget: number; output_budget: number };
type Config = { profile: Profile; providers: { id: string; local: boolean; configured: boolean }[] };
type Snapshot = { id: string; name: string | null; kind: string; snapshot: string; status: string };
type Citation = { id: string; file: string; start_line: number | null; end_line: number | null; snippet: string };
type Answer = {
  id: string; answer: string; status: string; provider: string; model: string; cached: boolean;
  citations: Citation[]; root_causes: string[]; remediation: string[];
  patch: { citation: string; start_line: number; end_line: number; replacement: string } | null;
  approved: boolean; usage: { input_tokens: number | null; output_tokens: number | null };
};
type Scope = { scan_id: string; finding_id: string };

async function read<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : `Request failed (${response.status})`);
  }
  return response.json();
}
function post<T>(path: string, body: unknown) {
  return read<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export function ProviderSettings() {
  const [config, setConfig] = useState<Config>();
  const [profile, setProfile] = useState<Profile>();
  const [models, setModels] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<Config>("/api/assistant/settings", { signal: controller.signal }).then(data => {
      setConfig(data); setProfile(data.profile);
    }).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, []);
  const selected = config?.providers.find(item => item.id === profile?.provider);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!profile) return;
    setBusy(true); setError(""); setMessage("");
    try { await post("/api/assistant/settings", profile); setMessage("Assistant settings saved."); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }

  return <section className={panel}>
    <h2 className="flex items-center gap-2 text-lg font-semibold"><Settings2 size={18} />AI provider</h2>
    {!profile && !error && <p role="status" className="muted">Loading provider settings…</p>}
    {profile && <form className="space-y-4" onSubmit={submit}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1 text-sm">Provider
          <select className={input} value={profile.provider} onChange={event => {
            const provider = event.target.value;
            setProfile({ ...profile, provider, model: provider === "ollama" ? "qwen2.5:0.5b" : "" });
            setMessage("");
          }}>
            {config?.providers.map(item => <option key={item.id} value={item.id}>{providerNames[item.id]}</option>)}
          </select>
        </label>
        <label className="grid gap-1 text-sm">Model identifier
          <input required maxLength={120} className={input} list={selected?.local ? "ollama-models" : undefined}
            value={profile.model} onChange={event => setProfile({ ...profile, model: event.target.value })} />
          <datalist id="ollama-models">{models.map(model => <option key={model} value={model} />)}</datalist>
        </label>
        <label className="grid gap-1 text-sm">Input budget (conservative token estimate)
          <input required min={2200} max={6500} type="number" className={input} value={profile.input_budget}
            onChange={event => setProfile({ ...profile, input_budget: Number(event.target.value) })} />
        </label>
        <label className="grid gap-1 text-sm">Output budget (tokens)
          <input required min={256} max={1400} type="number" className={input} value={profile.output_budget}
            onChange={event => setProfile({ ...profile, output_budget: Number(event.target.value) })} />
        </label>
      </div>
      {selected?.local ? <p className="muted text-sm">Run Ollama on 127.0.0.1:11434 with cloud disabled and install the selected model.</p>
        : <p className="muted text-sm">{selected?.configured ? "Backend credential detected." : `Set REPOGUARD_${profile.provider.toUpperCase()}_API_KEY in the backend environment and restart.`}
          {" "}Cloud requests require consent each time.</p>}
      <div className="flex flex-wrap gap-2">
        <button className={action} disabled={busy}>Save settings</button>
        {selected?.local && <button className={action} type="button" disabled={busy} onClick={async () => {
          setBusy(true); setError(""); setMessage("");
          try {
            const result = await read<{ status: string; models: string[] }>("/api/assistant/local-models");
            setModels(result.models);
            setMessage(result.status === "available" ? `${result.models.length} local models found.` : "Ollama is unavailable on loopback.");
          } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
        }}>Check local models</button>}
      </div>
    </form>}
    {message && <p role="status" className="muted text-sm">{message}</p>}
    {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
  </section>;
}

export function AssistantWorkspace() {
  const [config, setConfig] = useState<Config>();
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [importId, setImportId] = useState("");
  const [scope, setScope] = useState<Scope>();
  const [question, setQuestion] = useState("");
  const [consent, setConsent] = useState(false);
  const [answer, setAnswer] = useState<Answer>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.all([read<Config>("/api/assistant/settings", options), read<Snapshot[]>("/api/repositories/imports", options)])
      .then(([settings, history]) => {
        if (controller.signal.aborted) return;
        const completed = history.filter(item => item.status === "completed");
        const params = new URLSearchParams(window.location.search);
        const selected = completed.find(item => item.id === params.get("import"));
        setConfig(settings); setSnapshots(completed); setImportId(selected?.id ?? completed[0]?.id ?? "");
        const scan = params.get("scan"), finding = params.get("finding");
        if (selected && scan && finding) {
          setScope({ scan_id: scan, finding_id: finding });
          setQuestion("Explain this finding, identify likely root causes, and prioritize remediation. Suggest a small patch if supported.");
        }
      }).catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);

  const cloud = config && config.profile.provider !== "ollama";

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(""); setAnswer(undefined);
    try { setAnswer(await post<Answer>("/api/assistant/ask", {
      import_id: importId, question: question.trim(), external_consent: consent, ...scope,
    })); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); setConsent(false); }
  }

  return <div className="space-y-5">
    <section className={panel}>
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Bot size={18} />Ask about a snapshot</h2>
      {config && <p className="muted text-sm">{providerNames[config.profile.provider]} · {config.profile.model}
        {" · "}<Link href="/settings" className="underline">Provider settings</Link></p>}
      {loading && <p role="status" className="muted">Loading snapshots…</p>}
      {!loading && !snapshots.length && !error && <p>Import a repository and index its snapshot in <Link className="underline" href="/analysis">Analysis</Link>.</p>}
      {!!snapshots.length && <form className="space-y-3" onSubmit={submit}>
        <label className="grid gap-1 text-sm">Repository snapshot
          <select className={input} disabled={busy} value={importId} onChange={event => {
            setImportId(event.target.value); setScope(undefined); setAnswer(undefined); setConsent(false);
          }}>
            {snapshots.map(item => <option key={item.id} value={item.id}>{item.name || item.kind} · {item.snapshot.slice(0, 12)}</option>)}
          </select>
        </label>
        {scope && <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Reviewing the selected deterministic finding.</span>
          <button type="button" className={action} disabled={busy} onClick={() => { setScope(undefined); setAnswer(undefined); }}>Clear finding</button>
        </div>}
        <label className="grid gap-1 text-sm">Question
          <textarea className={input} maxLength={1000} minLength={3} required rows={4} value={question} disabled={busy}
            placeholder="Ask about an indexed symbol, file, or finding…" onChange={event => setQuestion(event.target.value)} />
        </label>
        {cloud && <label className="flex items-start gap-2 text-sm">
          <input className="mt-1" type="checkbox" checked={consent} disabled={busy} onChange={event => setConsent(event.target.checked)} />
          Send my question and the selected snapshot’s redacted evidence to {providerNames[config.profile.provider]} for this request.
        </label>}
        <button className={action} disabled={busy || !importId || !!cloud && !consent}>{busy ? "Generating…" : "Ask assistant"}</button>
      </form>}
      {error && <p role="alert" className="text-red-700 dark:text-red-300">{error}</p>}
    </section>
    {answer && <section className={panel}>
      <h2 className="text-lg font-semibold">AI review</h2>
      <p className="muted text-sm">
        Unverified AI output · {answer.status.replaceAll("_", " ")} · {answer.provider}/{answer.model}
        {answer.cached ? " · Cached response" : ""}
      </p>
      <p className="whitespace-pre-wrap">{answer.answer}</p>
      {[[ "Possible root causes", answer.root_causes ], [ "Prioritized remediation", answer.remediation ]].map(([title, values]) =>
        (values as string[]).length > 0 && <section key={String(title)}>
          <h3 className="font-semibold">{title}</h3><ol className="ml-5 list-decimal">{(values as string[]).map((text, i) => <li key={i}>{text}</li>)}</ol>
        </section>)}
      {!!answer.citations.length && <div className="space-y-2">
        <h3 className="font-semibold">Citations</h3>
        {answer.citations.map(ref => <details key={ref.id} className="glass p-3 text-sm">
          <summary className="cursor-pointer">{ref.id} · {ref.file}{ref.start_line === null
            ? " · Line unavailable" : `:${ref.start_line}–${ref.end_line}`}</summary>
          <pre className="mt-2 whitespace-pre-wrap break-all text-xs">{ref.snippet}</pre>
        </details>)}
      </div>}
      {answer.patch && <section className="glass space-y-3 p-3">
        <h3 className="font-semibold">Suggested replacement</h3>
        <p className="muted text-sm">{answer.patch.citation} · Lines {answer.patch.start_line}–{answer.patch.end_line}. Approval enables download for manual review.</p>
        <pre className="whitespace-pre-wrap break-all text-xs">{answer.patch.replacement}</pre>
        {answer.approved ? <a className={action} href={`${API}/api/assistant/responses/${answer.id}/patch?import_id=${importId}`}><Download size={16} />Download patch</a>
          : <button className={action} disabled={busy} onClick={async () => {
            setBusy(true); setError("");
            try {
              await post(`/api/assistant/responses/${answer.id}/approve`, { import_id: importId, approve: true });
              setAnswer({ ...answer, approved: true });
            } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
          }}><ShieldCheck size={16} />Approve patch download</button>}
      </section>}
      <p className="muted text-xs">Provider tokens · input {answer.usage.input_tokens ?? "unreported"} · output {answer.usage.output_tokens ?? "unreported"}</p>
    </section>}
  </div>;
}
