import { LayoutDashboard, FolderGit2, ScanSearch, ShieldCheck, Gauge, Network, ListChecks, FlaskConical, FileText, Microscope, Bot, Settings, type LucideIcon } from "lucide-react";
export type NavItem = { href: string; label: string; icon: LucideIcon; blurb: string; arrives: string };
export const NAV: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, blurb: "System status and recent scans.", arrives: "T01" },
  { href: "/repositories", label: "Repositories", icon: FolderGit2, blurb: "Import local folders, ZIPs or GitHub repositories.", arrives: "T02" },
  { href: "/analysis", label: "Analysis", icon: ScanSearch, blurb: "Scan progress, file tree and language inventory.", arrives: "T02" },
  { href: "/security", label: "Security", icon: ShieldCheck, blurb: "SAST, secrets and dependency findings.", arrives: "T03" },
  { href: "/quality", label: "Quality", icon: Gauge, blurb: "Complexity, smells and documentation gaps.", arrives: "T03" },
  { href: "/architecture", label: "Architecture", icon: Network, blurb: "Dependency graph, cycles and impact.", arrives: "T04" },
  { href: "/requirements", label: "Requirements", icon: ListChecks, blurb: "Approved requirements and traceability.", arrives: "T06" },
  { href: "/testing", label: "Testing", icon: FlaskConical, blurb: "Generated tests and isolated execution.", arrives: "T06" },
  { href: "/reports", label: "Reports", icon: FileText, blurb: "Consolidated findings and exports.", arrives: "T03" },
  { href: "/research", label: "Research", icon: Microscope, blurb: "Metrics and group comparison.", arrives: "T07" },
  { href: "/assistant", label: "AI Assistant", icon: Bot, blurb: "Repository-scoped questions with citations.", arrives: "T05" },
  { href: "/settings", label: "Settings", icon: Settings, blurb: "Providers, thresholds and consent.", arrives: "T05" },
];
