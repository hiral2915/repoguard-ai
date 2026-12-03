import { AssistantWorkspace } from "@/components/assistant-workspace";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">AI Assistant</h1>
    <AssistantWorkspace />
  </div>;
}
