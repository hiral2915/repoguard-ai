import { Suspense } from "react";
import { RepositoryWorkspace } from "@/components/repository-workspace";

export default function Repositories() {
  return <Suspense fallback={<p className="glass p-5" role="status">Loading repositories…</p>}>
    <RepositoryWorkspace view="repositories" />
  </Suspense>;
}
