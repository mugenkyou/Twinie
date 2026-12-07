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
import { Results } from "./pages/Results";
import { Telemetry } from "./pages/Telemetry";
import { Setup, Start, Timeline } from "./pages/Flow";
import { Guided } from "./pages/Guided";
import { Drift, EngineStatus, Hypotheses, InvestigationOverview } from "./pages/Workspace";
import { Toasts } from "./components/ui";
import { CopilotDock, InvestigationCopilotPanel } from "./components/InvestigationCopilot";
import { SessionProvider, useSession, type Page } from "./state";

const I = (d: string) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden focusable="false"><path d={d} /></svg>;

// One sidebar entry per demo screen; entries with several pages show them as tabs.
const NAV: { label: string; group?: string; icon: string; tabs: [Page, string][] }[] = [
  { label: "Overview", group: "Workspace", icon: "M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z", tabs: [["overview", "Overview"]] },
  { label: "Execution Timeline", icon: "M4 6h4v4H4zM16 6h4v4h-4zM10 14h4v4h-4zM8 8h8M6 10v6h4M18 10v6h-4", tabs: [["execution", "Timeline"]] },
  { label: "Investigation Copilot", icon: "M21 11.5a8.4 8.4 0 01-8.5 8.5 8.4 8.4 0 01-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 01-.9-3.8A8.5 8.5 0 0112.5 3a8.5 8.5 0 018.5 8.5z", tabs: [["copilot", "Copilot"]] },
  { label: "Investigation Setup", icon: "M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8", tabs: [["configure", "Guided investigation"], ["manual", "Manual setup"]] },
  { label: "Data Context", group: "Causal Investigation", icon: "M4 5h16M4 12h16M4 19h10M18 17v4M16 19h4", tabs: [["telemetry", "Telemetry & windows"], ["context", "Specification & events"]] },
  { label: "Causal Discovery", icon: "M6 6a2 2 0 100 .01M18 6a2 2 0 100 .01M12 18a2 2 0 100 .01M7.5 7.5l3.5 9M16.5 7.5L13 16.5M8 6h8", tabs: [["graph", "Causal graph"], ["discovery", "Method & rerun"]] },
  { label: "Hypothesis Analysis", icon: "M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3M8 15h8", tabs: [["hypotheses", "Hypotheses"]] },
  { label: "Intervention & Drift", icon: "M3 12h4l3-8 4 16 3-8h4", tabs: [["intervention", "Intervention"], ["results", "Results"], ["drift", "Drift"]] },
  { label: "Memory & Report", group: "Records", icon: "M5 5h14v14H5zM9 9h6M9 13h6M9 17h4", tabs: [["history", "Reports"], ["memory", "Causal memory"]] },
  { label: "Settings", group: "Configuration", icon: "M12 15a3 3 0 100-6 3 3 0 000 6zM4 12h2M18 12h2M12 4v2M12 18v2", tabs: [["settings", "Engine"], ["experiments", "Replay lab"], ["investigate", "One-question run"]] },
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
  const navigate = (p: Page) => {
    // Memory & Report opens on the current investigation; "All investigations" can still clear it.
    setOpenId(p === "history" ? s.activeInvestigationId ?? null : null);
    setNavOpen(false);
    go(p);
  };
  const openInvestigation = (id: string | null) => { setOpenId(id); setNavOpen(false); go("history"); };
  if (page === "welcome") return <><Start /><Toasts /></>;
  const current = NAV.find((n) => n.tabs.some(([p]) => p === page));
  return (
    <div className="shell">
      <header className="mobile-bar no-print">
        <button type="button" className="btn small" aria-expanded={navOpen} aria-controls="portal-nav"
                aria-label="Toggle navigation" onClick={() => setNavOpen((o) => !o)}>
          ☰ Menu
        </button>
        <div className="mobile-brand">
          <img className="brand-mark" src="/logo.png" alt="" width={26} height={26} />
          <span>Twinie</span>
          <span className="muted">· {current?.label ?? "Twinie"}</span>
        </div>
      </header>
      {navOpen && <div className="mobile-backdrop no-print" aria-hidden onClick={() => setNavOpen(false)} />}
      <nav id="portal-nav" className={`sidebar no-print${navOpen ? " open" : ""}`} aria-label="Main">
        <div className="brand">
          <img className="brand-mark" src="/logo.png" alt="" width={34} height={34} />
          <div>Twinie<small>Agentic Causal Investigation</small></div>
        </div>
        <button type="button" className="nav-btn" onClick={() => navigate("welcome")}>{I("M15 18l-6-6 6-6")}Upload Dataset</button>
        {NAV.map((n) => (
          <div key={n.label} style={{ display: "contents" }}>
            {n.group && <div className="nav-group" aria-hidden>{n.group}</div>}
            <button type="button" className="nav-btn" aria-current={current === n ? "page" : undefined}
                    onClick={() => navigate(n.tabs[0][0])}>
              {I(n.icon)}{n.label}
            </button>
          </div>
        ))}
        <div className="sidebar-foot">
          {s.dataset ? <><span className="ds">{s.dataset.label}</span><code>{s.dataset.dataset_id}</code>
            <div className="muted">{s.dataset.row_count.toLocaleString()} observations{s.dataset.synthetic ? " · synthetic" : ""}</div></> : "No dataset loaded"}
          <br /><span className="proto">Research prototype</span>
        </div>
      </nav>
      <main>
        {current && current.tabs.length > 1 && (
          <div className="tabs no-print" role="tablist" aria-label={current.label}>
            {current.tabs.map(([p, label]) => (
              <button key={p} type="button" role="tab" aria-selected={page === p} className={`tab-btn${page === p ? " active" : ""}`}
                      onClick={() => navigate(p)}>{label}</button>
            ))}
          </div>
        )}
        {page === "overview" && <InvestigationOverview />}
        {page === "execution" && <Timeline />}
        {page === "copilot" && <InvestigationCopilotPanel datasetId={s.dataset?.dataset_id ?? null} runId={s.activeRunId ?? null}
                                                          investigationId={openId ?? s.activeInvestigationId ?? null} />}
        {page === "configure" && <Guided />}
        {page === "manual" && <Setup />}
        {page === "hypotheses" && <Hypotheses />}
        {page === "drift" && <Drift />}
        {page === "settings" && <EngineStatus />}
        {page === "investigate" && <Investigate onOpenInvestigation={openInvestigation} />}
        {page === "experiments" && <Experiments />}
        {page === "telemetry" && <Telemetry />}
        {page === "context" && <Context />}
        {page === "discovery" && <Discovery />}
        {page === "graph" && <Graph />}
        {page === "intervention" && <Intervention />}
        {page === "results" && <Results onOpenInvestigation={openInvestigation} />}
        {page === "history" && <>
          <div className="row no-print"><button type="button" className="btn" onClick={() => window.print()}>Print report</button></div>
          <History openId={openId} onOpen={setOpenId} />
        </>}
        {page === "memory" && <Memory onOpenInvestigation={openInvestigation} />}
      </main>
      {page !== "copilot" && <CopilotDock openInvestigationId={openId} />}
      <Toasts />
    </div>
  );
}

export default function App() {
  return <SessionProvider syncUrl><Shell /></SessionProvider>;
}
