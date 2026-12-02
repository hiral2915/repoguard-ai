import { Suspense } from "react";
import { RepositoryWorkspace } from "@/components/repository-workspace";

export default function Analysis() {
  return <Suspense fallback={<p className="glass p-5" role="status">Loading analysis…</p>}>
    <RepositoryWorkspace view="analysis" />
  </Suspense>;
}
