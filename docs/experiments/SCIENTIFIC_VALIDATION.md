# Twinie scientific validation report

**Everything in this report is synthetic evaluation.** It was produced on Twinie's built-in factory simulator, whose
true causal structure is known, and is scored against that structure. It shows how Twinie's discovery,
identification, estimation and abstention behave when the truth is available. It is **not real industrial
validation**: no real plant data was used, and none of these numbers is evidence that Twinie's conclusions hold on
real equipment.

Every number below was regenerated from the current code on 2026-12-03 by `scripts/reproduce_validation.sh`; no
earlier result file is cited. The tables are rendered from the JSON files in `results/` by
`scripts/summarize_validation.py`, not typed by hand.

## 1. What was and was not measured

Three kinds of result are kept apart throughout:

| Kind | What it is | Where it appears |
|---|---|---|
| **Observational estimate** | What Twinie reports from telemetry alone: discovery, identification, g-computation. Hidden simulator state is never visible to it. | the pipeline under test |
| **Simulator intervention** | A paired simulator run with a changed control (`simulate_intervention`). A simulation, never an estimate. | MCP and REST tools; used here only to compute the oracle |
| **Synthetic ground truth** | The simulator's known graph and its Monte-Carlo `do()` contrast, seen only by the evaluation layer. | `twinie.evaluation` (never imported by the service or the MCP server; the REST API loads it on the first replay-lab or operations-metrics request, and ground truth appears only in compare-mode scores of simulator-generated runs, never in an estimate) |

An observational estimate is "right" here only in the sense that it agrees with the ground-truth contrast.

### Mapping from questions to evaluations

| Question | Evaluation | Output |
|---|---|---|
| Discovery adjacency and orientation | `discovery_reliability`, `discovery/benchmark.py`, regime evaluation | `results/discovery_reliability*.json`, `results/discovery_benchmark.json`, `results/regime_discovery_evaluation.json` |
| Effect error and interval coverage | `discovery_reliability` (oracle contrast per pair), `bootstrap_coverage`, end-to-end effect evaluation | same, plus `results/bootstrap_coverage.json`, `results/effect_evaluation*.json` |
| Correct abstention, false abstention | `discovery_reliability` (false abstention by cause), effect evaluation | same |
| Invalid adjustment sets, false causal claims | `identification_safety` | `results/identification_safety.json` |
| Regime and boundary handling | `conditional_slope`, regime evaluation | `results/validation/conditional_slope.json` |
| Gate isolation | `run_gate_isolation_evaluation` | `results/gate_isolation_evaluation.json` |
| FCI/KCI against PC/Fisher-Z | discovery benchmark, regime evaluation | `results/discovery_benchmark.json`, `results/regime_discovery_evaluation.json` |
| Independent scenarios and seeds | held-out seeds, a second sensor-noise scenario, an independent seed block | `results/discovery_reliability_heldout.json`, `..._scenario_b.json`, `results/validation/*_s200.json` |
| Routing policy | `scripts/evaluate_routing.py` | `results/validation/routing_decisions.md` |

## 2. Method

**Simulator.** Eight observable variables (`machine_load_setpoint`, `machine_load`, `coolant_setpoint`,
`coolant_flow`, `temperature`, `vibration`, `pressure`, `failure`) and a hidden internal stress state. Config:
`config/simulator.yaml`. The coolant coefficient shifts from 0.85 to 0.45 at row 5,000, so each simulated dataset is
scored on a **pre-shift** window (rows 0–4,999) and a **post-shift** window (rows 5,000–9,999), each a single regime.
Scenario B (`config/scenarios/noisier_sensors.yaml`) uses noisier sensors.

**Pairs.** For each window, all 56 ordered pairs of observables are run through the observable-only pipeline:
discovery → partial SCM → PAG-GAC identification → g-computation with a block bootstrap (200 replicates, fixed block
length). The target contrast is the window mean plus 0.5 SD of the treatment against a baseline at the window mean.

**Ground truth.** Each pair is classed *null* (treatment not an ancestor of the outcome in the true DAG) or *causal*.
For setpoint treatments on temperature and failure the oracle is a structural Monte-Carlo `do()` contrast (200,000
draws, common random numbers). "Identifiable in truth" means the oracle PAG (FCI with a d-separation oracle) under
the same background knowledge identifies a non-zero effect; abstaining on such a pair is a **false abstention**. A
reported adjustment set is **invalid** when it fails the adjustment criterion in the true DAG, hidden state included.

**Configurations compared.** `kci400`: FCI with KCI on 400 rows (the engine default). `*_tiers`: the same with
setpoint-tier background knowledge, which is applied only on a confirmed exogeneity assumption. `fzp_d05/d10/d20`:
Fisher-Z with a power guard at minimum detectable effect 0.05/0.10/0.20 on all rows (`fzp_d05_tiers` is what the
router recommends for confirmed exogenous setpoints on 5,000 rows). `fz_all_tiers`: plain Fisher-Z with the guard
and effective-sample-size correction disabled. `rcit_all_tiers`: RCIT (experimental). Baseline PC/Fisher-Z appears in
the discovery benchmark and regime evaluation.

**Seeds and parameters.**

