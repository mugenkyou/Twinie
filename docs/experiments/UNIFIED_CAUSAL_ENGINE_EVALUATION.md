# Unified causal engine evaluation

The experiment measured observed-row counterfactual error on synthetic equations with known disturbances. It compared the new model selection path with a fixed additive linear regression fit to the same non-reference rows. Twinie's native population estimator has a different estimand, so its output was not used as an observed-row baseline.

## Protocol

- Generate 600 rows per run with `scenario` in `tests/test_counterfactual.py`. Run each form for 30 seeds, 40 through 69. Test fixtures use seed 9. In the non-null scenarios, `z` affects both `x` and `y` and is included in the adjustment set.
- Hold out row 0 from every fit. Use an 80/20 training and validation split of the other rows to select the response form. Freeze the selection rule and training knots, then refit on the 599 non-reference rows. Set the reference treatment to −0.35 and compare with the intervention at 0.65 using the same disturbance.
- For the fixed linear baseline, fit an intercept, `x` and `z` to the 599 non-reference rows and apply the change in predictions to the observed reference outcome. For the selected model, use model-conditional intervals from 199 pairs bootstrap draws.
- Score absolute error against the equation's known counterfactual and count interval hits among reported scenarios. Runs used Windows, Python 3.13 and one OpenBLAS thread. This experiment isolates functional-form fitting with a stipulated upstream support gate. Regression tests separately exercise native discovery, identification, estimator support, persistence and transport.

## Final nonlinear comparison

Baseline (v1) and reviewed (v2) fits used the same observations, 30 seeds, reference row, partition seed, thresholds, and conditional bootstrap. Each candidate uses an intercept, treatment and linear adjustment variables. V2 adds squared standardized treatment as one candidate. Scaling and hinge knots come solely from the 479 training rows. Validation ranks forms on the other 120 rows. The best nonlinear form still needs a 10% RMSE improvement over linear, and the selected form needs a 10% improvement over the intercept-only predictor. The selected form is refit using all 599 non-reference rows. The actual observed outcome for row 0 enters only the disturbance-abduction step. A test shifts it by 1,000 and verifies that selection, diagnostics and interval width are unaffected.

| True response | V1 selections | V2 selections | V1 MAE | V2 MAE | V1 interval hits | V2 interval hits |
|---|---|---|---:|---:|---:|---:|
| Linear | 30 linear | 30 linear | 0.0110 | 0.0110 | 28/30 | 28/30 |
| Hinge | 30 hinge | 30 hinge | 0.0204 | 0.0204 | 27/30 | 27/30 |
| Quadratic | 30 hinge | 30 quadratic | 0.1079 | 0.0115 | 10/30 | 28/30 |
| No treatment or adjustment signal | 30 abstentions | 30 abstentions | — | — | — | — |

| True response | Linear validation RMSE | Hinge validation RMSE | Quadratic validation RMSE |
|---|---:|---:|---:|
| Linear | 0.2030 | 0.2034 | 0.2030 |
| Hinge | 1.3032 | 0.2134 | 0.4103 |
| Quadratic | 3.0169 | 0.3196 | 0.2030 |
| No treatment or adjustment signal | 0.2030 | 0.2034 | 0.2030 |

V1 had only a straight line and a piecewise-linear hinge basis. On true quadratic data the hinge approximated the curvature better than the line in every run, so it won under the existing rule. Approximation bias still affected the observed-row contrast and the fixed-form interval excluded that bias. On the same data the quadratic candidate improved held-out RMSE, reduced point error, and raised coverage. These comparisons support adding the candidate while retaining the selection thresholds and uncertainty method. Coverage of 28/30 in these trials does not establish calibration at 95% across response shapes.

### Model-selection uncertainty sensitivity

As a sensitivity check, draw 199 bootstrap replicates per seed, independently resampling within the original training and validation partitions (seed `91000 + scenario_seed`). Each replicate refits the preprocessing on resampled training rows, repeats model selection on the resampled validation rows, and refits the selected form to the union before calculating the row-0 contrast. This preserves separation between training and validation and excludes the reference observation from all fits. Compare its percentile interval to the fixed-form production interval.

| True response | Fixed-form hits | Reselection hits | Fixed-form mean width | Reselection mean width | Seeds with switching |
|---|---:|---:|---:|---:|---:|
| Linear | 28/30 | 28/30 | 0.054 | 0.054 | 0/30 |
| Hinge | 27/30 | 29/30 | 0.085 | 0.134 | 0/30 |
| Quadratic | 28/30 | 28/30 | 0.060 | 0.060 | 1/30 |
| Mixed hinge and quadratic | 3/30 | 28/30 | 0.082 | 0.264 | 30/30 |

