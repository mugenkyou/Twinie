import { useEffect, useState } from "react";
import { Button } from "../components/ui";
import { useSession } from "../state";

type SampleRow = { coolant_setpoint: number; coolant_flow: number; temperature: number; failure: number };

function SampleExplorer() {
  const [rows, setRows] = useState<SampleRow[]>([]);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/sample-telemetry.csv", { signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error("Sample unavailable"); return response.text(); })
      .then((csv) => {
        const [header, ...lines] = csv.trim().split(/\r?\n/);
        const columns = header.split(",");
        const index = (name: keyof SampleRow) => columns.indexOf(name);
        if (["coolant_setpoint", "coolant_flow", "temperature", "failure"].some((name) => index(name as keyof SampleRow) < 0)) throw new Error("Sample columns missing");
        const parsed = lines.slice(0, 120).map((line) => {
          const cells = line.split(",");
          return {
            coolant_setpoint: Number(cells[index("coolant_setpoint")]),
            coolant_flow: Number(cells[index("coolant_flow")]),
            temperature: Number(cells[index("temperature")]),
            failure: Number(cells[index("failure")]),
          };
        });
        if (parsed.length < 2 || parsed.some((row) => Object.values(row).some((v) => !Number.isFinite(v)))) throw new Error("Sample values missing");
        setRows(parsed);
      })
      .catch((reason) => { if (reason.name !== "AbortError") setError(true); });
    return () => controller.abort();
  }, []);

  const current = rows[selected];
  const temperatures = rows.map((r) => r.temperature);
  const lo = Math.min(...temperatures), hi = Math.max(...temperatures);
  const x = (i: number) => 22 + (i / Math.max(1, rows.length - 1)) * 956;
  const y = (v: number) => 185 - ((v - lo) / Math.max(1, hi - lo)) * 150;
  const path = rows.map((r, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)} ${y(r.temperature).toFixed(1)}`).join(" ");

  return (
    <section className="sample-explorer" id="sample-explorer" aria-labelledby="sample-title">
      <div className="sample-explorer-head">
        <div><div className="eyebrow">Look inside the sample</div><h2 id="sample-title">See the readings behind the question.</h2></div>
        <p>Move through the first 120 rows of the built-in CSV. These are recorded observations, so a pattern here alone does not tell us what a change would cause.</p>
      </div>
      <div className="sample-explorer-body">
        <div className="sample-chart-head"><span>Measured temperature</span><span>First 120 of 5,000 observations · °C</span></div>
        {current ? <>
          <svg className="sample-chart" viewBox="0 0 1000 220" role="img" aria-label="Measured temperature across the first 120 sample observations">
            <path className="sample-chart-grid" d="M22 35H978M22 110H978M22 185H978" />
            <path className="sample-chart-line" pathLength="1" d={path} />
            <path className="sample-chart-cursor" d={`M${x(selected)} 24V190`} />
            <circle className="sample-chart-point" cx={x(selected)} cy={y(current.temperature)} r="7" />
          </svg>
          <div className="sample-slider-row"><span>Observation {selected + 1} of {rows.length}</span><input aria-label="Sample observation" type="range" min="0" max={rows.length - 1} value={selected} onChange={(event) => setSelected(Number(event.target.value))} /><span>Drag to inspect</span></div>
          <div className="sample-readings" aria-live="polite">
            <div><span>Coolant target</span><strong>{current.coolant_setpoint.toFixed(1)} <small>L/min</small></strong></div>
            <div><span>Actual coolant flow</span><strong>{current.coolant_flow.toFixed(1)} <small>L/min</small></strong></div>
            <div className="sample-reading-feature"><span>Temperature</span><strong>{current.temperature.toFixed(1)} <small>°C</small></strong></div>
            <div><span>Failure flag</span><strong>{current.failure === 1 ? "Yes" : "No"}</strong></div>
          </div>
        </> : <p className="sample-loading">{error ? "Sample preview unavailable. You can still enter the analysis portal." : "Loading sample readings…"}</p>}
        <p className="sample-caveat">Source: <code>sample-telemetry.csv</code> · synthetic, one operating regime · no live equipment connection</p>
      </div>
    </section>
  );
}

export function Welcome() {
  const { go } = useSession();

  return (
    <div className="welcome-page">
      <section className="welcome-hero" aria-labelledby="welcome-title">
        <div className="welcome-copy">
          <div className="welcome-brand"><img src="/logo.png" alt="" width={42} height={42} /><span>Twinie<small>causal intelligence</small></span></div>
          <div className="welcome-kicker"><span className="welcome-kicker-dot" /> A simulated machine, one causal question</div>
          <h1 id="welcome-title">Understand what changing a machine setting might do.</h1>
          <p className="welcome-lead">Twinie’s built-in example is a <b>synthetic factory dataset</b>, not a live sensor feed. It contains 5,000 consecutive simulated observations from one operating regime. Each row records the machine’s settings, measured conditions, and whether a failure occurred.</p>
          <p className="welcome-example">For example: if we change the target coolant flow, what happens to machine temperature?</p>
          <div className="welcome-actions">
            <Button primary onClick={() => go("overview")}>Enter analysis portal</Button>
            <a href="#sample-explorer" className="welcome-text-link">Explore actual sample rows</a>
          </div>
          <p className="welcome-proof">Twinie checks whether the data and causal assumptions support an answer. It shows an estimate with caveats, or explains why it cannot answer.</p>
        </div>
        <div className="welcome-visual" aria-label="The fields in Twinie's built-in synthetic dataset and an example question">
          <div className="welcome-visual-top"><span className="welcome-live"><i /> BUILT-IN SAMPLE CSV</span><span>5,000 rows · synthetic</span></div>
          <div className="welcome-data-card">
            <div className="welcome-data-row"><span>Settings</span><strong>machine_load_setpoint <small>fraction</small><br />coolant_setpoint <small>L/min</small></strong></div>
            <div className="welcome-data-row"><span>Measured conditions</span><strong>machine_load <small>fraction</small><br />coolant_flow <small>L/min</small><br />temperature <small>°C</small><br />vibration <small>mm/s RMS</small><br />pressure <small>bar</small></strong></div>
            <div className="welcome-data-row"><span>Event</span><strong>failure <small>0 = no, 1 = yes</small></strong></div>
          </div>
          <div className="welcome-flow" aria-hidden="true"><span className="welcome-flow-dot" /></div>
          <div className="welcome-question-card"><span>EXAMPLE QUESTION</span><strong>coolant_setpoint <b>→</b> temperature</strong><small>Would changing the target coolant flow change the measured temperature?</small></div>
          <div className="welcome-flow" aria-hidden="true"><span className="welcome-flow-dot delay" /></div>
          <div className="welcome-answer-card"><span className="welcome-answer-icon">✓</span><div><strong>Answer only when supported</strong><small>Estimated effect with an interval, or a reason to abstain</small></div></div>
        </div>
      </section>

      <SampleExplorer />

      <section className="welcome-below" id="how-it-works" aria-labelledby="welcome-how-title">
        <div className="welcome-section-head"><div><div className="eyebrow">What Twinie does</div><h2 id="welcome-how-title">From observations to an answer you can inspect.</h2></div><p>The example data is generated by the project’s factory simulator. Twinie does not control a machine or claim that these findings transfer to real equipment.</p></div>
        <div className="welcome-feature-grid">
          <article><span className="welcome-feature-mark">◎</span><h3>Check the data</h3><p>Inspect data quality and whether the observations belong to the same operating regime.</p></article>
          <article><span className="welcome-feature-mark">◇</span><h3>Test the causal question</h3><p>Review the method and assumptions. The graph keeps uncertain relationships visible.</p></article>
          <article><span className="welcome-feature-mark">▣</span><h3>Explain the outcome</h3><p>Read an estimate with its limits, or a specific reason the evidence is insufficient. Reopen the saved investigation later.</p></article>
        </div>
        <div className="welcome-end"><Button primary onClick={() => go("overview")}>Enter analysis portal</Button><span>Continue to the existing Overview and its guided sample investigation.</span></div>
      </section>
    </div>
  );
}