| Evaluation | Seeds | Parameters |
|---|---|---|
| Discovery reliability | 42, 43, 44 (6 windows) | alpha 0.05, 200 bootstrap replicates |
| Held-out | 45–49 (10 windows) | same |
| Scenario B | 42, 43, 44 (6 windows) | noisier sensors |
| Independent block | 200–204 (10 windows); scenario B 200–202 | same |
| Identification safety | 42–44; independent 200–202; stability seeds 43–46 / 203–206 | gates below |
| Bootstrap coverage | 100–129; independent 200–229 | 200 synthetic reps, 200 bootstrap replicates |
| Effect evaluation | observation seed 42, oracle seed 10042 | FCI/KCI, 10 oracle repeats, 8 cases |
| Benchmark, regime evaluation | 42, 43, 44 | 400 rows, 3 repeats |
| Conditional slope | simulator 300–319, synthetic 400–419, small 500–519 | 1,000 rows per window, 300 bootstrap replicates |

The independent bootstrap-coverage block changes only the simulator seeds. The `ar1_*` and `plateau_null` scenarios
are generated from fixed internal seeds, so their rows are identical in both blocks; only the `factory` rows are new
data.

**Gates in the identification-safety evaluation.** `none`: report every estimate. `implied_null`: abstain when the
graph has no possibly-directed path (the default gate). `stability`: abstain when the graph agrees across
subsamples less than 80% of the time. `exogenous_setpoints`: setpoint treatments are declared exogenous by design (empty adjustment set) and estimated directly, bypassing graph-based identification.

## 3. Results

### 3.1 Discovery: adjacency and orientation

Seeds [42, 43, 44], config `config\simulator.yaml`.

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 0.98 | 0.65 | 0.65 | 0 | 26 (0) | 35/72 | 28/35 | 0.0039 | 37 |
| fzp_d05_tiers | 6 | 0.50 | 1.00 | 0.22 | 0 | 0 (0) | 42/72 | 35/42 | 0.0037 | 30 |
| fzp_d10 | 6 | 0.69 | 1.00 | 0.09 | 0 | 2 (1) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 0.69 | 1.00 | 0.57 | 3 | 0 (0) | 42/72 | 35/42 | 0.0037 | 30 |
| fzp_d20_tiers | 6 | 0.87 | 1.00 | 0.56 | 1 | 5 (0) | 37/72 | 30/37 | 0.0032 | 35 |
| kci400 | 6 | 0.94 | 0.41 | 0.00 | 0 | 79 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.94 | 0.41 | 0.33 | 0 | 79 (0) | 18/72 | 15/18 | 0.0033 | 54 |
| rcit_all_tiers | 6 | 0.97 | 0.57 | 0.48 | 0 | 63 (4) | 23/72 | 19/23 | 0.0037 | 49 |
Seeds [45, 46, 47, 48, 49], config `config\simulator.yaml`.

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 10 | 0.90 | 0.61 | 0.57 | 0 | 63 (5) | 53/120 | 40/53 | 0.0034 | 67 |
| fzp_d05_tiers | 10 | 0.50 | 1.00 | 0.22 | 0 | 0 (0) | 70/120 | 48/70 | 0.0034 | 50 |
| fzp_d10 | 10 | 0.68 | 1.00 | 0.12 | 1 | 10 (5) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 10 | 0.68 | 1.00 | 0.49 | 7 | 2 (1) | 70/120 | 48/70 | 0.0034 | 50 |
| fzp_d20_tiers | 10 | 0.84 | 1.00 | 0.54 | 2 | 15 (8) | 59/120 | 40/59 | 0.0032 | 61 |
| kci400 | 10 | 0.93 | 0.41 | 0.01 | 2 | 126 (2) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 10 | 0.93 | 0.41 | 0.32 | 3 | 122 (5) | 30/120 | 22/30 | 0.0027 | 90 |
| rcit_all_tiers | 10 | 0.94 | 0.56 | 0.51 | 0 | 79 (4) | 47/120 | 33/47 | 0.0031 | 73 |
Seeds [200, 201, 202, 203, 204], config `config\simulator.yaml`.

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 10 | 0.94 | 0.61 | 0.59 | 1 | 55 (2) | 55/120 | 29/55 | 0.0056 | 65 |
| fzp_d05_tiers | 10 | 0.49 | 1.00 | 0.22 | 1 | 0 (0) | 70/120 | 38/70 | 0.0054 | 50 |
| fzp_d10 | 10 | 0.68 | 1.00 | 0.07 | 2 | 11 (3) | 2/0 | 2/2 | 0.0005 | 0 |
| fzp_d10_tiers | 10 | 0.68 | 1.00 | 0.49 | 5 | 4 (0) | 68/120 | 36/68 | 0.0056 | 52 |
| fzp_d20_tiers | 10 | 0.86 | 1.00 | 0.57 | 0 | 10 (1) | 64/120 | 33/64 | 0.0050 | 56 |
| kci400 | 10 | 0.93 | 0.41 | 0.00 | 0 | 124 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 10 | 0.93 | 0.41 | 0.36 | 0 | 119 (0) | 33/120 | 18/33 | 0.0037 | 87 |
| rcit_all_tiers | 10 | 0.91 | 0.58 | 0.51 | 0 | 78 (2) | 48/120 | 28/48 | 0.0044 | 72 |

