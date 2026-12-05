import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type {
  DatasetSummary, DiscoveryResult, EstimateResult, IdentificationResult, ModelResult, QualityReport, RegimeResult,
} from "./api/types";

export type Page = "welcome" | "overview" | "investigate" | "telemetry" | "discovery" | "graph" | "intervention" | "results" | "history" | "memory" | "experiments" | "context";

const VALID_PAGES: ReadonlySet<Page> = new Set<Page>([
  "welcome", "overview", "investigate", "telemetry", "discovery", "graph",
  "intervention", "results", "history", "memory", "experiments", "context",
]);

export function pageFromPath(pathname: string): Page {
  const slug = pathname.replace(/^\/+|\/+$/g, "") as Page;
  return slug && VALID_PAGES.has(slug) ? slug : "welcome";
}

export function pathFromPage(page: Page): string {
  return page === "welcome" ? "/" : `/${page}`;
}

export interface Session {
  datasets: DatasetSummary[];
  dataset: DatasetSummary | null;
  quality: Record<string, QualityReport>;
  regime: Record<string, RegimeResult>;
  discovery: DiscoveryResult | null;
  model: ModelResult | null;
  identification: IdentificationResult | null;
  estimate: EstimateResult | null;
  activeRunId?: string | null;
  activeInvestigationId?: string | null;
}

const EMPTY: Session = {
  datasets: [], dataset: null, quality: {}, regime: {}, discovery: null, model: null, identification: null, estimate: null,
  activeRunId: null, activeInvestigationId: null,
};

interface Ctx {
  s: Session;
  page: Page;
  go: (p: Page) => void;
  addDataset: (d: DatasetSummary, select?: boolean) => void;
  selectDataset: (d: DatasetSummary) => void;
  setQuality: (q: QualityReport) => void;
  setRegime: (r: RegimeResult) => void;
  setDiscovery: (d: DiscoveryResult, m: ModelResult) => void;
  setIdentification: (i: IdentificationResult) => void;
  setEstimate: (e: EstimateResult) => void;
  setActiveRunId: (id: string | null) => void;
  setActiveInvestigationId: (id: string | null) => void;
}

const SessionCtx = createContext<Ctx | null>(null);

export function SessionProvider({ children, initialPage, initial, syncUrl = false }: {
  children: ReactNode; initialPage?: Page; initial?: Partial<Session>; syncUrl?: boolean;
}) {
  const [s, setS] = useState<Session>({ ...EMPTY, ...initial });
  const [page, setPage] = useState<Page>(() =>
    initialPage ?? (syncUrl && typeof window !== "undefined" ? pageFromPath(window.location.pathname) : "welcome")
  );
  useEffect(() => {
    if (!syncUrl || typeof window === "undefined") return;
    const onPopState = () => setPage(pageFromPath(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [syncUrl]);
  // Downstream artifacts are cleared whenever an upstream one changes, so lineage can never mix.
  const chainReset = { discovery: null, model: null, identification: null, estimate: null };
  const ctx: Ctx = {
    s, page,
    go: (p) => {
      setPage(p);
      if (syncUrl && typeof window !== "undefined") {
        const nextPath = pathFromPage(p);
        if (window.location.pathname !== nextPath) {
          window.history.pushState(null, "", nextPath);
        }
      }
      window.scrollTo?.(0, 0);
    },
    addDataset: (d, select = true) => setS((x) => ({
      ...x, datasets: [...x.datasets.filter((y) => y.dataset_id !== d.dataset_id), d],
      ...(select ? { dataset: d, ...chainReset } : {}),
    })),
    selectDataset: (d) => setS((x) => (x.dataset?.dataset_id === d.dataset_id ? x : { ...x, dataset: d, ...chainReset })),
    setQuality: (q) => setS((x) => ({ ...x, quality: { ...x.quality, [q.dataset_id]: q } })),
    setRegime: (r) => setS((x) => ({ ...x, regime: { ...x.regime, [r.dataset_id]: r } })),
    setDiscovery: (d, m) => setS((x) => ({ ...x, discovery: d, model: m, identification: null, estimate: null })),
    setIdentification: (i) => setS((x) => ({ ...x, identification: i, estimate: null })),
    setEstimate: (e) => setS((x) => ({ ...x, estimate: e })),
    setActiveRunId: (id) => setS((x) => ({ ...x, activeRunId: id })),
    setActiveInvestigationId: (id) => setS((x) => ({ ...x, activeInvestigationId: id })),
  };
  return <SessionCtx.Provider value={ctx}>{children}</SessionCtx.Provider>;
}

export function useOptionalSession(): Ctx | null {
  return useContext(SessionCtx);
}

export function useSession(): Ctx {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("useSession outside SessionProvider");
  return c;
}
