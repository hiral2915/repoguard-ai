import { ProviderSettings } from "@/components/assistant-workspace";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Settings</h1>
    <ProviderSettings />
  </div>;
}