- **Default FCI/KCI on 400 rows is precise but incomplete.** Skeleton precision is 0.93–0.94 and recall 0.41, and
  essentially no edge is oriented (fully oriented rate 0.00–0.01). Setpoint tiers raise that to 0.32–0.36.
- **Orientation is what tiers supply, not what the data resolves.** The regime evaluation below shows directed-edge
  recall 0.00 in every window without tiers, so the low orientation rate is a discovery limit at this sample size,
  not an estimator fault.
- **Higher-power routes recover more, with a different risk.** `fzp_d05_tiers` has recall 1.00 but precision about
  0.50 (many extra edges, 22% fully oriented). `fzp_d10_tiers` and `fzp_d20_tiers` orient more edges (0.49–0.57) but
  produce **false definite ancestral claims**: `fzp_d10_tiers` made 3, 7 and 5 across the three result sets,
  `fzp_d20_tiers` 1, 2 and 0. `fzp_d05_tiers` made 0, 0 and 1.
- **`fzp_d10` on seeds 200–204 shows `2/0`:** two effects (`machine_load → vibration` and `machine_load → pressure`,
  seed 203, pre-shift) were estimated although the true PAG does not identify them. Both used a valid adjustment set
  and their intervals covered the oracle, but they rest on orientations the true PAG does not license. They are
  correct by luck, not by identification. In the same window this variant also made the 2 false definite claims
  (`coolant_flow --> coolant_setpoint`, `pressure --> vibration`).
- **Scenario B changes the ranking.** With noisier sensors the Fisher-Z variants other than `fzp_d05_tiers` reach precision
  0.97–1.00 and recall 0.89–1.00, and `kci400` recall rises to 0.65–0.67.

Seeds [42, 43, 44], config `config\scenarios\noisier_sensors.yaml`.

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 1.00 | 0.89 | 0.81 | 0 | 14 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| fzp_d05_tiers | 6 | 0.61 | 1.00 | 0.50 | 2 | 2 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| fzp_d10 | 6 | 1.00 | 1.00 | 0.06 | 0 | 1 (0) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 1.00 | 1.00 | 0.76 | 0 | 1 (0) | 41/72 | 17/41 | 0.0159 | 31 |
| fzp_d20_tiers | 6 | 1.00 | 0.89 | 0.81 | 0 | 14 (0) | 42/72 | 18/42 | 0.0161 | 30 |
| kci400 | 6 | 0.97 | 0.65 | 0.00 | 0 | 46 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.97 | 0.65 | 0.61 | 0 | 40 (4) | 33/72 | 14/33 | 0.0166 | 39 |
| rcit_all_tiers | 6 | 0.98 | 0.87 | 0.78 | 0 | 15 (0) | 42/72 | 18/42 | 0.0161 | 30 |
Seeds [200, 201, 202], config `config\scenarios\noisier_sensors.yaml`.

| variant | windows | skel. P | skel. R | fully oriented | false definite | false-ident. (non-null) | causal est. / identifiable | CI covers oracle | median \|rel err\| | false abstentions |
|---|---|---|---|---|---|---|---|---|---|---|
| fz_all_tiers | 6 | 0.98 | 0.89 | 0.78 | 0 | 16 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d05_tiers | 6 | 0.61 | 1.00 | 0.48 | 0 | 0 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d10 | 6 | 0.97 | 1.00 | 0.00 | 0 | 0 (0) | 0/0 | 0/0 | n/a | 0 |
| fzp_d10_tiers | 6 | 0.97 | 1.00 | 0.74 | 0 | 0 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| fzp_d20_tiers | 6 | 0.98 | 0.89 | 0.78 | 0 | 16 (0) | 42/72 | 13/42 | 0.0205 | 30 |
| kci400 | 6 | 0.95 | 0.67 | 0.02 | 0 | 38 (0) | 0/0 | 0/0 | n/a | 0 |
| kci400_tiers | 6 | 0.95 | 0.67 | 0.61 | 1 | 39 (2) | 34/72 | 13/34 | 0.0205 | 38 |
| rcit_all_tiers | 6 | 0.98 | 0.85 | 0.76 | 0 | 14 (0) | 42/72 | 13/42 | 0.0205 | 30 |

### 3.2 FCI/KCI against PC/Fisher-Z

| regime | algorithm / CI | tiers | skel. P | skel. R | fully oriented | false definite | runs |
|---|---|---|---|---|---|---|---|
| pre_shift | fci/kci | False | 0.81 | 0.41 | 0.00 | 0.00 | 3 |
| pre_shift | pc/fisherz | False | 1.00 | 0.67 | 0.00 | 0.00 | 3 |
| post_shift | fci/kci | False | 0.93 | 0.48 | 0.00 | 0.00 | 3 |
| post_shift | pc/fisherz | False | 1.00 | 0.72 | 0.00 | 0.00 | 3 |
| window | track | adjacency P | adjacency R | directed recall | correctly unresolved true edges | mis-oriented true edges | false direct temperature→failure | runs |
|---|---|---|---|---|---|---|---|---|
| pre_shift | fci_kci | 0.81 | 0.41 | 0.00 | 3.7 | 0.0 | 0.0 | 3 |
| pre_shift | pc_fisherz | 1.00 | 0.67 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |
| post_shift | fci_kci | 0.93 | 0.48 | 0.00 | 4.3 | 0.0 | 0.0 | 3 |
| post_shift | pc_fisherz | 1.00 | 0.72 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |
| full_transition | fci_kci | 1.00 | 0.41 | 0.00 | 3.7 | 0.0 | 0.0 | 3 |
| full_transition | pc_fisherz | 1.00 | 0.67 | 0.00 | 0.0 | 0.0 | 0.0 | 3 |

