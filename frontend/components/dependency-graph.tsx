"use client";

import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo, useState } from "react";

export type Dependency = { source: string; target: string | null; dependency: string; kind: string; confidence: string; line: number };
export type Module = { id: string; module: string; language: string; fan_in: number; fan_out: number; status: string };
export type Graph = { nodes: Module[]; edges: Dependency[]; cycles: { members: string[]; path: string[] }[]; limited: boolean };

const field = "glass min-w-0 max-w-full px-3 py-2 text-sm [&>option]:bg-[var(--bg1)]";
const colors = { internal: "#818cf8", external: "#0891b2", unresolved: "#d97706", cycle: "#e11d48" };
const DISPLAY_LIMIT = 120;

function placeNodes(nodes: Node[], edges: Edge[], cycles: Map<string, number>) {
  const group = (id: string) => cycles.has(id) ? `cycle:${cycles.get(id)}` : id;
  const incoming = new Map(nodes.map(node => [group(node.id), 0]));
  const outgoing = new Map<string, Set<string>>();
  const depth = new Map<string, number>();
  for (const edge of edges) {
    const from = group(edge.source), to = group(edge.target);
    const next = outgoing.get(from) ?? new Set<string>();
    if (from === to || next.has(to)) continue;
    next.add(to);
    outgoing.set(from, next);
    incoming.set(to, (incoming.get(to) ?? 0) + 1);
  }
  const ready = [...incoming].filter(([, count]) => count === 0).map(([id]) => id);
  for (let i = 0; i < ready.length; i++) {
    for (const target of outgoing.get(ready[i]) ?? []) {
      depth.set(target, Math.max(depth.get(target) ?? 0, (depth.get(ready[i]) ?? 0) + 1));
      const count = (incoming.get(target) ?? 0) - 1;
      incoming.set(target, count);
      if (!count) ready.push(target);
    }
  }
  const rows = new Map<number, number>();
  const connected = new Set(edges.flatMap(edge => [edge.source, edge.target]));
  const isolated = [];
  for (const node of nodes) {
    if (!connected.has(node.id)) {
      isolated.push(node);
      continue;
    }
    const column = Math.min(depth.get(group(node.id)) ?? 0, 7);
    const row = rows.get(column) ?? 0;
    rows.set(column, row + 1);
    node.position = { x: column * 285, y: row * 88 };
  }
  const bottom = Math.max(0, ...rows.values()) * 88;
  isolated.forEach((node, i) => { node.position = { x: (i % 5) * 285, y: bottom + Math.floor(i / 5) * 88 }; });
}

