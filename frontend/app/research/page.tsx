import { DefectRiskResearch } from "@/components/defect-risk-panel";
import { ResearchWorkspace } from "@/components/research-workspace";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Research</h1>
    <ResearchWorkspace />
    <DefectRiskResearch />
  </div>;
}
