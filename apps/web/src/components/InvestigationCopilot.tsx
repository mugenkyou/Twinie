import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { CopilotChatTurn, CopilotStatus, InvestigationSummary } from "../api/types";
import { Button, Callout, ErrorText, StatusBadge, useAction } from "./ui";
import { useSession } from "../state";

const SUGGESTED_PROMPTS = [
  "Why was the active NeuroRoute configuration selected, and why were others rejected?",
  "Which causal graph edges remain unresolved (o-> / o-o) and why does that limit certainty?",
  "Summarize the pipeline stage timings, abstentions, or caveats in this run.",
  "Compare this investigation against the previous saved investigation.",
];

export function InvestigationCopilotPanel({
  datasetId,
  runId,
  investigationId,
  onClose,
}: {
  datasetId?: string | null;
  runId?: string | null;
  investigationId?: string | null;
  onClose?: () => void;
}) {
  const [status, setStatus] = useState<CopilotStatus | null>(null);
  const [savedList, setSavedList] = useState<InvestigationSummary[]>([]);
  const [compareId, setCompareId] = useState("");
  const [input, setInput] = useState("");
  const [chatsByScope, setChatsByScope] = useState<Record<string, CopilotChatTurn[]>>({});
  const ask = useAction();

  const scopeKey = useMemo(
    () => `${datasetId ?? "none"}::${runId ?? "none"}::${investigationId ?? "none"}::${compareId || "none"}`,
    [datasetId, runId, investigationId, compareId],
  );
  const messages = chatsByScope[scopeKey] ?? [];

  useEffect(() => {
    let alive = true;
    api.copilotStatus().then((s) => { if (alive) setStatus(s); }).catch(() => {
      if (alive) setStatus({ configured: false, sdk_available: false, model: "gemini-2.5-flash", message: "Copilot status unavailable." });
    });
    api.investigations().then((list) => { if (alive) setSavedList(list.slice(0, 20)); }).catch(() => undefined);
    return () => { alive = false; };
  }, [investigationId, runId, datasetId]);

  useEffect(() => {
    ask.setError(null);
  }, [scopeKey]);

  const send = (questionText?: string) => {
    const q = (questionText ?? input).trim();
    if (!q || ask.busy) return;
    if (!questionText) setInput("");
    const currentHistory = chatsByScope[scopeKey] ?? [];
    const nextWithUser: CopilotChatTurn[] = [...currentHistory, { role: "user", content: q }];
    setChatsByScope((prev) => ({ ...prev, [scopeKey]: nextWithUser }));

    void ask.run(async () => {
      try {
        const res = await api.copilotChat({
          question: q,
          dataset_id: datasetId ?? null,
          run_id: runId ?? null,
          investigation_id: investigationId ?? null,
          compare_investigation_id: compareId || null,
          history: currentHistory,
        });
        setChatsByScope((prev) => ({
          ...prev,
          [scopeKey]: [...nextWithUser, { role: "assistant", content: res.answer }],
        }));
      } catch (err) {
        setChatsByScope((prev) => ({ ...prev, [scopeKey]: currentHistory }));
        if (!questionText) setInput(q);
        throw err;
      }
    });
  };

  const resetChat = () => {
    setChatsByScope((prev) => ({ ...prev, [scopeKey]: [] }));
  };

  return (
    <section className="copilot-panel" data-testid="investigation-copilot" aria-label="Twinie Investigation Copilot">
      <header className="copilot-head">
        <div>
          <div className="eyebrow" style={{ marginBottom: 2 }}>Gemini Assistant</div>
          <strong style={{ fontSize: 16 }}>Investigation Copilot</strong>
        </div>
        <div className="row" style={{ gap: 6 }}>
          {status && (
            <StatusBadge status={status.configured ? "ok" : "warning"} />
          )}
          <Button onClick={resetChat} disabled={messages.length === 0 || ask.busy}>
            New chat
          </Button>
          {onClose && <button type="button" className="btn small" aria-label="Close copilot" onClick={onClose}>Close</button>}
        </div>
      </header>

      <div className="copilot-context" data-testid="copilot-context">
        <span>Dataset: <code>{datasetId ?? "none"}</code></span>
        <span>Run: <code>{runId ?? "none"}</code></span>
        <span>Saved: <code>{investigationId ?? "none"}</code></span>
        {savedList.length > 0 && (
          <label className="field" style={{ marginTop: 6 }}>
            Compare against saved investigation (optional)
            <select aria-label="Compare investigation" value={compareId} onChange={(e) => setCompareId(e.target.value)}>
              <option value="">None</option>
              {savedList.filter((x) => x.investigation_id !== investigationId).map((x) => (
                <option key={x.investigation_id} value={x.investigation_id}>
                  {x.title} ({x.investigation_id})
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {status && !status.configured && (
        <Callout tone="warning" title="Gemini Copilot not configured">
          {status.message} Model target: <code>{status.model}</code>. Configure <code>GEMINI_API_KEY</code> in the API server environment only.
        </Callout>
      )}

      <div className="copilot-messages" data-testid="copilot-messages" aria-live="polite">
        {messages.length === 0 ? (
          <div className="stack" style={{ gap: 8 }}>
            <p className="muted" style={{ margin: 0 }}>
              Ask grounded questions about the active pipeline trace, NeuroRoute configuration ranking, PAG edges, abstentions, causal memory, or saved comparisons.
            </p>
            <div className="copilot-prompts">
              {SUGGESTED_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  className="copilot-chip"
                  disabled={ask.busy || (status != null && !status.configured)}
                  onClick={() => send(p)}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m, idx) => (
            <div key={idx} className={`copilot-msg copilot-${m.role}`} data-role={m.role}>
              <div className="copilot-role">{m.role === "user" ? "You" : "Twinie Copilot"}</div>
              <div className="copilot-body">{m.content}</div>
            </div>
          ))
        )}
        {ask.busy && <p className="muted" role="status">Analyzing Twinie investigation context…</p>}
        <ErrorText error={ask.error} />
      </div>

      <form
        className="copilot-form"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input
          type="text"
          aria-label="Ask Twinie Investigation Copilot"
          placeholder={status && !status.configured ? "Set GEMINI_API_KEY on API server to ask questions…" : "Ask about causal edges, NeuroRoute decisions, abstentions, or history…"}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={ask.busy || (status != null && !status.configured)}
          maxLength={2000}
        />
        <Button primary busy={ask.busy} disabled={!input.trim() || (status != null && !status.configured)} onClick={() => send()}>
          Send
        </Button>
      </form>
    </section>
  );
}

export function CopilotDock({ openInvestigationId }: { openInvestigationId: string | null }) {
  const { s } = useSession();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <button
        type="button"
        className="copilot-fab"
        aria-expanded={open}
        aria-controls="twinie-copilot-drawer"
        onClick={() => setOpen((v) => !v)}
      >
        ✦ Investigation Copilot
      </button>
      {open && (
        <aside id="twinie-copilot-drawer" className="copilot-drawer" role="dialog" aria-label="Investigation Copilot">
          <InvestigationCopilotPanel
            datasetId={s.dataset?.dataset_id ?? null}
            runId={s.activeRunId ?? null}
            investigationId={openInvestigationId ?? s.activeInvestigationId ?? null}
            onClose={() => setOpen(false)}
          />
        </aside>
      )}
    </>
  );
}