export function DependencyGraph({ graph, selected, onSelect }: { graph: Graph; selected: string; onSelect: (path: string) => void }) {
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");

  const display = useMemo(() => {
    const term = query.toLowerCase().trim();
    const names = new Map(graph.nodes.map(node => [node.id, node.module.toLowerCase()]));
    const cycleGroup = new Map(graph.cycles.flatMap((cycle, i) => cycle.members.map(path => [path, i] as const)));
    const edgeKind = (edge: Dependency) => edge.target && cycleGroup.has(edge.source) &&
      cycleGroup.get(edge.source) === cycleGroup.get(edge.target) ? "cycle" : edge.kind;
    const edges = graph.edges.filter(edge => filter === "all" || edgeKind(edge) === filter || filter === "internal" && edge.kind === "internal");
    const matches = (value: string) => value.toLowerCase().includes(term) || names.get(value)?.includes(term);
    const matched = edges.filter(edge => !term || [edge.source, edge.target || edge.dependency].some(matches));
    const related = new Set(matched.flatMap(edge => [edge.source, edge.target].filter(Boolean)));
    const modules = graph.nodes.filter(node => related.has(node.id) || (filter === "all" &&
      (!term || matches(node.id)))).sort((a, b) => Number(related.has(b.id)) - Number(related.has(a.id)));
    const fileLimit = matched.some(edge => !edge.target) ? DISPLAY_LIMIT - 30 : DISPLAY_LIMIT;
    const nodes: Node[] = [];
    const graphLabel = (value: string) => <span title={value} className="block truncate">{value}</span>;
    for (const node of modules.slice(0, fileLimit)) {
      nodes.push({ id: node.id, data: { label: graphLabel(node.id) }, position: { x: 0, y: 0 },
        sourcePosition: Position.Right, targetPosition: Position.Left,
        style: { width: 205, padding: 9, fontSize: 12, overflowWrap: "anywhere", textAlign: "left",
          background: "var(--bg1)", color: "var(--fg)", borderColor: cycleGroup.has(node.id) ? colors.cycle : "var(--bd)" },
        selected: node.id === selected });
    }
    const shown = new Set(nodes.map(node => node.id));
    const links: Edge[] = [];
    for (const edge of matched) {
      if (!shown.has(edge.source)) continue;
      const kind = edgeKind(edge) as keyof typeof colors;
      const target = edge.target || `${edge.kind}:${edge.dependency}`;
      if (!edge.target && !shown.has(target) && nodes.length < DISPLAY_LIMIT) {
        nodes.push({ id: target, data: { label: graphLabel(edge.dependency) }, position: { x: 0, y: 0 },
          sourcePosition: Position.Right, targetPosition: Position.Left,
          style: { width: 205, padding: 9, fontSize: 12, overflowWrap: "anywhere", textAlign: "left",
            color: "var(--fg)", background: "var(--bg1)", borderColor: colors[kind] } });
        shown.add(target);
      }
      if (shown.has(target)) {
        links.push({ id: `${edge.source}:${target}:${edge.dependency}`, source: edge.source, target,
          markerEnd: { type: MarkerType.ArrowClosed, color: colors[kind], width: 19, height: 19 },
          ariaLabel: `${edge.source} imports ${edge.target || edge.dependency}`,
          style: { stroke: colors[kind], strokeWidth: kind === "cycle" ? 2.7 : 1.4,
            strokeDasharray: ["resolved", "standard library"].includes(edge.confidence) ? undefined : "5 4" } });
      }
      if (links.length >= 450) break;
    }
    placeNodes(nodes, links, cycleGroup);
    return { nodes, links, limited: modules.length > fileLimit, matches: matched.length };
  }, [graph, filter, query, selected]);

  const detail = graph.nodes.find(node => node.id === selected);
  const focused = graph.edges.filter(edge => edge.source === selected || edge.target === selected);
  return <section className="glass min-w-0 space-y-4 p-4 sm:p-6">
    <h2 className="text-lg font-semibold">Dependency graph</h2>
    <div className="grid gap-2 sm:grid-cols-2">
      <label className="grid min-w-0 gap-1 text-sm">Graph search
        <input className={field} type="search" placeholder="File or dependency" value={query}
          onChange={event => setQuery(event.target.value)} />
      </label>
      <label className="grid min-w-0 gap-1 text-sm">Show relationships
        <select className={field} value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">All relationships</option><option value="internal">Internal</option>
          <option value="external">External</option><option value="unresolved">Unresolved</option>
          <option value="cycle">Cycles</option>
        </select>
      </label>
    </div>
    <p className="muted text-xs">
      Arrows point from importer to dependency. Violet internal · Cyan external · Amber unresolved · Red cycle · Dashed inferred or unresolved
    </p>
    <p className="muted text-xs">{display.nodes.length} visible nodes · {display.links.length} / {display.matches} matching relationships
      {display.limited ? " · Narrow your search to view additional files." : ""}</p>
    {display.nodes.length ? <div className="h-[26rem] min-w-0 overflow-hidden rounded-xl border border-[var(--bd)] bg-[var(--bg1)] sm:h-[34rem]">
      <ReactFlow key={filter + ":" + query} nodes={display.nodes} edges={display.links}
        nodesConnectable={false} nodesDraggable={false} fitView fitViewOptions={{ padding: 0.2, maxZoom: 1 }}
        minZoom={0.08} maxZoom={2.5} zoomOnScroll={false}
        onNodeClick={(_, node) => { if (graph.nodes.some(item => item.id === node.id)) onSelect(node.id); }}>
        <Background /><Controls showInteractive={false} />
      </ReactFlow>
    </div> : <p className="muted text-sm">No graph nodes match.</p>}
    {detail && <div className="glass min-w-0 space-y-2 p-3 text-sm">
      <h3 className="font-semibold">{detail.id}</h3>
      {detail.module !== detail.id && <p className="muted">{detail.module}</p>}
      <p>{detail.language} · Fan-in {detail.fan_in} · Fan-out {detail.fan_out}
        {detail.status === "NOT_SUPPORTED" ? " · Dependency resolution not supported" : ""}</p>
      {focused.slice(0, 25).map(edge => <p className="muted" key={`${edge.source}:${edge.target}:${edge.dependency}`}>
        {edge.source}:{edge.line} → {edge.target || edge.dependency} · {edge.confidence}
      </p>)}
      {focused.length > 25 && <p className="muted">Showing 25 of {focused.length} relationships.</p>}
    </div>}
    {!!graph.cycles.length && <details className="glass p-3 text-sm">
      <summary className="cursor-pointer font-semibold">Circular dependencies ({graph.cycles.length})</summary>
      <ul className="mt-2 space-y-2">{graph.cycles.slice(0, 50).map(cycle => <li key={cycle.members.join(":")}>{cycle.path.join(" → ")}</li>)}</ul>
    </details>}
  </section>;
}