On 400 rows PC/Fisher-Z recovers more of the skeleton than FCI/KCI (recall 0.67–0.72 against 0.41–0.48) at equal or
higher precision (1.00 against 0.81–1.00). Neither orients any edge (directed-edge recall 0.00), and neither made a false
direct `temperature → failure` claim. What FCI keeps that PC does not is unresolved structure: it reports 3.7–4.3 true
edges as unresolved rather than forcing a direction, and PC reports none. PC/Fisher-Z assumes no hidden causes, which
Twinie cannot confirm, so it stays a comparison baseline. The two tracks use different variable sets (PC excludes
`failure`) and are not strictly comparable.

### 3.3 Effect error and interval coverage

Pooled over `discovery_reliability.json`, `discovery_reliability_heldout.json`, `validation/discovery_reliability_s200.json`.

| variant | identifiable in truth | recovered | false abstentions | discovery/identification (not identified from graph) | estimation (support / positivity) | estimation (other) | CI covers oracle |
|---|---|---|---|---|---|---|---|
| fz_all_tiers | 312 | 143 | 169 | 3 | 129 | 37 | 97/143 (68%) |
| fzp_d05_tiers | 312 | 182 | 130 | 130 | 0 | 0 | 121/182 (66%) |
| fzp_d10 | 0 | 2 | 0 | 0 | 0 | 0 | 2/2 (100%) |
| fzp_d10_tiers | 312 | 180 | 132 | 78 | 52 | 2 | 119/180 (66%) |
| fzp_d20_tiers | 312 | 160 | 152 | 55 | 79 | 18 | 103/160 (64%) |
| kci400 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| kci400_tiers | 312 | 81 | 231 | 18 | 142 | 71 | 55/81 (68%) |
| rcit_all_tiers | 312 | 118 | 194 | 13 | 125 | 56 | 80/118 (68%) |

When Twinie reports an effect, its **point estimate is close**: median absolute relative error is 0.3–0.6% in the
default scenario and about 1.6–2.1% in scenario B. Its **interval is too narrow**: pooled over 26 windows the 95%
interval covers the oracle contrast in 64–68% of estimated pairs for every route, and only 13 of 42 (31%) in
scenario B on the independent seeds. The end-to-end estimate should be read as accurate but over-confident.

**Bootstrap coverage in isolation** (a known-truth coverage test of the interval method itself):

Seeds 100–129, 200 synthetic reps, 200 bootstrap replicates.

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| ar1_causal | X->Y | auto | 200 | 0.885 | 0.995 | 0.516 | -0.016 |
| ar1_causal | X->Y | fixed200 | 200 | 0.890 | 1.000 | 0.529 | -0.016 |
| ar1_causal | X->Y | fixed50 | 200 | 0.890 | 0.995 | 0.502 | -0.016 |
| ar1_causal | X->Y | iid | 200 | 0.340 | 1.000 | 0.134 | -0.016 |
| ar1_null | X->Y | auto | 200 | 0.885 | 0.115 | 0.516 | -0.016 |
| ar1_null | X->Y | fixed200 | 200 | 0.890 | 0.110 | 0.529 | -0.016 |
| ar1_null | X->Y | fixed50 | 200 | 0.890 | 0.110 | 0.502 | -0.016 |
| ar1_null | X->Y | iid | 200 | 0.340 | 0.660 | 0.134 | -0.016 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | auto | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed50 | 30 | 0.867 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | iid | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.020 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.021 | -0.001 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.020 | -0.001 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed200 | 30 | 0.967 | 0.033 | 0.006 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed50 | 30 | 0.967 | 0.033 | 0.006 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | iid | 30 | 0.967 | 0.033 | 0.005 | -0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed50 | 30 | 0.900 | 0.100 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | iid | 30 | 0.867 | 0.133 | 0.005 | 0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.967 | 1.000 | 0.356 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.366 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.370 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.967 | 1.000 | 0.352 | -0.000 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.933 | 1.000 | 0.350 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.330 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.867 | 1.000 | 0.333 | 0.012 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.348 | 0.012 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | iid | 30 | 0.900 | 1.000 | 0.021 | -0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.021 | 0.000 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.020 | 0.000 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | auto | 30 | 0.867 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed200 | 30 | 0.800 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed50 | 30 | 0.767 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | iid | 30 | 0.800 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.867 | 1.000 | 0.106 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.833 | 1.000 | 0.105 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.106 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.867 | 1.000 | 0.104 | -0.031 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.800 | 1.000 | 0.179 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.767 | 1.000 | 0.166 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.767 | 1.000 | 0.173 | -0.037 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.833 | 1.000 | 0.182 | -0.037 |
| plateau_null | X->Y | auto | 200 | 0.800 | 0.200 | 1.801 | -0.044 |
| plateau_null | X->Y | fixed200 | 200 | 0.835 | 0.165 | 1.927 | -0.044 |
| plateau_null | X->Y | fixed50 | 200 | 0.705 | 0.295 | 1.534 | -0.044 |
| plateau_null | X->Y | iid | 200 | 0.190 | 0.810 | 0.285 | -0.044 |

