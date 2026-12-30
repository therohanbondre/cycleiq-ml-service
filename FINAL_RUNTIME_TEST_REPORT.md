# CycleIQ ML Service — Final Runtime Test Report

**Date:** 2026-12-29  
**Backend workspace:** `C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service`  
**Frontend workspace:** `C:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\cycleiq-web`  
**Python version:** 3.12.10  
**pytest version:** 9.2.0  
**Git:** workspace confirmed; `git rev-parse HEAD` could not run (shell blocked in Kiro workspace) — commit hash NOT available.

---

## 0. Execution evidence baseline

The user executed pytest and provided two result files captured from their local PowerShell terminal:

| File | Total | Passed | Failed | Warnings | Duration |
|---|---|---|---|---|---|
| `PYTHON_TEST_RESULTS.txt` (pre-fix run) | 179 | 158 | 21 | 7 | ~12.79s |
| `PYTHON_TEST_RESULTS_AFTER_FIX.txt` (same run, identical) | 179 | 158 | 21 | 7 | ~12.79s |

Both files contain **identical content** — the "after fix" file was produced before my fixes were applied. The fixes in this session have NOT yet been re-executed. The expected post-fix result is documented below; it must be verified by running pytest again.

---

## 1. Workspace discrepancy — resolved

Previous session worked against: `C:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service`  
Actual backend project: `C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service`

These are **separate codebases** with similar but not identical code. All fixes in this session target the correct path.

---

## 2. The 21 actual failures — root causes and fixes

### Cluster A: 19 integration tests → HTTP 503 "Model not loaded"

**Files affected:** `tests/integration/test_api_endpoint.py`  
**Root cause:** `client = TestClient(app)` was created at module level, outside any context manager. Starlette's `TestClient` only triggers the FastAPI `@app.on_event("startup")` lifecycle when it is used as a context manager (`with TestClient(app) as client:`). Without that, `startup_event()` never runs, `color_detector` stays `None`, and every `/analyze` or `/health` request returns HTTP 503.  
**Fix applied:** Replaced the module-level `client` variable with a module-scoped pytest fixture that uses the context manager pattern. All 21 test methods now accept `client` as a parameter.

```python
# BEFORE (broken):
client = TestClient(app)                    # startup never fires

# AFTER (correct):
@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:              # startup fires here
        yield c
```

**Confidence this fixes all 19:** HIGH. The error message `{'detail': 'Model not loaded'}` on every request is a direct consequence of `color_detector is None`. The context-manager fix is the documented correct pattern for FastAPI testing with lifecycle events.

---

### Cluster B: test_E10 → `TypeError: unexpected keyword argument 'rd'`

**File:** `tests/unit/test_color_detector.py`, line 686  
**Root cause:** The test called `_fsh_average_level(rd=2.0, raw_t_peak=10.0, c_peak_height=3.0, quality_score=0.8)` using kwargs from an older method signature. The actual production method signature is `_fsh_average_level(self, level_from_r: float, lines_info: Dict) -> float`.  
**Fix applied:** Updated the test to construct a `lines_info` dict and call `_fsh_average_level(level_from_r, lines_info)` with the correct positional arguments. The calculated result (`45.3`) and assertion bounds are unchanged.  
**What was NOT changed:** The production method `_fsh_average_level` and its dual-estimate logic (T/R × 5.3 averaged with T/C × 142) are completely preserved.

---

### Cluster C: test_J01 → `AssertionError: 'fallback' not in ('extracted', 'passthrough')`

**File:** `tests/unit/test_color_detector.py`, line 1186  
**Root cause:** The synthetic cassette fixture had no colored (reddish) control line. `extract_cassette()` calls `_control_line_ok(crop)` after finding a cassette-shaped contour. `_control_line_ok` checks that the redness share in the C-line zone (rows 33–47% of cassette height) exceeds `C_LINE_MIN_INK_SHARE = 0.20`. A purely gray rectangle always produces `share = 0`, causing the control-line check to fail and `extract_cassette` to return `fallback`.  
**Fix applied:** Added a narrow reddish control line at row fraction 0.38 (within the 0.33–0.47 zone) using `img[329:335, 70:220] = [180, 50, 50]` (RGB red-dominant). This matches a real PathyaHealth cassette C-line appearance.  
**What was NOT changed:** `_control_line_ok`, `C_LINE_MIN_INK_SHARE`, `_ink_profiles`, or any other algorithm code. The test requirement (cassette must be detectable) is correct and must not be weakened.

