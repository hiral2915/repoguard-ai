import { Status } from "@/components/status";
import Link from "next/link";
export default function Overview() {
  return (<div className="flex flex-col gap-3"><section className="glass p-6"><h1 className="mb-1 text-2xl font-semibold">Overview</h1>
    <p className="muted mb-4">Backend status (live from /api/health).</p><Status /></section>
    <section className="glass flex flex-wrap gap-3 p-6">
      <Link href="/repositories" className="glass px-4 py-2 text-sm hover:bg-violet-500/10">Repository history</Link>
      <Link href="/analysis" className="glass px-4 py-2 text-sm hover:bg-violet-500/10">Open analysis</Link>
    </section></div>);
}
