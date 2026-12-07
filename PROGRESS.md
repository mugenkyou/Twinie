# Twinie progress

Checked on 2026-12-09, branch `demo-ui` (not committed, not pushed).

## Preloaded dataset reproduces the demo graph (2026-12-09)

Ran discovery directly on the shipped `factory_cooling_failure/telemetry.csv`, rows 0-4999, FCI + `fisherz_power`,
both setpoints exogenous. Sample budget decides the graph:

| `max_samples` | Edges | Note |
|---|---|---|
| 400 (default) | 27 | near-complete graph, not informative |
| 5000 | **18** | 7 definite + 11 uncertain, same as `04_causal_graph.png` |

So the dataset is fine; the demo graph needs the 5000-row budget. The guided flow must use it, otherwise the user sees the 27-edge graph.
Not checked: that the guided UI path actually passes `max_samples=5000`.

## What changed on this branch

- The web app follows the `twinie-demo` flow: upload CSV, setup, processing, results.
- Replay lab and One-question run are under Settings.
- Removed: built-in sample CSVs, "sample data" buttons, the preset button, the example question,
  prefilled variable names, and the fixed discovery method in Setup.

## Guided investigation (this session)

- **Entry:** one deliberate scenario card ("Factory Cooling Failure", recommended) beside a CSV upload (with an
  explicit generic-columns option). No scattered sample buttons.
- **Dataset:** `src/twinie/scenarios/factory_cooling_failure/` holds the pre-generated simulator output (seed 42, 6,000 rows,
  incident from row 5,000) and its hash-checked metadata. The private oracle is in `src/twinie/evaluation/oracle/` and no
  runtime code reads it. Regenerate with `python scripts/generate_factory_scenario.py` (`--check` verifies). See
  `docs/datasets/factory_cooling_failure.md`.
- **Journey (Guided investigation):** question (suggested, editable) -> NeuroRoute candidates and human approval -> real
  async run with the engine's own stage events -> evidence page: graph with provenance, hypotheses, effect or abstention,
  simulator what-if, drift, saved record. Manual setup is kept as a second tab.
- **Hypotheses:** `engine/hypotheses.py`, a rule-based reading of the discovery graph and regime comparison, unscored,
  with supporting, contradicting and missing evidence. Also `POST /api/hypotheses`, the saved-investigation GET, and the MCP
  tools `load_factory_scenario` and `generate_hypotheses`.
- **Tests:** `tests/test_factory_scenario.py`, web tests in `Flow.test.tsx`, and a Playwright journey in `e2e/guided.spec.ts`
  (run with `TWINIE_E2E_CHANNEL=msedge npx playwright test e2e/guided.spec.ts`).

## Scientific transparency work (earlier this session)

- **Edge provenance:** every discovered edge now records its direction status and whether its marks were learned
  from the data, supplied by background knowledge, or unresolved. Found by diffing against the same search
  without the setpoint option, kept as `observational_edges` in the report. Model identity is unchanged.
- **Graph UI:** "BK" marker and legend entry, softer edge wording (no "X causes Y"), edge panel shows direction,
  orientation source and method, and a "How to read this graph" panel (density, assumption, removed edges).
- **Setup:** KCI stays the default. Each method shows assumptions, limitations and computation cost.
  "Fisher-Z" is the engine's power-aware variant under FCI, and is labelled that way.
- **Estimate view:** shows adjustment set and the whole contrast, with a caution that it is not a real-world guarantee.
- **Effect check:** analytic true effect is -3.026; matches the structural oracle; estimates for seeds 1-3 are within 0.3.
- **Sweep:** `scripts/benchmark_sweep.py`, output in `results/sweep/` (Fisher-Z grid done; KCI grid was stopped, no results).

### Findings
- The extra Fisher-Z edges come from the power gate: `min_detectable_effect=0.5` gives 8 edges (8 of 9 true, 0 extra).
- Power-aware Fisher-Z at 400-2000 rows returns all 28 possible adjacencies (no information); about 18 at 5000 rows.
- Noise and setpoint-tracking noise barely changed Fisher-Z results in the sweep (not explained).
- The setpoint option can delete a spurious edge between the two setpoints (seen on seed 7).
- Orientation accuracy: 0 without background knowledge (all circles), about 0.22 with it.

