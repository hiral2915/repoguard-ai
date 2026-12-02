import { NAV } from "@/lib/nav";
export function EmptyState({ href }: { href: string }) {
  const n = NAV.find((x) => x.href === href)!; const Icon = n.icon;
  return (<section className="glass p-6"><h1 className="mb-1 text-2xl font-semibold">{n.label}</h1><p className="muted mb-6">{n.blurb}</p>
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-[var(--bd)] py-14 text-center">
      <Icon size={32} className="text-violet-400" /><p className="font-medium">No data yet</p>
      <p className="muted max-w-md text-sm">Nothing is shown here because this feature is not implemented yet. Planned in task {n.arrives}.</p></div></section>);
}
