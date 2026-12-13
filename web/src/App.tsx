import { Navigate, Route, Routes, useLocation } from "react-router";
import { useMe } from "@/api/hooks";
import { AppShell } from "@/components/AppShell";
import { Compare } from "@/pages/Compare";
import { Inbox } from "@/pages/Inbox";
import { Overview } from "@/pages/Overview";
import { Placeholder } from "@/pages/Placeholder";
import { Runs } from "@/pages/Runs";
import { RunTrace } from "@/pages/RunTrace";
import { Scout } from "@/pages/Scout";
import { Settings } from "@/pages/Settings";
import { SignIn } from "@/pages/SignIn";
import { Sources } from "@/pages/Sources";

const TITLES: Record<string, string> = { "/": "Roles", "/inbox": "Inbox", "/runs": "Runs", "/sources": "Sources",
  "/settings": "Settings", "/compare": "Runs" };

function Protected() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <p className="p-8 text-muted">Loading…</p>;
  if (!me.data) return <Navigate to="/sign-in" replace />;
  return <AppShell me={me.data} title={TITLES[location.pathname] ?? (location.pathname.startsWith("/scouts/") ? "Roles" : location.pathname.startsWith("/runs/") ? "Runs" : "scour.")} />;
}

export function App() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignIn />} />
      <Route element={<Protected />}>
        <Route index element={<Overview />} />
        <Route path="inbox" element={<Inbox />} />
        <Route path="runs" element={<Runs />} />
        <Route path="compare" element={<Compare />} />
        <Route path="sources" element={<Sources />} />
        <Route path="scouts/:id" element={<Scout />} />
        <Route path="runs/:id" element={<RunTrace />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Placeholder title="Page not found" />} />
      </Route>
    </Routes>
  );
}
