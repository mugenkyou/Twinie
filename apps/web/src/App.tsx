import { useEffect, useState } from "react";
import { api } from "./api/client";
import { Discovery } from "./pages/Discovery";
import { Graph } from "./pages/Graph";
import { History } from "./pages/History";
import { Intervention } from "./pages/Intervention";
import { Investigate } from "./pages/Investigate";
import { Experiments } from "./pages/Experiments";
import { Context } from "./pages/Context";
import { Memory } from "./pages/Memory";
import { Overview } from "./pages/Overview";
import { Results } from "./pages/Results";
import { Telemetry } from "./pages/Telemetry";
import { Welcome } from "./pages/Welcome";
import { Toasts } from "./components/ui";
import { CopilotDock } from "./components/InvestigationCopilot";
import { SessionProvider, useSession, type Page } from "./state";

const I = (d: string) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden focusable="false"><path d={d} /></svg>;
const ICON: Record<Exclude<Page, "welcome">, string> = {
  overview: "M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z",
  investigate: "M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-5-5",
  telemetry: "M3 12h4l3-8 4 16 3-8h4",
  discovery: "M12 3v4M12 17v4M3 12h4M17 12h4M12 9a3 3 0 100 6 3 3 0 000-6z",
  graph: "M6 6a2 2 0 100 .01M18 6a2 2 0 100 .01M12 18a2 2 0 100 .01M7.5 7.5l3.5 9M16.5 7.5L13 16.5M8 6h8",
  intervention: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4",
  results: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  history: "M3 12a9 9 0 109-9 9 9 0 00-7 3.4M3 4v4h4M12 7v5l3 2",
  memory: "M5 5h14v14H5zM9 9h6M9 13h6",
  context: "M4 5h16M4 12h16M4 19h10M18 17v4M16 19h4",
  experiments: "M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3M8 15h8",
};
const NAV: { page: Exclude<Page, "welcome">; label: string; group?: string }[] = [
  { page: "overview", label: "Overview", group: "Workspace" },
  { page: "investigate", label: "Investigate" },
  { page: "telemetry", label: "Telemetry", group: "Analysis" },
  { page: "context", label: "Data context" },
  { page: "discovery", label: "Discovery" },
  { page: "graph", label: "Causal graph" },
  { page: "intervention", label: "Intervention" },
  { page: "results", label: "Results" },
  { page: "history", label: "History", group: "Records" },
  { page: "memory", label: "Causal memory" },
  { page: "experiments", label: "Replay lab" },
];

function Shell() {
  const { s, page, go, addDataset } = useSession();
  const [openId, setOpenId] = useState<string | null>(null);
  const [navOpen, setNavOpen] = useState(false);
  // The API keeps registered datasets across a browser refresh; list them again without selecting one.
  useEffect(() => {
    let alive = true;
    api.datasets().then((l) => { if (alive) l.forEach((d) => addDataset(d, false)); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    if (!navOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setNavOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);
  const navigate = (p: Exclude<Page, "welcome">) => {
    setOpenId(null);
    setNavOpen(false);
    go(p);
  };
  const openInvestigation = (id: string | null) => { setOpenId(id); setNavOpen(false); go("history"); };
  if (page === "welcome") return <Welcome />;
  const currentLabel = NAV.find((n) => n.page === page)?.label ?? "Twinie";
  return (
    <div className="shell">
      <header className="mobile-bar">
        <button type="button" className="btn small" aria-expanded={navOpen} aria-controls="portal-nav"
                aria-label="Toggle navigation" onClick={() => setNavOpen((o) => !o)}>
          ☰ Menu
        </button>
        <div className="mobile-brand">
          <img className="brand-mark" src="/logo.png" alt="" width={26} height={26} />
          <span>Twinie</span>
          <span className="muted">· {currentLabel}</span>
        </div>
      </header>
      {navOpen && <div className="mobile-backdrop" aria-hidden onClick={() => setNavOpen(false)} />}
      <nav id="portal-nav" className={`sidebar${navOpen ? " open" : ""}`} aria-label="Main">
        <div className="brand">
          <img className="brand-mark" src="/logo.png" alt="" width={34} height={34} />
          <div>Twinie<small>causal intelligence</small></div>
        </div>
        {NAV.map((n) => (
          <div key={n.page} style={{ display: "contents" }}>
            {n.group && <div className="nav-group" aria-hidden>{n.group}</div>}
            <button className="nav-btn" aria-current={page === n.page ? "page" : undefined}
                    onClick={() => navigate(n.page)}>
              {I(ICON[n.page])}{n.label}
            </button>
          </div>
        ))}
        <div className="sidebar-foot">
          {s.dataset ? <><span className="ds">{s.dataset.label}</span><code>{s.dataset.dataset_id}</code>{s.dataset.synthetic ? " · synthetic" : ""}</> : "No dataset loaded"}
          <br /><span className="proto">Research prototype</span>
          <div className="muted" style={{ marginTop: 6 }}>Synthetic validation only</div>
        </div>
      </nav>
      <main>
        {page === "overview" && <Overview onOpenInvestigation={openInvestigation} />}
        {page === "investigate" && <Investigate onOpenInvestigation={openInvestigation} />}
        {page === "experiments" && <Experiments />}
        {page === "telemetry" && <Telemetry />}
        {page === "context" && <Context />}
        {page === "discovery" && <Discovery />}
        {page === "graph" && <Graph />}
        {page === "intervention" && <Intervention />}
        {page === "results" && <Results onOpenInvestigation={openInvestigation} />}
        {page === "history" && <History openId={openId} onOpen={setOpenId} />}
        {page === "memory" && <Memory onOpenInvestigation={openInvestigation} />}
      </main>
      <CopilotDock openInvestigationId={openId} />
      <Toasts />
    </div>
  );
}

export default function App() {
  return <SessionProvider syncUrl><Shell /></SessionProvider>;
}
