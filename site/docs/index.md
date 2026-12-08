---
description: Twinie investigates industrial telemetry with causal discovery, effect estimation and AI-agent workflows.
---
<div class="hero">

# Understand what drives industrial behaviour.

Twinie investigates industrial telemetry using causal discovery, effect estimation and AI-agent workflows. It produces evidence-backed explanations, exposes uncertainty and abstains when the available data cannot support an answer.

<a class="btn primary" href="problem-and-motivation.html">Explore the documentation</a><a class="btn ghost" href="https://github.com/mugenkyou/Twinie" rel="noopener" target="_blank">View the GitHub repository</a>
</div>

## Demo walkthrough

<div class="demo-player">
  <div class="demo-frame">
    <video controls preload="metadata" playsinline poster="../public/images/04_causal_graph.png" src="../public/video/Twinie_Demo_Video.mp4"></video>
  </div>
  <div class="demo-controls">
    <button class="demo-btn primary" type="button" data-demo-play aria-pressed="false">Play demo</button>
    <button class="demo-btn" type="button" data-demo-mute aria-pressed="false">Mute</button>
    <a class="demo-link" href="video-demo.html">Script &amp; screenshots →</a>
  </div>
</div>

## MCP: {{mcp_tools}} tools for your AI client

Twinie ships an MCP server with **{{mcp_tools}} tools, {{mcp_resources}} resources and {{mcp_prompts}} prompts**, so Claude, Codex or another MCP client can run the same investigations as the dashboard through one service layer.

```bash
npx -y twinie-mcp
```

[MCP overview](mcp/overview.md) · [Installation](mcp/installation.md) · [Tools reference](mcp/tools.md)

## Benchmarks

Twinie's discovery and estimation methods are scored against the simulator's known structure. Headline results from `results/discovery_reliability.json` (seeds 42 to 44, six windows):

| Configuration | True links found (of 9) | Extra links | Precision | Recall |
|---|---:|---:|---:|---:|
| FCI + KCI, 400 rows (default) | 3.7 | 0.2 | 0.944 | 0.407 |
| Power-aware Fisher-Z, δ=0.05 | 9.0 | 9.0 | 0.500 | 1.000 |
| Power-aware Fisher-Z, δ=0.20 | 9.0 | 1.3 | 0.873 | 1.000 |

![True versus extra edges by discovery configuration](public/benchmarks/a_true_vs_extra_edges.png)

Recovering more links also adds more extra ones; estimates track the oracle closely (median absolute relative error 0.4%) but only 35 of 42 intervals cover it. See [Benchmark results](benchmarks.md), [methodology](benchmark-methodology.md) and [limitations](benchmark-limitations.md).

## What Twinie does

A dashboard shows which signals changed together. It cannot say which operating condition caused the change. Twinie takes a telemetry table and an investigation question, runs a human-approved causal discovery method, and reports what the evidence supports: a graph with unresolved directions kept visible, an effect estimate with an interval when the effect can be identified, or an explicit abstention with the reason.

![Twinie architecture: dashboard and MCP server share one service layer](public/diagrams/architecture.svg)

Both entry points, the React dashboard through FastAPI and AI clients through the MCP server, call the same `TwinieService`. See [Architecture](architecture.md).

## Capabilities

Each capability below is implemented in the repository; the linked page names the source file and says where it stops.

<div class="grid">
<div><b>Causal discovery</b>FCI with KCI or power-aware Fisher-Z tests, returning a partial ancestral graph. <a href="causal-discovery.html">Details</a></div>
<div><b>Human-approved method routing</b>NeuroRoute recommends a discovery configuration; nothing runs until it is accepted. <a href="neuroroute.html">Details</a></div>
<div><b>Competing hypotheses</b>Candidate explanations with supporting, contradicting and missing evidence. <a href="hypotheses.html">Details</a></div>
<div><b>Effect identification and estimation</b>Generalised adjustment criterion, g-computation, bootstrap intervals, abstention. <a href="effect-estimation.html">Details</a></div>
<div><b>Intervention simulation</b>Paired simulator runs and model-based row counterfactuals, labelled separately. <a href="interventions.html">Details</a></div>
<div><b>Drift and regime comparison</b>Heuristic window comparison. <a href="drift-detection.html">Details</a></div>
<div><b>Replayable investigations</b>Saved runs, causal memory and a replay lab. <a href="investigation-workflow.html">Details</a></div>
<div><b>MCP integration</b>{{mcp_tools}} tools, {{mcp_resources}} resources and {{mcp_prompts}} prompts for Claude, Codex and other MCP clients. <a href="mcp/overview.html">Details</a></div>
</div>

## Where to start

| If you want to... | Read |
|---|---|
| Understand the idea | [Problem](problem-and-motivation.md), then [Investigation workflow](investigation-workflow.md) |
| See the evidence | [Benchmark results](benchmarks.md) and [Benchmark limitations](benchmark-limitations.md) |
| Run it | [Installation](getting-started.md) |
| Connect an AI agent | [MCP overview](mcp/overview.md) |
| Reproduce the dataset | [Synthetic dataset](synthetic-dataset.md) |
