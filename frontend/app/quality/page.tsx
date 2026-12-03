import { ScanPanel } from "@/components/scan-panel";
import { ContextPanel } from "@/components/context-panel";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Quality</h1>
    <ScanPanel mode="quality" />
    <ContextPanel mode="quality" />
  </div>;
}