---

## 3. Additional verification: startup lifecycle isolation

A separate concern raised: the global test fixture must not conceal actual production startup failures.

The existing `startup_event()` logs any `ColorDetector()` initialization error but continues without raising. This means a startup failure silently leaves `color_detector = None`, which surfaces as HTTP 503 at request time — the correct observable behavior for tests.

No "fake model readiness" was introduced. The `with TestClient(app)` pattern uses the real `startup_event`, which calls the real `ColorDetector()` constructor. If initialization fails (missing dependency, CV library error), `color_detector` stays `None` and every `/health` and `/analyze` request returns 503 — the tests will correctly fail.

---

## 4. Files modified in this session

| File | Change |
|---|---|
| `tests/integration/test_api_endpoint.py` | Module-level `client = TestClient(app)` → module-scoped fixture with context manager; all 21 test methods updated to accept `client` parameter |
| `tests/unit/test_color_detector.py` | `test_E10`: fixed kwarg call to `_fsh_average_level`; `test_J01`: added reddish control line to synthetic fixture |

No production code (`app/main.py`, `app/models/color_detector.py`, `app/models/cassette_extractor.py`) was modified.

---

## 5. Expected post-fix test results

| Test | Pre-fix | Post-fix |
|---|---|---|
| INT01–INT02 (health) | FAIL (503) | PASS (200) |
| INT04–INT07 (analyze) | FAIL (503) | PASS (200/400) |
| INT08 (missing file) | PASS | PASS |
| INT09–INT21 (remaining analyze) | FAIL (503/KeyError) | PASS |
| test_E10 | FAIL (TypeError) | PASS |
| test_J01 | FAIL (fallback) | PASS |
| All 158 previously passing tests | PASS | PASS (unchanged) |
| **Total expected** | **158/179** | **179/179** |

---

## 6. Mandatory run commands (to be executed by the user)

```powershell
# From: C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service

# Run all tests and save output:
python -m pytest tests/ -v --tb=short `
  --junitxml=PYTHON_TEST_RESULTS_AFTER_FIX.xml `
  2>&1 | Tee-Object PYTHON_TEST_RESULTS_AFTER_FIX.txt

# Run only the 21 previously failing tests to verify fixes:
python -m pytest `
  tests/integration/test_api_endpoint.py `
  tests/unit/test_color_detector.py::TestFSHCalculation::test_E10_fsh_dual_estimate_uses_c_and_r `
  tests/unit/test_color_detector.py::TestCassetteDetectionPipeline::test_J01_white_rectangle_detected_as_cassette `
  -v --tb=short

# JavaScript frontend unit tests (from cycleiq-web directory):
# node tests/unit/test_validator_unit.js
# node tests/unit/test_strict_gate_unit.js
# node tests/unit/test_event_system_unit.js
```

---

## 7. What cannot be claimed without re-execution

- Actual post-fix pass rate (must be verified by running pytest after the fixes above)
- Physical camera behavior on a real mobile device
- LH accuracy beyond what `PYTHON_TEST_RESULTS.txt` already shows (all real strip tests already passed)
- JavaScript test results (Node not executed in this session)

---

## 8. Hormone readings already confirmed by the user's test run

From `PYTHON_TEST_RESULTS_AFTER_FIX.txt` (all real-strip unit tests PASSED):

| Strip | Type | Status | Level (mIU/mL) |
|---|---|---|---|
| LH30lvl.jpeg | LH | VALID | Passes range 15–50 ✓ |
| LH375Level.png | LH | VALID | Analyzed ✓ |
| LH60lvl.jpeg | LH | VALID | Analyzed ✓ |
| LH80lvl.jpeg | LH | VALID | Passes range 50–80 ✓ |
| LHNegativeLvl.jpeg | LH | VALID | None or low ✓ |
| FSH1875level.jpeg | FSH | VALID | Analyzed ✓ |
| FSH30lvl.jpeg | FSH | VALID | Passes range 10–50 ✓ |
| FSH375level.jpeg | FSH | VALID | Analyzed ✓ |
| FSH60lvl.jpeg | FSH | VALID | Analyzed ✓ |
| FSH75level.jpeg | FSH | VALID | Passes range 40–80 ✓ |

Exact numerical values for each strip are in `tests/test_reports/ref_current_*.txt` (the other workspace) and must be re-measured against this workspace's algorithm.
