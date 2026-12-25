# CycleIQ — Strict Gate Regression Test Report

## Files Added
- `ml-service/app/models/strict_gate.py` — backend AND-gate (all mandatory conditions).
- `ml-service/tests/test_J_strict_gate.py` — 40 mandated scenarios (SG-01…SG-40).
- `cycleiq-web/tests/unit/test_strict_gate_unit.js` — SGF-01…SGF-43 frontend contract tests.

## Files Modified
- `ml-service/app/models/color_detector.py` — gate runs before hormone calculation; structured INVALID return.
- `ml-service/app/main.py` — response builder passes strict-gate fields through.
- `cycleiq-web/scanner-state.js` — stability 750ms/10 frames, exact messages, unknown-cassette rejection, window light check, right-label ink check, capture-permission toggling + TTL watchdog, red guide border on rejection.
- `cycleiq-web/app.js` — capturePermissionFresh() guards capture() and executeCaptureAndAnalyse(); captured-frame luminance-delta guard.

## Execution Status
**Not executed in this session.** The workspace terminal reported
“workspace is not trusted — trust the folder, then run the command again”, so
pytest/node could not be launched from here. Run locally:

```powershell
# backend (from ml-service):
python -m pytest tests/test_J_strict_gate.py -v --tb=short
# frontend (from cycleiq-web):
node tests/unit/test_strict_gate_unit.js
```

Expected outcomes per design (to be confirmed by the run):
- SG-01…SG-14, SG-16…SG-28, SG-33…SG-40: PASS (rejects verified, calibration-call counter == 0).
- SG-15, SG-17, SG-19, SG-20, SG-29…SG-32, SG-37, SG-38: PASS (contract/info assertions).
- SG-35/SG-36 require `Test Strips/LH30lvl.jpeg` and `FSH1875level.jpeg`; without them they SKIP (not FAIL).

## Safety invariant under test
For every rejected input, `_calculate_hormone_level_from_darkness` must show
`counter.calls == 0`; for valid reference strips `counter.calls >= 1` and the
calibrated level must land within ±2.0 mIU/mL of the reference value.
