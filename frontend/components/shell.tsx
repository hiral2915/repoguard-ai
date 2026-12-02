"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Menu, ShieldHalf, X } from "lucide-react";
import { NAV } from "@/lib/nav";
import { ThemeToggle } from "./theme";
export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname(); const [open, setOpen] = useState(false);
  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-1">
      {NAV.map(({ href, label, icon: Icon }) => { const on = href === "/" ? path === "/" : path.startsWith(href); return (
        <Link key={href} href={href} onClick={() => setOpen(false)} aria-current={on ? "page" : undefined}
          className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${on ? "bg-violet-500/25 text-violet-700 dark:text-violet-200 border border-violet-400/40" : "muted hover:bg-white/10 border border-transparent"}`}>
          <Icon size={18} />{label}</Link>); })}
    </nav>);
  return (
    <div className="flex min-h-screen">
      <aside className="glass m-3 hidden w-60 shrink-0 flex-col gap-6 p-4 md:flex">
        <div className="flex items-center gap-2 font-semibold"><ShieldHalf className="text-cyan-400" />RepoGuard AI</div>{nav}</aside>
      {open && <div className="fixed inset-0 z-40 bg-black/50 md:hidden" onClick={() => setOpen(false)}>
        <aside className="glass m-3 w-64 p-4" style={{ background: "var(--bg2)" }} onClick={(e) => e.stopPropagation()}>{nav}</aside></div>}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="glass m-3 mb-0 flex items-center justify-between px-4 py-2">
          <button className="md:hidden" aria-label="Menu" onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</button>
          <span className="muted text-sm">Verification layer for AI-assisted development</span><ThemeToggle /></header>
        <main className="min-w-0 flex-1 p-3">{children}</main>
      </div>
    </div>);
}
