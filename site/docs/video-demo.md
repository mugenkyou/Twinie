---
description: Walkthrough of the Twinie demonstration video and how to reproduce it.
---
# Video walkthrough

<div class="demo-player" data-yt-id="x_I_bgxQJSI">
  <div class="demo-frame">
    <iframe src="https://www.youtube.com/embed/x_I_bgxQJSI?enablejsapi=1&rel=0" title="Twinie demonstration walkthrough" allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
  </div>
  <div class="demo-controls">
    <button class="demo-btn primary" type="button" data-demo-play aria-pressed="false">Play demo</button>
    <button class="demo-btn" type="button" data-demo-mute aria-pressed="false">Mute</button>
    <a class="demo-link" href="https://www.youtube.com/watch?v=x_I_bgxQJSI" target="_blank" rel="noopener">Watch on YouTube ↗</a>
  </div>
</div>

The walkthrough below outlines the sequence shown in the demo, along with screenshots from the repository so you can follow each stage.

## Sequence

| Step | What happens | Screenshot / docs |
|---|---|---|
| 1. Load telemetry | Upload the synthetic Factory Cooling Failure CSV | [Synthetic dataset](synthetic-dataset.md) |
| 2. Check quality | Data-quality status and regime comparison across rows 0 to 5,000 and 5,000 to 6,000 | [Drift detection](drift-detection.md) |
| 3. Ask a question | Does the coolant setpoint affect machine temperature? | `scenario.json` suggested question |
| 4. Select and approve a method | NeuroRoute proposes a configuration; the engineer accepts and confirms assumptions | [NeuroRoute](neuroroute.md) |
| 5. Inspect the graph | Resolved and unresolved edge endpoints | below |
| 6. Review the estimate | Adjustment set, contrast, interval or abstention | [Effect estimation](effect-estimation.md) |
| 7. Replay or use MCP | Compare saved runs, or drive the same service from an agent | [MCP examples](mcp/examples.md) |

![Routing inspector](public/images/03_routing_inspector.png)

![Causal graph with resolved and unresolved endpoints](public/images/04_causal_graph.png)

![Identification and estimate](public/images/05_identification_estimate.png)

![Replay lab](public/images/08_replay_lab.png)

<p class="cap">Screenshots are from <code>docs/screenshots/</code> in the repository, not frames from the video, and may predate recent UI changes.</p>

## Short demo script

1. "This is synthetic factory telemetry. Temperature rose after row 5,000." Load the CSV.
2. "Before any causal claim, check the data." Show quality and the regime change.
3. "Ask: does the coolant setpoint affect temperature?" Run the investigation.
4. "Twinie proposes a method and its assumptions. Nothing runs until I accept." Accept.
5. "The graph keeps unresolved directions. Only arrows from the setpoints come from the assumption I confirmed."
6. "The effect is identified, and the estimate is about -3.0 degC for raising the setpoint from 21.20 to 24.76; the simulator's true value is -3.026." (see [Effect estimation](effect-estimation.md) for the source and caveats)
7. "Where the data cannot support an answer, Twinie abstains and says why."

All outputs shown use synthetic data.
