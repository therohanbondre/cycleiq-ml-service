# CycleIQ — Analysis Progress & Event System Test Report

## Implementation summary
- `events.js` (new): centralized `updateScannerStatus(eventCode, details)`
  manager with the full mandated event structure, priority array + resolver,
  400 ms live-frame debounce (immediate commit for red/grey/purple),
  duplicate-message and toast-dedupe suppression, contextual action buttons,
  guide/status colour + icon application, capture-button mirroring, and the
  honest backend `error_type → eventCode` mapping.
- `scanner-state.js`: every live validation failure now carries its event code
  and routes through the manager; STABILIZING and READY_TO_CAPTURE are the
  only live success events; capture permission continues to be revoked
  instantly on failure, independent of UI debouncing.
- `app.js`: camera lifecycle events; CAPTURING → IMAGE_CAPTURED →
  CAPTURE_VALIDATING → IMAGE_PREPROCESSING → UPLOADING → BACKEND_PROCESSING →
  RESULT_READY progression on real pipeline stages; CAPTURE_VALIDATION_FAILED /
  CAPTURE_FAILED / API_TIMEOUT / NETWORK_OFFLINE / BACKEND_UNAVAILABLE /
  INVALID_API_RESPONSE / SIGNAL_MEASUREMENT_FAILED / CALIBRATION_UNAVAILABLE /
  ANALYSIS_CANCELLED terminal events; elapsed-time tracker (5 s / 15 s / 30 s),
  60 s request deadline, Cancel (AbortController), Retry (resubmits the stored
  validated blob) and Retake (fresh session) actions; stale-response guard
  discards late results by scan ID; no fabricated intermediate backend stages.
- `index.html`: loads `events.js` before state/app scripts; aria-live status
  region; ten-step Help guide; assay reading-time guidance explicitly not
  invented.
- `style.css`: event colour classes for guide/status, action button, elapsed
  timer, cancel button, capture-disabled styling, small-screen typography.

## Tests added
- `cycleiq-web/tests/unit/test_event_system_unit.js` — 60+ distinct checks
  (definition existence, exact mandated copy, capture/calculation policy,
  colour/severity consistency, icons, priority resolution, debounce and
  duplicate suppression, real-path wiring for 20 scanner-state and 21 app.js
  event codes, slow-analysis thresholds, cancel/retry/stale guards, backend
  error mapping honesty, button state management, Help steps, accessibility,
  banner preservation, LH/FSH switching, and the
  no-success-caption-while-failing invariant). Emits
  `tests/test_reports/UI_EVENT_TEST_RESULTS.csv`.
- `ml-service/tests/test_K_event_mapping.py` — backend contract tests K01–K08.

## Execution status
Not executed in this session: the workspace terminal still reports
“workspace is not trusted”, so `node` and `pytest` could not be launched here.
Run after trusting the folder:

```powershell
# Frontend event tests:
node tests/unit/test_event_system_unit.js        # from cycleiq-web
# Backend mapping tests:
python -m pytest tests/test_K_event_mapping.py -v # from ml-service
```

The generated `UI_EVENT_TEST_RESULTS.csv` will contain the per-row PASS/FAIL
evidence; the placeholder copy in `tests/deliverables/` is marked
NOT_EXECUTED_IN_SESSION rather than claiming unverified passes.

## Remaining limitations
- CASSETTE_TOO_CLOSE / TOO_FAR / MULTIPLE_CASSETTES / CASSETTE_OBSTRUCTED /
  LOW_CONTRAST are defined with exact guidance and priority wiring but the
  live detector currently infers them only through coverage/presence
  heuristics; dedicated discriminators need physical-camera tuning.
- ASSAY_SIGNALS_UNREADABLE is defined for messaging, while the enforced hard
  signal gate remains the C-line requirement (faint/absent T line stays a
  valid low-concentration outcome, per the assay policy already documented).
- Waiting thresholds (5/15/30 s) and the 60 s deadline are provisional UX
  values pending measured Render cold-start performance.
- Physical-camera validation of live event rendering (colours, actions,
  debounce feel) is still required and remains NOT_EXECUTED.
