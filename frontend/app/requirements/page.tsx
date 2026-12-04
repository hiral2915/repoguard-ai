import { VerificationPanel } from "@/components/verification-panel";

export default function Page() {
  return <div className="repository-layout space-y-5">
    <h1 className="text-3xl font-semibold tracking-tight">Requirements</h1>
    <VerificationPanel mode="requirements" />
  </div>;
}
