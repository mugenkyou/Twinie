# Twinie: application audit

> Dated snapshot. The test counts below are from when this audit ran and are not updated; CI runs the current suites.

Scope of this pass: frontend (React/TypeScript), REST API behaviour under invalid and hostile input, state consistency, and the
existing Python, unit and browser suites. It is **not** a line-by-line re-audit of the statistical engine.
Layout checks were desktop only, by request (no tablet or mobile).

## Executive summary
No server errors (HTTP 500) or tracebacks appeared in the API log during testing. The backend validates inputs well. The defects
found were in the frontend: stale state across dataset switches, unguarded async responses, silent input coercion, vague
validation messages, and an empty dataset list after a refresh. All are fixed with regression tests. The API tests exercised
only malformed, oversized and out-of-range input, not authentication, because Twinie has none (prototype limitation).

## Findings
| ID | Sev | Module | Finding | Root cause | Fix | Regression test |
|----|-----|--------|---------|-----------|-----|-----------------|
| F1 | MEDIUM | Discovery page | A routing recommendation, and its acceptance, stayed on screen after selecting another dataset; the old decision id was then sent with the new dataset (backend rejected it: "made for another dataset") | Route/accept state not reset when the dataset changes | State cleared on dataset change | `audit.test.tsx` "drops the routing recommendation..." |
| F2 | MEDIUM | Telemetry, Overview, Graph, Intervention | A slow response for a dataset the user had left could overwrite the current dataset's preview or range | Async effects without cancellation | `alive` guard in each effect cleanup | Covered by existing suites; no dedicated race test |
| F3 | MEDIUM | Telemetry | Non-numeric simulator seed became `null` and silently used the config default | `Number("abc")` is NaN, serialised as null | Seed and sample count validated; visible error | `audit.test.tsx` "rejects an invalid simulator seed" |
| F4 | LOW | API client | 422 messages omitted the field name ("Input should be >= 0") | Only `msg` was kept | Field path prefixed ("seed: ...") | `audit.test.tsx` "names the offending field" |
| F5 | MEDIUM | App shell | After a browser refresh the Telemetry list was empty although the API still held the datasets | Session state is in memory only | Shell lists API datasets at start without selecting one | e2e "a browser refresh keeps the API's datasets selectable" |

## Verified as already correct (API, live probes)
Simulator sample_count above 100000 and negative seed (422); malformed JSON (422); path-traversal ids (404); negative or huge `limit`
(400); empty, non-numeric and one-row CSV (400 or a later clear rejection); window end before start, beyond the data, negative start
(422/400); empty regime window (400); discovery on a one-row or unknown dataset (400/404); a routing decision from another dataset
(400); estimate with unknown artifacts (404). No CORS headers are sent, so cross-origin browsers are refused by default.
Upload size is capped (`TWINIE_MAX_UPLOAD_MB`, default 25).

## Scientific audit
Not re-audited here. The engine is covered by the existing Python suite and the validation harnesses from earlier work, whose
documented limitations still stand and are **not** claimed fixed: false causal claims from weak adjacencies and tier orientation,
confidence-interval undercoverage, nonlinear outcome misspecification, non-setpoint treatments not identified, and conditional-slope
coverage under strong autocorrelation. All validation is on synthetic simulator data.
Behaviour verified end to end in the browser: an unidentified pair (temperature to failure) blocks estimation and shows an
abstention, and the saved record is a read-only snapshot with an integrity check.

## Testing results (this machine, Windows)
- `pytest -q`: 257 passed.
- `npx vitest run`: 31 passed (5 files).
- `npx tsc -b` and `npm run build`: pass.
- `npx playwright test`: 9 passed (full workflow, abstention, invalid CSV, unified investigation, all pages overflow-free at 1600 and 1366 px, chart selection, minimap, sample data, graph re-run, refresh).
- API log after the runs: 0 tracebacks, no 500 responses.

## Not done / blockers
- No linter is configured (no ESLint config in the frontend; `ruff` not installed). TypeScript strict checks pass instead.
- No CI configuration exists in the repository.
- Performance was not measured. Preview charts use a strided sample (labelled in the UI); analysis always uses the real rows.
- Tablet and mobile layouts were intentionally not tested.
- No authentication or rate limiting: existing prototype limitation, so do not expose the API publicly.
- Windows-only run; other platforms untested.

## Status
- Fixed and verified: F1, F3, F4, F5.
- Fixed, not separately race-tested: F2.
- Existing known limitations: the scientific items above, no authentication.
- Not tested: tablet/mobile, large-dataset performance, non-Windows platforms.
