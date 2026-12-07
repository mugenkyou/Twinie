---
description: Verified limitations of Twinie as of the audit.
---
# Known limitations

Sources: `PROGRESS.md` (checked 2026-12-09), code comments, result files. Nothing here is speculation about future behaviour.

## Scientific

- All evidence is synthetic and covers one simulated structure ([Benchmark limitations](benchmark-limitations.md)).
- Discovery assumes one homogeneous regime per window; regime monitoring is heuristic and uncorrected for multiple comparisons ([Drift detection](drift-detection.md)).
- The default KCI configuration recovered 4 of 9 true links and missed every link into `temperature` in the reported run, so the effect estimate abstains by default. The likely cause (setpoint-tracking copies hiding each variable's own effect) is **not proven**.
- The power-aware Fisher-Z variant adds extra links: 9 extra at 5,000 rows, and every possible adjacency at 400 to 2,000 rows.
- Setpoint background knowledge supplies the orientation of seven arrows; they are not learned from data. It works only for `machine_load_setpoint` and `coolant_setpoint`.
- Interval coverage is not calibrated to nominal levels in the experiments reported.
- Hypothesis `confidence` is always `None` by design.

## Product

- The dashboard accepts only the eight factory column names; the API has a `generic` mode the app does not use.
- A page refresh clears the dashboard workspace.
- The Investigation Copilot is off unless `GEMINI_API_KEY` is set on the API server.
- Overview averages in the dashboard use every 10th row.
- The API has no authentication and must run with one worker.
- The MCP server supports stdio only.

## Testing state

See [Testing](testing.md): the last full run recorded for this site had 2 failures in `tests/test_mcp_server.py`.
