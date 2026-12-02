import { useState } from "react";
import { Discovery } from "./pages/Discovery";
import { Graph } from "./pages/Graph";
import { History } from "./pages/History";
import { Intervention } from "./pages/Intervention";
import { Investigate } from "./pages/Investigate";
import { Memory } from "./pages/Memory";
import { Overview } from "./pages/Overview";
import { Results } from "./pages/Results";
import { Telemetry } from "./pages/Telemetry";
import { SessionProvider, useSession, type Page } from "./state";

const NAV: { page: Page; label: string; step: string }[] = [
  { page: "overview", label: "Overview", step: "" },
  { page: "investigate", label: "Investigate", step: "" },
  { page: "telemetry", label: "Telemetry", step: "1" },
  { page: "discovery", label: "Discovery", step: "2" },
  { page: "graph", label: "Causal graph", step: "3" },
  { page: "intervention", label: "Intervention", step: "4" },
  { page: "results", label: "Results", step: "5" },
  { page: "history", label: "History", step: "" },
  { page: "memory", label: "Causal memory", step: "" },
];

function Shell() {
  const { s, page, go } = useSession();
  const [openId, setOpenId] = useState<string | null>(null);
  const openInvestigation = (id: string | null) => { setOpenId(id); go("history"); };
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <div className="brand"><div className="brand-mark">T</div><div>Twinie<small>causal intelligence</small></div></div>
        {NAV.map((n) => (
          <button key={n.page} className="nav-btn" aria-current={page === n.page ? "page" : undefined}
                  onClick={() => { if (n.page === "history") setOpenId(null); go(n.page); }}>
            <span className="nav-step" aria-hidden>{n.step}</span>{n.label}
          </button>
        ))}
        <div className="sidebar-foot">
          {s.dataset ? <>Dataset <code>{s.dataset.dataset_id}</code><br />{s.dataset.label}</> : "No dataset loaded"}
          <br />Research prototype · synthetic validation only
        </div>
      </nav>
      <main>
        {page === "overview" && <Overview onOpenInvestigation={openInvestigation} />}
        {page === "investigate" && <Investigate />}
        {page === "telemetry" && <Telemetry />}
        {page === "discovery" && <Discovery />}
        {page === "graph" && <Graph />}
        {page === "intervention" && <Intervention />}
        {page === "results" && <Results onOpenInvestigation={openInvestigation} />}
        {page === "history" && <History openId={openId} onOpen={setOpenId} />}
        {page === "memory" && <Memory onOpenInvestigation={openInvestigation} />}
      </main>
    </div>
  );
}

export default function App() {
  return <SessionProvider><Shell /></SessionProvider>;
}
