import { ContextPanel } from "@/components/context-panel";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Architecture</h1>
    <ContextPanel mode="architecture" />
  </div>;
}