On autocorrelated synthetic data the block bootstrap covers 0.885–0.890 (nominal 0.95) and the iid bootstrap only
0.34, so block resampling is necessary. On plateau-structured data coverage falls to 0.71–0.84. On the simulator
factory, coverage per estimand ranges from 0.77 to 0.97 on seeds 100–129, and from 0.73 to 1.00 on the independent
block (seeds 200–229):

Seeds 200–229, 200 synthetic reps, 200 bootstrap replicates.

| scenario | estimand | rule | n | coverage | CI excludes 0 | mean width | mean bias |
|---|---|---|---|---|---|---|---|
| ar1_causal | X->Y | auto | 200 | 0.885 | 0.995 | 0.516 | -0.016 |
| ar1_causal | X->Y | fixed200 | 200 | 0.890 | 1.000 | 0.529 | -0.016 |
| ar1_causal | X->Y | fixed50 | 200 | 0.890 | 0.995 | 0.502 | -0.016 |
| ar1_causal | X->Y | iid | 200 | 0.340 | 1.000 | 0.134 | -0.016 |
| ar1_null | X->Y | auto | 200 | 0.885 | 0.115 | 0.516 | -0.016 |
| ar1_null | X->Y | fixed200 | 200 | 0.890 | 0.110 | 0.529 | -0.016 |
| ar1_null | X->Y | fixed50 | 200 | 0.890 | 0.110 | 0.502 | -0.016 |
| ar1_null | X->Y | iid | 200 | 0.340 | 0.660 | 0.134 | -0.016 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | auto | 30 | 0.867 | 1.000 | 0.020 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.020 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | -0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.022 | 0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.022 | 0.000 |
| factory | coolant_flow->temperature\|['machine_load'] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | auto | 30 | 1.000 | 0.000 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | fixed50 | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (post_shift) | iid | 30 | 1.000 | 0.000 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | auto | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed200 | 30 | 0.933 | 0.067 | 0.005 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | fixed50 | 30 | 0.933 | 0.067 | 0.006 | 0.000 |
| factory | coolant_setpoint->machine_load_setpoint\|[] (pre_shift) | iid | 30 | 0.967 | 0.033 | 0.005 | 0.000 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | auto | 30 | 1.000 | 1.000 | 0.362 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.933 | 1.000 | 0.342 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.967 | 1.000 | 0.354 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.967 | 1.000 | 0.352 | 0.009 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.356 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.351 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.361 | 0.001 |
| factory | coolant_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.358 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | auto | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (post_shift) | iid | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed200 | 30 | 0.967 | 1.000 | 0.020 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | fixed50 | 30 | 0.933 | 1.000 | 0.021 | 0.001 |
| factory | machine_load->temperature\|['coolant_flow'] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.021 | 0.001 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | auto | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed200 | 30 | 0.767 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (post_shift) | iid | 30 | 0.833 | 1.000 | 0.012 | -0.003 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | auto | 30 | 0.967 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed200 | 30 | 0.900 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | fixed50 | 30 | 0.900 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->failure\|[] (pre_shift) | iid | 30 | 0.967 | 1.000 | 0.012 | -0.002 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | auto | 30 | 0.733 | 1.000 | 0.105 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed200 | 30 | 0.733 | 1.000 | 0.100 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | fixed50 | 30 | 0.733 | 1.000 | 0.105 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (post_shift) | iid | 30 | 0.733 | 1.000 | 0.104 | -0.036 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | auto | 30 | 0.900 | 1.000 | 0.173 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed200 | 30 | 0.867 | 1.000 | 0.165 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | fixed50 | 30 | 0.833 | 1.000 | 0.173 | -0.032 |
| factory | machine_load_setpoint->temperature\|[] (pre_shift) | iid | 30 | 0.933 | 1.000 | 0.173 | -0.032 |
| plateau_null | X->Y | auto | 200 | 0.800 | 0.200 | 1.801 | -0.044 |
| plateau_null | X->Y | fixed200 | 200 | 0.835 | 0.165 | 1.927 | -0.044 |
| plateau_null | X->Y | fixed50 | 200 | 0.705 | 0.295 | 1.534 | -0.044 |
| plateau_null | X->Y | iid | 200 | 0.190 | 0.810 | 0.285 | -0.044 |

**End-to-end effect evaluation** on the default route (FCI/KCI, no setpoint tiers, observation seed 42; 8 cases:
two setpoints × two outcomes × two regimes):

fci/kci, obs seed 42, 10 oracle repeats. Counts: {'total_evaluations': 8, 'estimated': 0, 'identification_abstentions': 1, 'estimator_abstentions': 7}.

