import { Status } from "@/components/status";
export default function Overview() {
  return (<div className="flex flex-col gap-3"><section className="glass p-6"><h1 className="mb-1 text-2xl font-semibold">Overview</h1>
    <p className="muted mb-4">Backend status (live from /api/health).</p><Status /></section>
    <section className="glass p-6"><h2 className="mb-1 font-semibold">Recent scans</h2><p className="muted text-sm">No scans yet. Repository import arrives in T02.</p></section></div>);
}