The supplemental mixed response uses `0.4 * y_hinge + 0.6 * y_quadratic` on the same features and disturbances. Its point-selection frequencies were 21 quadratic and 9 hinge, with MAE 0.0805. Mean validation RMSE was 0.2474 for quadratic and 0.2540 for hinge. Across the 5,970 bootstrap draws quadratic was selected 4,071 times and hinge 1,899 times. The pure-form runs were stable, while the mixed run demonstrates material underestimation when competing forms fit similarly. Hinge widths can also change when knots are refit even if the form never switches.

A paired check on the mixed scenario held the initially selected form fixed while still refitting scaling and knots on exactly the same resamples. Coverage was 9/30 (mean width 0.151) with the form locked and 28/30 (mean width 0.264) with reselection. This separates the effect of allowing the form to change from the change in the resampling and preprocessing procedure.

The production interval remains conditional on the selected form, preprocessing and knots. Reselection is a sensitivity experiment, with no claim of general post-selection calibration. Neither interval accounts for arbitrary misspecification, hidden confounding, serial dependence or violations of invariant disturbance. All data in these experiments are synthetic. Industrial validation remains outside this evidence.

## Native engine regression measurements

The final review reran `twinie.evaluation.discovery_reliability.run` with `config/simulator.yaml`, both regimes, a fixed block rule and 40 bootstrap draws. The FCI/KCI 400-row run used seeds 42–44. The power-guarded Fisher-Z run with declared simulator setpoint tiers used seed 42. The scientific metrics reproduced the previous runs. Wall times were measured alongside other checks.

| Configuration | Skeleton F1 | Fully oriented | False definite ancestry claims | Skeleton Jaccard across windows | Formally identified pairs | Causal estimates reported | Causal intervals covering oracle | Median absolute relative error | Mean discovery time per window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FCI/KCI, 400 rows | 0.568 | 0% | 0 | 0.693 | 260/336 | 0 | — | — | 10.15 s |
| FCI/power-guarded Fisher-Z, tiers | 0.667 | 22.2% | 0 | 1.000 | 54/112 | 14 | 8/14 | 0.394% | 1.36 s |

All 260 formal identifications under the 400-row configuration were graph-implied nulls. Of the 46 estimates it reported, 17 used adjustment sets that were invalid under the simulator's true graph. Its default gate reduced null claims with intervals excluding zero from 21 to zero. The tiered configuration recovered 14 of 24 oracle-identifiable effects, leaving 10 discovery-stage abstentions, and reported no invalid adjustment sets. Orientation completeness and false definite ancestry are reported separately.

Intervention screening ranks supplied single-variable candidates against declared bounds, step and direction constraints, and the conservative interval endpoint. Its 12 tests exercise feasible and infeasible targets, undeclared controls, unsupported effects and recorded human decisions. The audit found no optimizer to transfer from the reference checkout.

## Result contracts

- Native estimates with an interval carry `OBSERVATIONALLY_IDENTIFIED` on observed uploads and `SIMULATOR_ONLY` on known synthetic lineage. Unsupported estimates carry `UNSUPPORTED_EFFECT`. The existing numerical diagnostic output is preserved if the native estimator returns a point without an interval. Old persisted estimates may have no evidence label.
- `POST /api/counterfactuals` and MCP `fit_counterfactual` require a registered estimate ID, a zero-based row and explicit structural-assumption confirmation. Success carries `MODEL_BASED_COUNTERFACTUAL`; abstention carries `UNSUPPORTED_EFFECT` with a reason. The result records whether the fitting data is synthetic. Reload via `GET /api/counterfactuals/{counterfactual_id}` or MCP `get_counterfactual`.
- Paired factory simulations carry `SIMULATOR_ONLY`, the simulator identity and version, the configuration, the actual seed and the realized sample count. Recommendation records retain their existing method tier and report the selected candidate's evidence class separately. The recommendation path cannot consume a counterfactual result as an identified estimate.

## Final verification

The final Python run passed 430 tests. The first run had one failure in the REST/MCP test fixture because it attempted to assign to a read-only property. The fixture was corrected and the complete suite reran successfully, including the legacy-record check. The remaining warning is Starlette's `httpx` test-client deprecation.

TypeScript type checking and 47 Vitest tests passed. Playwright passed 13 scenarios and skipped the opt-in screenshot capture. Both discovery reliability runs and the 30-seed counterfactual comparisons completed.
