import { Activity, Globe, Inbox, ListFilter, Search } from "lucide-react";
import { useEffect, useRef } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { useInbox, type Me } from "@/api/hooks";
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
  const navigate = useNavigate();
  const waiting = useInbox().data?.length ?? 0;
  const command = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" && command.current?.offsetParent) {
        event.preventDefault();
        command.current.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="flex h-screen overflow-hidden">
      <nav aria-label="Main" className="flex w-[68px] shrink-0 flex-col items-center gap-1 border-r border-hairline bg-white py-3">
        <div className="mb-3"><Logo /></div>
        {LINKS.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={({ isActive }) => cn(
            "flex w-[52px] flex-col items-center gap-0.5 rounded-[10px] py-1.5 text-[10px] font-medium text-muted no-underline hover:bg-hover hover:text-navy",
            isActive && "bg-sky-tint text-navy")}>
            <span className="relative inline-flex">
              <Icon size={16} aria-hidden="true" />
              {to === "/inbox" && waiting > 0 && (
                <span className="absolute -top-1 -right-1.5 size-2 rounded-full border-2 border-white bg-sky" aria-hidden="true" />
              )}
            </span>
            {label}{to === "/inbox" && waiting > 0 && <span className="sr-only">, {waiting} waiting</span>}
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
          <form role="search" className="ml-auto hidden w-full max-w-[400px] sm:block" onSubmit={(event) => {
            event.preventDefault();
            const input = event.currentTarget.elements.namedItem("role") as HTMLInputElement;
            if (input.value.trim()) navigate("/", { state: { role: input.value.trim() } });
            input.value = "";
          }}>
          <label className="flex h-9 w-full items-center gap-2 rounded-lg border border-line px-3 text-muted">
            <Search size={14} aria-hidden="true" />
            <input ref={command} name="role" aria-label="Scout a role" aria-keyshortcuts="Control+K Meta+K" placeholder="Scout a role… e.g. “data analyst in Pune, remote”"
                   className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted" />
            <kbd aria-hidden="true" className="hidden font-sans text-[10px] text-muted lg:inline">Ctrl K</kbd>
            </label>
          </form>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto px-4 py-8 sm:px-7">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
