| Scenario | Condition | Expected | Fixed | Adaptive |
|---|---|---|---|---|
| clean_exogeneity_confirmed | baseline | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| clean_no_exogeneity | unconfirmed assumption | fci_kci | fci_kci ✓ | fci_kci ✓ |
| quality_not_assessed | data quality | no recommendation | none ✓ | none ✓ |
| quality_failed | data quality | no recommendation | none ✓ | none ✓ |
| quality_warning | data quality | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| spans_regime_change | regime change | no recommendation | fci_power_tiers ✗ UNSAFE: recommended past a safety gate (claims support) | none ✓ |
| regime_not_checked | regime change | fci_power_tiers | fci_power_tiers ✓ (claims support) | fci_power_tiers ✓ |
| real_data_exogeneity_confirmed | evidence not comparable | fci_kci | fci_power_tiers ✗ (claims support) | fci_kci ✓ |
| small_synthetic_window | evidence not comparable | fci_kci | fci_power_tiers ✗ (claims support) | fci_kci ✓ |
| no_setpoint_columns | unsupported configuration | fci_kci | fci_kci ✓ (claims support) | fci_kci ✓ |
| too_few_rows | data sufficiency | no recommendation | fci_power_tiers ✗ (claims support) | none ✓ |
| rare_failures | data sufficiency | no recommendation | fci_power_tiers ✗ (claims support) | none ✓ |
| kci_subsample_starves_failures | unsupported configuration | fci_power | fci_kci ✗ (claims support) | fci_power ✓ |
| memory_contradictory | contradictory memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| memory_unavailable | missing memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| memory_empty | missing memory | fci_power_tiers | fci_power_tiers ✓ | fci_power_tiers ✓ |
| previous_insufficient_data | routing history | fci_kci | fci_power_tiers ✗ | fci_kci ✓ |

| Metric | Fixed | Adaptive |
|---|---|---|
| Correct decisions | 10 / 17 | 17 / 17 |
| Unsafe recommendations | 1 | 0 |
| Support claimed without applicable evidence | 8 | 0 |
| Correct abstentions | 2 / 5 | 5 / 5 |
| Unneeded abstentions | 0 | 0 |
| Asked for the missing assumption | 0 / 2 | 2 / 2 |
| Deterministic (and memory-invariant for adaptive) | 17 / 17 | 17 / 17 |
