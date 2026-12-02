"use client";
import { useEffect, useState } from "react";
type Health = { status: string; version: string; env: string; database: { status: string; dialect: string; pgvector: string; migration: string; error: string | null } };
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
export function Status() {
  const [h, setH] = useState<Health | null>(null); const [err, setErr] = useState<string | null>(null);
  useEffect(() => { const c = new AbortController(); fetch(`${API}/api/health`, { signal: c.signal }).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }).then(setH).catch((e) => { if (e.name !== "AbortError") setErr(e.message); }); return () => c.abort(); }, []);
  if (err) return <p role="alert" className="text-red-400">Backend unreachable at {API} ({err}). Start it with the backend command in README.</p>;
  if (!h) return <p className="muted">Checking backend…</p>;
  const rows: [string, string][] = [["API", h.status], ["Version", h.version], ["Environment", h.env], ["Database", `${h.database.status} (${h.database.dialect})`], ["Migration", h.database.migration], ["pgvector", h.database.pgvector]];
  return <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">{rows.map(([k, v]) => <div key={k} className="glass p-3"><dt className="muted text-xs">{k}</dt><dd className="mono text-sm">{v}</dd></div>)}</dl>;
}
