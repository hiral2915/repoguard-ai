import { LayoutDashboard, FolderGit2, ScanSearch, ShieldCheck, Gauge, Network, ListChecks, FlaskConical, FileText, Microscope, Bot, Settings, type LucideIcon } from "lucide-react";
export type NavItem = { href: string; label: string; icon: LucideIcon; blurb: string };
export const NAV: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, blurb: "System status and repository links." },
  { href: "/repositories", label: "Repositories", icon: FolderGit2, blurb: "Import local folders, ZIPs or GitHub repositories." },
  { href: "/analysis", label: "Analysis", icon: ScanSearch, blurb: "Scan progress, file tree and language inventory." },
  { href: "/security", label: "Security", icon: ShieldCheck, blurb: "SAST, secrets and dependency findings." },
  { href: "/quality", label: "Quality", icon: Gauge, blurb: "Complexity, smells and documentation gaps." },
  { href: "/architecture", label: "Architecture", icon: Network, blurb: "Dependency graph, cycles and impact." },
  { href: "/requirements", label: "Requirements", icon: ListChecks, blurb: "Approved requirements and traceability." },
  { href: "/testing", label: "Testing", icon: FlaskConical, blurb: "Generated tests and isolated execution." },
  { href: "/reports", label: "Reports", icon: FileText, blurb: "Consolidated findings and exports." },
  { href: "/research", label: "Research", icon: Microscope, blurb: "Metrics and group comparison." },
  { href: "/assistant", label: "AI Assistant", icon: Bot, blurb: "Repository-scoped questions with citations." },
  { href: "/settings", label: "Settings", icon: Settings, blurb: "Providers, thresholds and consent." },
];