| regime | treatment → outcome | outcome | identification | estimate / oracle | reason |
|---|---|---|---|---|---|
| pre_shift | machine_load_setpoint → temperature | IDENTIFICATION_ABSTENTION | UNSUPPORTED | — | Non-amenable causal path machine_load_setpoint -> machine_load -> pressure -> temperature: first edge (machine |
| pre_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.915, baseline=0.649). |
| pre_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| pre_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| post_shift | machine_load_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.913, baseline=0.656). |
| post_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | The identified graph has no possibly-directed path from machine_load_setpoint to failure, so it implies a zero |
| post_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |
| post_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |
fci/kci, obs seed 42, 10 oracle repeats. Counts: {'total_evaluations': 8, 'estimated': 1, 'identification_abstentions': 1, 'estimator_abstentions': 6}.

| regime | treatment → outcome | outcome | identification | estimate / oracle | reason |
|---|---|---|---|---|---|
| pre_shift | machine_load_setpoint → temperature | IDENTIFICATION_ABSTENTION | UNSUPPORTED | — | Non-amenable causal path machine_load_setpoint -> machine_load -> pressure -> temperature: first edge (machine |
| pre_shift | machine_load_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.915, baseline=0.649). |
| pre_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| pre_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (22.024513514884507) is outside observed treatment range [10.052945578506083, 34.998 |
| post_shift | machine_load_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Conditional-support extrapolation fraction exceeded threshold 0.25 (target=0.913, baseline=0.656). |
| post_shift | machine_load_setpoint → failure | ESTIMATED | IDENTIFIED | -0.049 / -0.049 |  |
| post_shift | coolant_setpoint → temperature | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |
| post_shift | coolant_setpoint → failure | ESTIMATOR_ABSTENTION | IDENTIFIED | — | Target (38.0) or baseline (23.420495160787763) is outside observed treatment range [10.485344509986053, 34.554 |

With the default gate Twinie estimated **0 of 8** effects. With the gate off it estimated 1 (post-shift
`machine_load_setpoint → failure`, −0.049 against an oracle of −0.049), which the gate had abstained on because the
discovered graph has no possibly-directed path between them. The other abstentions are four contrasts whose target
value (38.0 for the coolant setpoint) lies outside the observed treatment range (about 10–35), two conditional-support
failures, and one non-amenable path. These are correct refusals: the estimator declines to extrapolate. It is one seed
and eight cases, so it shows the behaviour, not a rate. The router's recommended route (not this default) is what
estimates in the app; compare §3.1.

### 3.4 Invalid adjustment sets and false causal claims

Seeds [42, 43, 44], stability seeds [43, 44, 45, 46].

| variant | gate | false identifications | null-pair false causal claims | estimates w/ invalid Z | oracle-causal abstained | oracle CI covers truth | oracle mean \|err\| |
|---|---|---|---|---|---|---|---|
| fci_kci_400 | none | 79/260 | 19/252 | 40 | 16/18 | 2/2 | 0.0010 |
| fci_kci_400 | implied_null | 79/260 | 0/252 | 19 | 18/18 | 0/0 | n/a |
| fci_kci_400 | stability | 79/260 | 0/252 | 7 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | none | 79/302 | 43/252 | 55 | 2/18 | 12/16 | 0.0337 |
| fci_kci_400_tiers | implied_null | 79/302 | 0/252 | 15 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | exogenous_setpoints | 79/302 | 7/252 | 15 | 0/18 | 14/18 | 0.0441 |
| fci_rcit_all_rows | none | 43/219 | 10/252 | 21 | 16/18 | 2/2 | 0.0202 |
| fci_rcit_all_rows | implied_null | 43/219 | 0/252 | 10 | 18/18 | 0/0 | n/a |
Seeds [200, 201, 202], stability seeds [203, 204, 205, 206].

| variant | gate | false identifications | null-pair false causal claims | estimates w/ invalid Z | oracle-causal abstained | oracle CI covers truth | oracle mean \|err\| |
|---|---|---|---|---|---|---|---|
| fci_kci_400 | none | 80/256 | 21/252 | 34 | 15/18 | 2/3 | 0.0188 |
| fci_kci_400 | implied_null | 80/256 | 0/252 | 16 | 18/18 | 0/0 | n/a |
| fci_kci_400 | stability | 80/256 | 0/252 | 2 | 18/18 | 0/0 | n/a |
| fci_kci_400_tiers | none | 79/297 | 37/252 | 43 | 2/18 | 14/16 | 0.0197 |
| fci_kci_400_tiers | implied_null | 79/297 | 0/252 | 13 | 16/18 | 1/2 | 0.0383 |
| fci_kci_400_tiers | exogenous_setpoints | 79/297 | 6/252 | 13 | 0/18 | 15/18 | 0.0348 |
| fci_rcit_all_rows | none | 47/204 | 9/252 | 19 | 18/18 | 0/0 | n/a |
| fci_rcit_all_rows | implied_null | 47/204 | 0/252 | 13 | 18/18 | 0/0 | n/a |

- **Identification alone is not safe.** For `fci_kci_400` 79 of 260 identifications (30%, and 80 of 256 on the
  independent seeds) use an adjustment set that is invalid in the true graph. With tiers, 79 of 302 (26%). This is
  not reduced by any gate here, because the gates act on estimates, not identifications.
- **The implied-null gate removes null-pair false claims.** On truly null pairs, ungated estimates whose interval
  excludes zero were 19/252 (`fci_kci_400`), 43/252 (`fci_kci_400_tiers`) and 10/252 (RCIT) on seeds 42–44, and 21, 37 and 9 on the
  independent seeds. With the implied-null gate they were 0/252 in every row, on both seed sets.
- **That safety has a price.** The same gate abstained on 18 of 18 oracle-causal pairs for `fci_kci_400` and 16–18 of
  18 with tiers. The exogenous-setpoints gate abstains on none of them (0/18) and estimates 14–15 of them with the
  interval covering the oracle, but lets 6–7 of 252 null pairs through.
- **Invalid adjustment sets still produce estimates.** Even with the implied-null gate, 10–19 estimates use an invalid
  adjustment set (`fci_kci_400` 19 and 16, tiers 15 and 13, RCIT 10 and 13). This is the largest unmitigated risk in the evaluation.
- The router's recommended `fzp_d05_tiers` route produced **0 invalid adjustment sets in the 26 default-scenario
  windows**, and 2 in the 6 scenario-B windows on seeds 42–44 (both on implied-null pairs; 0 on seeds 200–202) (§3.1).

### 3.5 Regime and boundary handling

| scenario | method | assessed | flagged difference | true diff. | CI covers truth | mean \|err\| |
|---|---|---|---|---|---|---|
| sim_degradation_0.85 | conditional | 20/20 | 0 | 0.00 | 20/20 | 0.0048 |
| sim_degradation_0.85 | marginal | 20/20 | 0 | 0.00 | 20/20 | 0.0623 |
| sim_degradation_0.85 | conditional_iid | 20/20 | 1 | 0.00 | 19/20 | 0.0048 |
| sim_degradation_0.75 | conditional | 20/20 | 20 | 0.10 | 20/20 | 0.0048 |
| sim_degradation_0.75 | marginal | 20/20 | 4 | 0.10 | 20/20 | 0.0623 |
| sim_degradation_0.75 | conditional_iid | 20/20 | 20 | 0.10 | 19/20 | 0.0048 |
| sim_degradation_0.65 | conditional | 20/20 | 20 | 0.20 | 20/20 | 0.0048 |
| sim_degradation_0.65 | marginal | 20/20 | 11 | 0.20 | 20/20 | 0.0623 |
| sim_degradation_0.65 | conditional_iid | 20/20 | 20 | 0.20 | 19/20 | 0.0048 |
| sim_degradation_0.45 | conditional | 20/20 | 20 | 0.40 | 20/20 | 0.0048 |
| sim_degradation_0.45 | marginal | 20/20 | 20 | 0.40 | 20/20 | 0.0623 |
| sim_degradation_0.45 | conditional_iid | 20/20 | 20 | 0.40 | 19/20 | 0.0048 |
| composition | conditional | 20/20 | 0 | 0.00 | 20/20 | 0.0201 |
| composition | marginal | 20/20 | 20 | 0.00 | 0/20 | 2.4831 |
| composition | conditional_iid | 20/20 | 0 | 0.00 | 20/20 | 0.0201 |
| autocorrelated | conditional | 20/20 | 3 | 0.00 | 17/20 | 0.0444 |
| autocorrelated | marginal | 20/20 | 3 | 0.00 | 17/20 | 0.0843 |
| autocorrelated | conditional_iid | 20/20 | 13 | 0.00 | 7/20 | 0.0444 |
| curved | conditional | 20/20 | 20 | n/a | — | n/a |
| curved | marginal | 20/20 | 19 | n/a | — | n/a |
| curved | conditional_iid | 20/20 | 20 | n/a | — | n/a |
| small_120_rows | conditional | 0/20 | 0 | n/a | — | n/a |
| small_120_rows | marginal | 0/20 | 0 | n/a | — | n/a |
| small_120_rows | conditional_iid | 0/20 | 0 | n/a | — | n/a |

The conditional-slope diagnostic is the regime-change evidence on the Results page. It flags a change in the
treatment→outcome slope between windows: 20/20 for true differences of 0.10, 0.20 and 0.40, and 0/20 when the true
difference is 0. Its failure cases:

- **A marginal comparison is fooled by composition changes.** In the `composition` scenario the marginal method
  flags 20/20 with no true difference (and covers the truth 0/20), while the conditional method flags 0/20.
- **Autocorrelation inflates false flags** if rows are treated as independent: 13/20 flagged with the iid method
  against 3/20 with the block method, and interval coverage 7/20 against 17/20.
- **Too little data abstains**: with 120 rows per window, 0/20 runs could be assessed (INSUFFICIENT_DATA).
- **Curved relationships** are flagged 20/20 even though a single "true difference" is undefined; the report states
  that a window difference is evidence the relationship differs, not proof a mechanism changed.

Regime boundaries: a window that crosses a caller-supplied boundary is labelled so, and with no boundary supplied the
report says the assessment is unavailable (covered by `tests/test_boundary_evidence.py`; this is a software property,
not a statistical result). The estimator refuses without explicit single-regime confirmation. In the effect
evaluation both regimes are evaluated as separate windows, and the within-window regime check reported
`CHANGE_DETECTED` for both (two distribution changes and no relationship change in each).

### 3.6 Gate isolation

Summary {'mean_absolute_error': 0.11897614142143098, 'n_abstained': 2, 'n_cases': 3, 'n_estimated': 1}.

| case | outcome | estimate / oracle | reason |
|---|---|---|---|
| gate_valid_estimate_machine_load_to_temperature | ESTIMATED | -22.976 / -22.857 |  |
| gate_support_abstention_coolant_to_temperature | ESTIMATOR_ABSTENTION | — | Target (38.0) or baseline (30.55914800837651) is outside observed treatment range [13.039893034568767, 33.5266 |
| gate_stationarity_withheld_machine_load_to_temperature | ESTIMATOR_ABSTENTION | — | Single-regime stationarity must be explicitly confirmed (single_regime_confirmed=True). |

These hand-built PAGs test the estimator's gates, not discovery. One fixture produced an estimate (absolute error
0.119) and two produced labelled abstentions (out-of-support target, stationarity withheld). They do not demonstrate
graph recovery and one estimate is a fixture check, not evidence of recovery.

### 3.7 Routing policy

`results/validation/routing_decisions.md` scores the adaptive router against a fixed baseline on 17 hand-written
scenarios: 17/17 correct for adaptive against 10/17 for fixed, with 0 unsafe recommendations against 1, and 5/5
correct abstentions against 2/5. This is **policy conformance**, not statistical accuracy: the expected answer is
written by the same authors as the policy.

## 4. Failure attribution by stage

| Stage | What fails | Evidence |
|---|---|---|
| **Data quality** | Not a failure source in this evaluation: simulated windows are clean. Too few rows is handled by abstention. | §3.5 (120 rows: INSUFFICIENT_DATA) |
| **Discovery** | Low recall on the default route (0.41 at 400 rows), no orientation without tiers, and an over-dense graph (precision 0.50) on the high-recall route. This drives most false abstentions on `fzp_d05_tiers` (130 of 130 are "not identified from the discovered graph"). | §3.1, §3.2, §3.3 pooled table |
| **Identification** | 26–31% of identifications use an adjustment set invalid in the true graph on the default routes; false definite ancestral claims on the power-guard routes. | §3.4, §3.1 |
| **Estimation** | Support/positivity refusals cause most false abstentions on the default and RCIT routes (for `kci400_tiers`, 142 of 231); intervals cover the oracle only 64–68% of the time. | §3.3 |
| **Assumptions** | Tier orientation and the exogenous-setpoints gate depend on an assumption Twinie cannot verify; when it holds in the simulator it recovers effects, and 6–7/252 null pairs still pass. | §3.4 |

## 5. Failure cases to know about

1. The default end-to-end route estimates 0 of 8 effects (one seed).
2. Interval coverage is 64–68% pooled and 31% in scenario B, against a nominal 95%.
3. Invalid adjustment sets are identified for 26–31% of identifications on the default routes and still reach
   estimates after the implied-null gate.
4. `fzp_d10_tiers` makes false definite ancestral claims (3, 7 and 5 across the three result sets), and `fzp_d10`
   without tiers estimated two effects the true PAG does not identify (correct by luck, §3.1).
5. The RCIT route is experimental and has non-zero false non-null identifications (4 in seeds 42–44).
6. The marginal slope comparison flags composition changes as relationship changes; Twinie uses the conditional one.

## 6. Limitations

- **Synthetic only.** One simulator, one graph, linear-Gaussian-like structure with a regime shift, and one
  noisier-sensor variant. Nothing here transfers to real plants, whose structure, noise, missingness, drift and hidden
  confounding are unknown.
- Seed blocks are independent of each other, but the scenarios share one factory design, so they test seed
  variability and one parameter change, not a different plant.
- The effect-level oracle exists only for setpoint treatments on temperature and failure, so effect error covers
  those estimands.
- The end-to-end effect evaluation is a single seed and eight cases.
- Runtimes in the JSON files were recorded while other work shared the machine and are not benchmarks.
- Gates and the router were tuned against this simulator's earlier results; held-out and independent seeds reduce but
  do not remove the risk of fitting to it.

## 7. Reproduction

Run from the repository root with the development environment installed (`pip install -e ".[dev,api]"`). The full set
takes about two hours and is memory-hungry; the steps run sequentially.

```bash
bash scripts/reproduce_validation.sh        # PY=.venv/bin/python on macOS/Linux
python scripts/summarize_validation.py      # renders every table in this report from the JSON files
python scripts/evaluate_routing.py > results/validation/routing_decisions.md
```

Single steps, for example:

```bash
python scripts/evaluate_effects.py                                   # end-to-end, gate on
python -m twinie.evaluation.identification_safety --seeds 42 43 44 --stability-seeds 43 44 45 46 --out results/identification_safety.json
python -m twinie.evaluation.discovery_reliability --seeds 45 46 47 48 49 --out results/discovery_reliability_heldout.json
```

The simulator, the oracle and all random streams are seeded, so a re-run reproduces these numbers on the same
dependency versions (`requirements-lock.txt`); wall-clock times differ.
