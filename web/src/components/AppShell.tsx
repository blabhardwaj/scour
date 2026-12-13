import { Activity, Globe, Inbox, ListFilter, Search } from "lucide-react";
import { NavLink, Outlet } from "react-router";
import type { Me } from "@/api/hooks";
import { cn } from "@/lib/cn";
import { Logo } from "./Logo";

const LINKS = [
  { to: "/", label: "Roles", icon: ListFilter, end: true },
  { to: "/inbox", label: "Inbox", icon: Inbox, end: false },
  { to: "/runs", label: "Runs", icon: Activity, end: false },
  { to: "/sources", label: "Sources", icon: Globe, end: false },
];

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("") || "?";
}

export function AppShell({ me, title }: { me: Me; title: string }) {
  return (
    <div className="flex h-screen overflow-hidden">
      <nav aria-label="Main" className="flex w-[68px] shrink-0 flex-col items-center gap-1 border-r border-hairline bg-white py-3">
        <div className="mb-3"><Logo /></div>
        {LINKS.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => cn(
            "flex w-[52px] flex-col items-center gap-0.5 rounded-[10px] py-1.5 text-[10px] font-medium text-muted no-underline hover:bg-hover hover:text-navy",
            isActive && "bg-sky-tint text-navy")}>
            <Icon size={16} aria-hidden="true" />
            {label}
          </NavLink>
        ))}
        <NavLink to="/settings" className="mt-auto flex flex-col items-center gap-0.5 text-[10px] font-medium text-muted no-underline">
          <span className="grid size-8 place-items-center rounded-full bg-navy text-[11px] font-semibold text-white">{initials(me.name)}</span>
          {me.name.split(" ")[0]}
        </NavLink>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-4 border-b border-hairline bg-white px-4 sm:px-7">
          <span className="truncate font-medium">{title}</span>
          <label className="ml-auto hidden h-9 w-full max-w-[400px] items-center gap-2 rounded-lg border border-line px-3 text-muted sm:flex">
            <Search size={14} aria-hidden="true" />
            <input aria-label="Scout a role" placeholder="Scout a role… e.g. “data analyst in Pune, remote”"
                   className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted" />
            <kbd className="num text-[10px]">Ctrl K</kbd>
          </label>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto px-4 py-8 sm:px-7">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