## Test results

| Check | Result |
|---|---|
| Python tests (engine, API) | 461 passed, 1 failed in the last full run; the failure's cause was fixed and `test_application.py` passes (10), but the full suite was not re-run |
| Web tests | 62 passed |
| Web build | passed |
| Full flow in headless Edge (both settings below) | completed before this session's changes; not re-run (browser extension not connected) |
| All 10 sidebar sections and their tabs | opened, no error messages on screen |

## Is the graph or engine broken?

No. Both settings draw correctly. They give different graphs.

Data: `twinie-demo/data/plant_a_line02_6000.csv`, rows 0-5000. This is **synthetic** simulator data,
so the true causes are known: 9 direct links (the hidden stress variable is folded into `failure`).

| Setting | Edges | True links found | Extra links | Definite arrows correct |
|---|---|---|---|---|
| KCI, 400 rows (default) | 4 | 4 of 9 | 0 | none drawn |
| KCI, 1000 rows (took 2 min) | 4 | 4 of 9 | 0 | none drawn |
| Fisher-Z, 5000 rows | 18 | 9 of 9 | 9 | none drawn |
| Fisher-Z, 5000 rows + setpoint box | 18 | 9 of 9 | 9 | 7 of 7 |

- The 7 definite arrows all leave a setpoint: ticking the setpoint box sets their direction, not the data.
  Five of them are indirect links, so they are among the 9 extra ones.
- The 18-edge graph is the same one `twinie-demo` shows, so the demo graph has these 9 extra links too.
- **Default (KCI):** misses every link into `temperature`, so the effect estimate abstains.
  More rows did not help at 1000. Likely cause (not proven): `coolant_flow` and `machine_load` almost
  copy their setpoints, which hides their own effect from this test.
- **Fisher-Z:** finds every true link but half of its 18 edges are not direct links. Do not read every
  line as a cause. For example it draws `failure o-> temperature`, which is not in the true system.
- **Effect estimate** (Fisher-Z + setpoint box): `coolant_setpoint` to `temperature` gave -3.021 for a
  change of 21.20 to 24.76. The simulator's true value is about -3.03.
- **Drift:** detected the change after row 5000, where the simulator really does weaken cooling.

These numbers come from one synthetic dataset and one seed. They say nothing about real plant data.

## To reproduce the full graph

Investigation Setup: baseline end row `5000`, CI test `Power-aware Fisher-Z`, sample budget `5000`,
tick the setpoint box, and tick the two estimator assumptions.

## Capabilities

| Capability | State |
|---|---|
| CSV upload, preview, data quality | works (factory columns only) |
| Regime / drift comparison | works |
| Causal discovery and graph | works; accuracy depends on the setting (above) |
| Effect identification and estimation | works; abstains when it cannot answer |
| Hypothesis list, results, saved report | screens show real results |
| Investigation Copilot | **off**: needs `GEMINI_API_KEY` on the API server |
| Intervention rerun, causal memory search, replay lab run, one-question run, simulator loader | screens open; buttons not clicked in this check (Python tests cover the engine side) |

## Known limits

- The app accepts only the 8 factory column names. The API has a `generic` upload mode the app does not use.
- Setpoint background knowledge works only for `machine_load_setpoint` and `coolant_setpoint`.
- A page refresh clears the current workspace; upload the CSV again.
- Data Context, Discovery, Intervention, Results and Memory screens are Twinie's older screens inside the
  demo-style sidebar, not copies of the demo.
- Overview averages use every 10th row.

## Next

1. Re-run the full Python suite, and check the new graph panels in a browser.
2. Fisher-Z needs about 4,000+ rows to be informative but Setup's default budget is 400: warn or change.
3. Run the KCI grid (slow) if KCI numbers are wanted.
4. Accept any CSV (generic mode).
5. Commit the branch.

## Run

```
.venv/Scripts/python.exe -m uvicorn twinie_api.main:app --app-dir apps/api --port 8000
cd apps/web && npm run dev -- --port 5173 --strictPort
```
