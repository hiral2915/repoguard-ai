"use client";
import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
export function ThemeToggle() {
  const [dark, setDark] = useState(true);
  useEffect(() => { setDark(document.documentElement.classList.contains("dark")); }, []);
  const toggle = () => { const d = !dark; setDark(d); document.documentElement.classList.toggle("dark", d); try { localStorage.setItem("rg-theme", d ? "dark" : "light"); } catch {} };
  return <button onClick={toggle} aria-label="Toggle theme" className="glass p-2 hover:opacity-80">{dark ? <Sun size={18} /> : <Moon size={18} />}</button>;
}
