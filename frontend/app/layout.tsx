import "./globals.css";
import type { Metadata } from "next";
import { Shell } from "@/components/shell";
export const metadata: Metadata = { title: "RepoGuard AI", description: "Software engineering assurance for AI-assisted development" };
const init = `try{var t=localStorage.getItem("rg-theme");if(t!=="light")document.documentElement.classList.add("dark")}catch(e){document.documentElement.classList.add("dark")}`;
export default function RootLayout({ children }: { children: React.ReactNode }) {
  // Browser extensions can attach attributes to the document body before hydration.
  return (<html lang="en" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: init }} /></head><body suppressHydrationWarning><Shell>{children}</Shell></body></html>);
}
