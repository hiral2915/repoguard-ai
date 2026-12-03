import { ScanPanel } from "@/components/scan-panel";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Security</h1>
    <ScanPanel mode="security" />
  </div>;
}
