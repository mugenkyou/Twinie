# Twinie — Step-by-Step Live Demo Guide (Local Only)

> Keep this file local (`demo.md` is not committed to Git).

This walkthrough takes a presenter page-by-page through Twinie using the running local stack so every workflow, guardrail, and artifact works smoothly on stage.

---

## 0. Before You Start

Make sure both local servers are running:
- **Backend API**: `http://127.0.0.1:8000`
  ```powershell
  cd Twinie
  .\.venv\Scripts\python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
  ```
- **Frontend UI**: `http://127.0.0.1:5173`
  ```powershell
  cd Twinie/apps/web
  npm run dev
  ```
- Open **`http://127.0.0.1:5173/`** in your browser.

---

## 1. Welcome Page (`/`)
**Reference screenshots**: `docs/screenshots/00_welcome.png`, `docs/screenshots/00_sample_explorer.png`

1. Briefly introduce what Twinie does: an industrial causal-digital-twin workbench that discovers causal structure, gates unsafe questions, checks identification, estimates intervention effects, and keeps tamper-evident audit records.
2. Click **"Explore actual sample rows"**.
3. Drag the **"Sample observation"** slider (ranges from `1` to `120`; row `1` shows `29.5 L/min`, `29.8 L/min`, `65.0 °C`, `Failure flag: No`) to show real industrial telemetry rows before entering the portal.
4. Click **"Enter analysis portal"** to land on **Overview**.

---

## 2. Overview (`/overview`)
**Reference screenshot**: `docs/screenshots/10_demo_overview_after.png`

1. Point out the left navigation structure:
   - **Workspace**: `Overview`, `Investigate`
   - **Analysis**: `Telemetry`, `Data context`, `Discovery`, `Causal graph`, `Intervention`, `Results`
   - **Records**: `History`, `Causal memory`, `Replay lab`
2. Show the two quick-start entry buttons: **"Load sample and investigate"** and **"Explore telemetry"**.
3. Click **"Explore telemetry"** (or click **Telemetry** in the sidebar) to start from the raw time series.

---

## 3. Telemetry (`/telemetry`)
**Reference screenshot**: `docs/screenshots/12_telemetry.png`

1. Show the two built-in data options:
   - **"Load sample data"**: loads `sample-telemetry.csv` (`5,000` rows).
   - **"Load simulator telemetry"** (with `Seed = 42`): generates `10,000` rows containing a deliberate regime shift at row `5000`.
2. Click **"Load simulator telemetry"** with `Seed = 42`.
3. Click **"Assess quality"** to inspect data health and diagnostics.
4. Run **"Compare windows"** comparing `[0, 5000)` vs `[5000, 10000)` — highlight the **`CHANGE DETECTED`** result showing Twinie catches the regime shift automatically.
5. Demonstrate slicing a clean pre-shift dataset:
   - Either use the **Variable explorer** (**Select up to 3 variables**, drag-brush a range, and click **"Use as window"**), or
   - Fill **Create window dataset** (`Start row = 0`, `End row = 5000`, `Regime label = pre_shift`) and submit.

---

## 4. Data context (`/context`)
**Reference screenshot**: `docs/screenshots/13_data_context.png`

1. Navigate to **Data context** in the **Analysis** section.
2. Walk through the four context panels available for the active dataset:
   - **Dataset specification** (`capabilities` table showing supported operations and metadata)
   - **Operational events** (recorded operational context tied to windows/regimes)
   - **Graph snapshots** (saved causal graph states)
   - **Intervention recommendation** (enter **Candidate values**, choose a **Goal** and **by at least** threshold, then click **"Screen candidates"**)

---

## 5. Investigate (`/investigate`) — Core Guided Workflow + Abstention Guardrail
**Reference screenshots**: `docs/screenshots/01_investigation_entry.png`, `docs/screenshots/02_execution_studio.png`, `docs/screenshots/04_causal_graph.png`, `docs/screenshots/05_identification_estimate.png`, `docs/screenshots/11_demo_investigate_after.png`

### Part A: Full End-to-End Causal Estimate (`coolant_setpoint -> temperature`)
1. Open **Investigate** and pick your dataset in **"Dataset"** (the pre-shift window dataset or `sample-telemetry.csv`).
2. Click **"Use example question"** — this sets **Treatment** to `coolant_setpoint` and **Outcome** to `temperature`.
3. Keep the 3 assumption checkboxes visible (`Setpoints exogenous`, `Single regime confirmed`, `Temporal continuity confirmed`) and click **"Run investigation"**.
4. Show the governance gate: the run pauses at `needs_acceptance` inside the **Routing inspector** instead of silently guessing.
5. Check **"Acknowledge setpoint exogeneity for this run"** and click **"Accept recommendation and run"**.
6. Point out the live streaming execution and results:
   - **ExecutionStudio**: live step-by-step pipeline progress
   - **Causal graph (PAG)**: interactive discovered partial ancestral graph
   - **Identification** and **Effect** cards: `coolant_setpoint -> temperature` effect (`-3.0539`, 95% CI `[-3.0657, -3.0443]` on sample telemetry)
   - **Conditional slope across operating windows**
   - **Historical evidence**
   - **Assumptions**, **Limitations**, and **Provenance**

### Part B: Safe Abstention Demo (`temperature -> failure`)
1. Change **Treatment** to `temperature` and **Outcome** to `failure`.
2. Run the investigation to demonstrate that when causal identification/assumptions cannot support a trustworthy answer, Twinie **abstains explicitly with reasons** rather than fabricating a number.

---

## 6. Discovery, Causal graph & Intervention (`/discovery`, `/graph`, `/intervention`)
**Reference screenshots**: `docs/screenshots/14_discovery.png`, `docs/screenshots/04_causal_graph.png`, `docs/screenshots/15_intervention.png`

Use these focused **Analysis** views to go deeper into any stage independently:
1. **Discovery** (`/discovery`): inspect discovery parameters and run standalone structure learning.
2. **Causal graph** (`/graph`): explore nodes, directed/partial edges, and orientation details full-width.
3. **Intervention** (`/intervention`): run targeted intervention checks and inspect effect estimates directly.

---

## 7. Results (`/results`)
**Reference screenshot**: `docs/screenshots/09_investigation_report.png`

1. Open **Results** to show the counterfactual and saving workflow:
   - Test **"Observed-row counterfactual"** against an observed row.
   - Click **"Save investigation"** to commit the completed investigation into the verifiable record store.

---

## 8. History (`/history`)
**Reference screenshot**: `docs/screenshots/16_history.png`

1. Open **History** under **Records**.
2. Use the search box (`q`) to filter saved investigations.
3. Click a saved row in the history table to open the read-only **Investigation report**, highlighting the **`Integrity: ok`** verification badge.

---

## 9. Causal memory (`/memory`)
**Reference screenshot**: `docs/screenshots/17_causal_memory.png`

1. Open **Causal memory** to show how Twinie retains accumulated causal findings across runs so teams can compare historical evidence rather than starting from scratch every shift.

---

## 10. Replay lab (`/experiments`)
**Reference screenshot**: `docs/screenshots/08_replay_lab.png`

1. Open **Replay lab** to prove reproducibility:
   - **Exact replay**: verify deterministic reproduction of a prior run's outputs.
   - **Re-execute**: rerun under current execution to verify consistency.
   - **Compare two runs**: inspect diffs between two runs side by side.

---

## 11. Optional Closer: MCP Integration
If the audience asks about AI agent / tool integration, mention that Twinie also exposes its causal workflow over MCP via `npx -y twinie-mcp`.
