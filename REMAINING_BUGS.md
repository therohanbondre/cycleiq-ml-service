# CycleIQ ML Service — Remaining Bugs and Limitations

Updated: 2026-12-29 after fixing the 21 failing tests.

---

## FIXED in this session

| ID | Severity | Summary |
|---|---|---|
| BUG-INT-01 | Critical | 19 integration tests returned HTTP 503 — `TestClient(app)` at module level never triggered startup event → `color_detector = None` |
| BUG-E10 | Medium | `test_E10_fsh_dual_estimate_uses_c_and_r` called `_fsh_average_level` with obsolete keyword arguments (`rd=`, `raw_t_peak=`, etc.) |
| BUG-J01 | Medium | `test_J01` synthetic fixture lacked a colored control line; `_control_line_ok` correctly rejected it, test expectation was wrong |

---

## REMAINING (not fixed — genuine limitations)

### RB-001 — Startup failure is silent, not fast-fail
**File:** `app/main.py`, `startup_event()`  
**Severity:** Medium  
**Description:** If `ColorDetector()` raises during startup (missing library, permission error), the exception is caught and logged but `color_detector` stays `None`. The service starts successfully but all analysis requests return HTTP 503. There is no health probe or startup failure indicator outside log output.  
**Recommendation:** Raise the exception from `startup_event()` or use FastAPI lifespan context (the `on_event` API is deprecated). The lifespan pattern allows startup failure to prevent the service from binding at all.  
**Impact on tests:** Integration tests would detect this — `/health` returns 503 — but only after the server starts.

### RB-002 — `on_event` deprecation warning
**File:** `app/main.py`, line 95  
**Severity:** Low (warning only)  
**Description:** `@app.on_event("startup")` is deprecated in FastAPI. Produces 7 `DeprecationWarning` messages per test session.  
**Recommendation:** Migrate to the lifespan context manager pattern:
```python
from contextlib import asynccontextmanager
@asynccontextmanager
async def lifespan(app: FastAPI):
    global color_detector
    color_detector = ColorDetector()
    yield
app = FastAPI(lifespan=lifespan)
```

### RB-003 — FSH cassette-type verification is unproven end-to-end
**File:** `app/models/strict_gate.py`, `_check_label_type()`  
**Severity:** Medium  
**Description:** NCC type verification runs only on `extracted`/`passthrough` inputs. For `fallback` inputs the backend has no cassette-type gate. A gallery photo of an FSH cassette submitted to the LH endpoint could reach `_calculate_hormone_level_from_darkness()` with LH calibration applied.  
**Impact on tests:** `test_H10/H11_cross_submission_no_fabrication` currently asserts "no crash" rather than "WRONG_TEST_TYPE rejection" — these tests are insufficient.  
**Recommendation:** Add explicit WRONG_TEST_TYPE assertions for cross-submissions using reference strip images.

### RB-004 — `extract_cassette` control-line check prevents detection of valid pale strips
**File:** `app/models/cassette_extractor.py`, `_control_line_ok()`  
**Severity:** Low  
**Description:** `C_LINE_MIN_INK_SHARE = 0.20` requires at least 20% of the centre-band rows in the C-line zone to have reddish pixels. Very pale or early-read test strips may fall below this threshold and be treated as `fallback` even if the cassette geometry is correct.  
**Impact on tests:** test_J01 required a colored line in the fixture to pass.  
**Recommendation:** Measure the actual ink share on the full set of real reference images; tune the threshold if any valid strip falls below it.

### RB-005 — Physical camera pipeline not tested
**Severity:** High (scope limitation)  
**Description:** Tasks 3–4 (camera workflow, rejection scenarios) cannot be verified without a physical mobile device. All camera-side validation lives in `cycleiq-web/scanner-state.js`, `validator.js`, and `app.js` — JavaScript running in a browser. No browser automation framework (Playwright, Cypress) is configured.  
**Recommendation:** Set up Playwright or Cypress with a simulated camera stream using `setVideoTracks` to exercise the front-end capture gate. Physical mobile testing requires the developer to run the checklist in `PHYSICAL_CAMERA_TEST_CHECKLIST.md`.

### RB-006 — Approved tolerance document absent
**Severity:** Medium  
**Description:** No approved PathyaHealth tolerance document exists in either repository. The test assertions use broad ranges (e.g., LH30lvl.jpeg passes `range 15–50` mIU/mL). Without an approved tolerance, quantitative accuracy cannot be claimed.  
**Recommendation:** Obtain the reference concentrations and approved tolerance from PathyaHealth, add them to the repository as `docs/reference_concentrations.csv`, and update the parametrized `test_real_strip_level_in_expected_range` test.

### RB-007 — Pydantic V2 `model_confidence` namespace warning
**File:** `app/schemas/analysis.py`  
**Severity:** Low  
**Description:** `Field "model_confidence" has conflict with protected namespace "model_"`. This is a warning, not an error, and does not affect functionality.  
**Recommendation:** Add `model_config = ConfigDict(protected_namespaces=())` to the `AnalysisResponse` schema.

---

## Tests with insufficient assertions (Task 4 audit)

The following tests currently pass because "no crash" is accepted. They should be strengthened to assert rejection:

| Test | Current assertion | Required assertion |
|---|---|---|
| `test_H03_lh_image_to_fsh_endpoint_no_crash` | No exception | `test_result in ("VALID","INVALID")` — if VALID, check hormone_level ≥ 0; if used with LH cassette in FSH mode, ideally assert INVALID |
| `test_H04_fsh_image_to_lh_endpoint_no_crash` | No exception | Same |
| `test_H10/H11_cross_submission_no_fabrication` | Checks `result["test_result"] in ("VALID","INVALID")` | Should also check that if VALID, `hormone_level` is not None and that the same image with matching type gives a different (usually higher) level |
| `test_G10–G14` (cropped/upside-down) | `result["test_result"] in ("VALID","INVALID")` | Should assert INVALID for `upside_down` and severely cropped variants |
