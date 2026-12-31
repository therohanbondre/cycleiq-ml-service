# CycleIQ LH Scanner — End-to-End Validation Report (Static Audit Pass)

Date of audit: session of this report
Baseline code under audit (GitHub `main`, read directly from the repositories):

| Repository | HEAD commit | Files audited |
|---|---|---|
| therohanbondre/cycleiq-web | `c63ec91` ("Fix vercel config for static files") | index.html, app.js, validator.js, scanner-state.js, events.js, config.js, style.css, vercel.json, README_DEPLOY.md, tests/* |
| therohanbondre/cycleiq-ml-service | `835308a` ("Add Dockerfile back") | app/main.py, app/models/color_detector.py, cassette_extractor.py, cassette_validator.py, strict_gate.py, tests/deliverables/* |

Local git hash could not be recorded: the workspace terminal is blocked by the IDE's
untrusted-folder state, so `git rev-parse` cannot run. The repository HEADs above are the
authoritative baselines for every finding in this report.

## 0. Execution status — read this first

- **No automated test was executed in this session.** Every PowerShell command fails with
  `The terminal did not start because this workspace is not trusted`. Consequently:
  pytest suites (`ml-service/tests/test_A..test_K`), the Node unit suites
  (`cycleiq-web/tests/unit/*.js`), `tests/run_tests.ps1`, and all physical-camera tests are
  **NOT_EXECUTED** in this pass.
- The committed test artifacts were reviewed instead. `cycleiq-web/tests/test_reports/`
  contains **only `.gitkeep`** — no execution logs exist on the frontend side. The claims in
  `cycleiq-web/tests/TEST_SUMMARY.md` (e.g. "✅ TESTED" safety gates) therefore have **no
  committed execution evidence** and are treated as unverified claims, not results.
  `ml-service/tests/deliverables/` contains committed report files (TEST_SUMMARY v2.0,
  REGRESSION_TEST_REPORT, STAGE_WISE_FAILURE_REPORT, etc.); these document prior claimed runs
  but likewise carry no raw logs in the repositories.
- Live backend probe performed during the audit: `GET https://cycleiq-ml-service-1.onrender.com/health`
  returned **HTTP 503** ("Service Unavailable"). This is consistent with the Render free tier
  being asleep or the model failing to load. It also confirms the intended frontend behaviour:
  camera initialization does not depend on backend availability (nothing in `startCamera()`
  blocks on `/health`; the pre-warm fetch is fire-and-forget).
- Everything below marked **VERIFIED (code inspection)** is backed by a named file, function,
  and code path read in full during this session. Anything else is marked DEFECT,
  NOT_COVERED, NOT_EXECUTED or UNVERIFIED.

## 1. Task-by-task verification

### Task 1 — Project inspection  VERIFIED (code inspection)
All frontend and backend entry points were read in full (see table above), including the
capture pipeline, the strict live gate, the captured-image validator, the event/message
manager, the FastAPI endpoint, and the CV analysis chain
(`extract_cassette` → `_assess_image_quality` → `_extract_three_lines` →
`_control_line_present` → `StrictGate.validate` → `_calculate_hormone_level_from_darkness`).
Function-level inventory matches the one recorded in
`ml-service/tests/deliverables/TEST_SUMMARY.md`.

### Task 2 — Camera initialization  VERIFIED with one gap
- `app.js startCamera()` requests `{facingMode:{ideal:"environment"}, width:{ideal:1280},
  height:{ideal:720}}`, assigns `srcObject`, plays on `loadedmetadata`, and only then starts
  the frame loop. The camera is fully independent of cassette detection, validation
  dependencies, OpenCV/OCR-style template loading and backend availability; validation
  failures never stop the stream (no `stop()` call exists on any rejection path).
- `index.html` video element: `<video id="video" autoplay playsinline muted>` — attributes
  present; `style.css` keeps it `display:block; object-fit:cover`.
- Error mapping exists for NotAllowedError, NotFoundError, NotReadableError, and a generic
  fallback, each routed to the centralized event manager.
- **Gap (defect D8):** `OverconstrainedError` has no simpler-constraint retry (low practical
  risk because only `ideal` constraints are used) and `SecurityError` has no dedicated
  "secure connection required" message; both fall into the generic branch.

### Task 3 — Rectangular scanning area  VERIFIED with stated approximation
- CSS guide: `style.css .guide-outline` is centred with `width:42%; height:80%`, which
  places it at x = 29%–71%, y = 10%–90% of `.scan-area`. The three independent JS
  implementations of the guide — `app.js checkAlignment()` constants
  (`0.29/0.10/0.42/0.80`), `scanner-state.js _getGuideCss()` and
  `validator.js getGuideInCanvas()` — all use the same numbers, and `getCoverMap()`
  implements the exact object-fit:cover inverse transform (max-scale, centred crop
  offsets). Mapping CSS → camera pixels is therefore self-consistent, and it is recomputed
  every frame, so orientation changes and resizes are absorbed. Device pixel ratio is
  irrelevant because sampling happens in camera-pixel space.
- **Approximation (limitation L1):** "entire cassette polygon inside the guide" is not
  computed as a polygon. The live gate uses bright-pixel coverage of the guide
  (`MIN_WHITE_FRACTION 0.22`), four edge strips and four corner patches
  (`scanner-state.js _checkEdges/_checkCorners`), and the captured-image validator uses the
  same proxy (`validator.js` priorities 2–4). A cassette whose plastic exactly fills those
  patches passes even if a protruding part sits outside the guide between sample patches.
  Boundary cases "just inside / just outside" are additionally threshold-sensitive
  (`CORNER_MIN_RATIO 0.28/0.30`, `EDGE_MIN_RATIO 0.30/0.32`) and could not be exercised
  without runtime images — recorded as NOT_EXECUTED.
- A hidden cassette polygon detector does exist **server-side** (`cassette_extractor.py`
  `box_points`, aspect 2.9–4.2, rectangularity ≥ 0.85), but the strict gate only enforces
  aspect from it; full-polygon containment is not checked anywhere.

### Task 4 — Complete LH validation gate  VERIFIED as logical AND
`scanner-state.js strictValidateFrame()` runs brightness+blur → presence → edges →
corners → orientation → C/R/T printed glyphs → reading-window light → LH/FSH identification
→ movement → stability (10 frames / 750 ms), short-circuiting on the first failure. There is
no averaging or compensating confidence score; a failed mandatory condition always yields
`canCapture:false` and disables capture (`_applyStrictResult`, `_setCaptureButtonEnabled`).
The captured-frame gate (`validator.js validateCapturedImage`) re-runs cassette presence,
lighting, edges, corners, orientation, type identification, blur (Laplacian + luminance
variance), background coverage and C/R/T band readability before acceptance, and the
backend adds its own independent gate (`strict_gate.py` + `_control_line_present`).
- **Assay-signal policy is correct on the T line:** the live gate checks the *printed*
  C/R/T glyphs (left label column), not the assay T line; the validator explicitly does
  **not** reject faint/absent T bands (comment: "missing lines (low contrast) are NOT
  rejected here"); the backend strict gate records `assay_signal_policy = "C required; R
  baseline; T may be faint/absent"` and the only hard signal gates are `NO_CONTROL_LINE`
  and `LINES_UNREADABLE` (fallback-path only). A valid low-concentration LH strip is not
  auto-rejected. VERIFIED.

### Task 5 — Capture icon functionality  see CAPTURE_ICON_TEST_RESULTS.csv
Structural findings: the button is disabled at script load (`scanner-state.js` tail call),
disabled for every event except `READY_TO_CAPTURE` (`events.js _applyStatus`), re-disabled by
a 200 ms watchdog when the 600 ms capture-permission TTL expires, and the click handler
re-validates freshness (`app.js capturePermissionFresh`) independent of DOM state. Programmatic
calls (`window.cycleiqCapture`, Space key) pass through the same gate. Rapid duplicate
captures are prevented (`analysing` flag, `captureTriggered`, scanId stale-response guard).
- **Defect D2 (behavioral):** when validation passes, `scanner-state.js _applyStrictResult`
  calls `executeCaptureAndAnalyse()` **automatically** (and `app.js scanStep` also
  auto-captures after the scan-line sweep). The capture icon is enabled but the user never
  needs to tap it, and the displayed "Tap the capture button" instruction is misleading.
  This contradicts the acceptance criterion that a valid frame is *captured by the user*.
- **Defect D7 (gallery bypass):** the gallery path intentionally skips the capture
  permission (`photoBlob !== null` branch in `capture()`), relying on
  `validateCapturedImage` — see defect D4 for why that gate is unreliable for gallery
  photos.

### Task 6 — Frame stability / stale state  VERIFIED (design), NOT_EXECUTED (runtime)
Freshness TTL (600 ms), `CORNER_MOVEMENT_RESET_PX 12`, per-scan IDs, stale-response
discard (`__stale`), and a captured-frame luminance delta check (±40) versus the last
validated frame are all present. The movement detector compares the *guide-corner sample
positions*, which are constant for a static camera — it detects cassette translation only
through the sampled corner windows moving? No: those positions are derived from the guide
geometry, not from image content, so `_checkMovement` compares identical coordinates every
frame and can never fire. **Defect D9:** motion/stability reduces to the frame-count and
duration window only; camera shake or cassette motion within the guide does not reset
stability. The luminance-delta check at capture time is the only genuine content-change
guard.

### Task 7 — Rejection scenarios  see REJECTION_TEST_RESULTS.csv
Every scenario was traced to the exact check that should reject it and to the message/event
that should be displayed. Verdicts are per-scenario in the CSV. Summary of gaps:
- Multiple cassettes: no check anywhere (frontend or backend); the extractor simply picks
  the largest cassette-shaped region. NOT_COVERED.
- Partial obstruction (finger over the window): only caught if it darkens the reading window
  beyond the shadow threshold; a bright obstruction is not detected. PARTIAL.
- Sideways cassette: the frontend rule `guide.w > guide.h * 0.6` can never trigger (the
  guide is fixed portrait), so frontend sideways rejection is dead code; backend rejection
  happens indirectly (extractor rotation angle > 30° → `WRONG_ORIENTATION`, or line-position
  failure). PARTIAL/indirect.
- Excessive tilt: frontend has no tilt measure; backend `MAX_TILT_DEG 30` from the rotated
  bounding box. Backend-only.
- Upside-down: frontend heuristic (`ORIENTATION_INVERT_RATIO`) is a brightness asymmetry
  guess; the authoritative rejection is backend (`extraction.flipped` →
  `WRONG_ORIENTATION`). Acceptable end-to-end, weak at preview time.
- FSH cassette in LH scanner: rejected **only** by the frontend when NCC margin ≥ 0.06;
  uncertain classifications are deliberately passed to the backend, and the backend performs
  **no cassette-type verification** (see defect D3). Not guaranteed end-to-end.

### Task 8 — User instructions  VERIFIED with one rendering defect
`events.js` is the single source of truth; every event carries title, message, severity,
icon, colour, captureAllowed, calculationAllowed and suggestedAction; priority resolution,
duplicate suppression and toast dedupe are implemented, and colour is never the only signal.
Message texts match the mandated phrasings for the audited codes (OUTSIDE_GUIDE,
IMAGE_BLURRY, IMAGE_TOO_BRIGHT, IMAGE_TOO_DARK, CRT_NOT_VISIBLE, INVALID_ORIENTATION,
WRONG_TEST_TYPE_FSH, READY_TO_CAPTURE, IMAGE_CAPTURED, BACKEND_PROCESSING/ANALYSING,
RESULT_READY).
- **Defect D1 (status title disappears):** in `_applyStatus`, the branch that first creates
  the contextual action button builds `textNode`, appends the existing `#status-title`
  element into it, and then never inserts `textNode` into the document. The status title is
  thereby **detached from the DOM** the first time any event with a `suggestedAction`
  renders (CAMERA_PERMISSION_DENIED, CAMERA_UNAVAILABLE, all red retry/retake events). From
  that moment every subsequent instruction renders with an empty title line. This hits
  precisely the camera-error paths users encounter first.
- `ANALYSIS_CANCELLED` correctly resets to a retake-capable state; `hideResult` /
  `switchTest` reset the strict scanner state via the `resetScannerState` hook. VERIFIED.

### Task 9 — Capture pipeline  VERIFIED
`executeCaptureAndAnalyse()` re-checks permission freshness and video readiness, draws the
**native camera frame** to a fresh canvas (overlays/CSS graphics are DOM-only and cannot
enter the pixels), rejects on luminance delta or black frame, runs the full
`validateCapturedImage` gate, encodes JPEG q=0.88 capped at 800 px longest side (backend
immediately resizes to 100×400, so no measurement-relevant compression is introduced — the
reading window columns survive at that scale), and submits exactly once with a scanId;
late/stale responses are discarded. Gallery captures are drawn from the original file, not
the cropped preview. VERIFIED (runtime NOT_EXECUTED).

### Task 10 — LH analysis and calculation  VERIFIED structurally, UNVERIFIED quantitatively
Backend order confirmed in `color_detector.analyze_image`: decode (EXIF-transposed, ≤25 MP)
→ `extract_cassette` (passthrough/extracted/fallback with control-line safety check and
C-line anchoring) → quality gate (brightness 30–230, contrast >15, Laplacian var >20) →
100×400 normalization → three-line extraction (C row located in window rows 19–49, R = C+23,
T = C+46, gap-paper baseline, adaptive measurement columns) → control-line presence gate →
strict gate → optional LINES_UNREADABLE retake → hormone calculation.
Calculation (`_calculate_hormone_level_from_darkness`): continuous mapping — RD = raw T peak
/ raw R peak; RD < 1.0 → `hormone_level = None` ("Not Detected"); LH level = RD × 10; cap
80 with range ">80"; nearest colour band from (17.5, 32.5, 62.5). Confidence = quality score
× 0.90. No filename, random or hardcoded values enter the calculation; hormone_type comes
from the request parameter only (see D3). Invalid/indeterminate results return
`hormone_level = None` with a structured error_type. VERIFIED.

### Task 11 — PathyaHealth reference outputs  UNVERIFIED / BASELINE_UNAVAILABLE
Neither repository contains the reference strip images or their expected concentrations;
only two filenames are cited in `strict_gate.py`'s docstring (LH30lvl.jpeg ≈ 26.2 mIU/mL,
FSH1875level.jpeg ≈ 25.7 mIU/mL) as the two captures the thresholds were fitted on, plus
`FSH_T_OVER_C_SCALE = 142` fitted on "10 FSH strips" that are likewise not in the
repositories. No approved tolerance document exists in either repo. Consequently MAE/RMSE/
max-error/bias/repeatability are **not computable from available evidence**, and agreement
between the updated algorithm and the "original PathyaHealth algorithm" cannot be claimed.
See LH_CALCULATION_ACCURACY_REPORT.md.

### Task 12 — Result screen  VERIFIED with minor gap
`showResult` renders `test_result`, `hormone_level` (null → "Not Detected"), unit mIU/mL,
one-decimal formatting, "> 80" cap display, colour band, interpretation bands for LH
(10–40/>40), image-quality flag, and error-type-specific invalid messages; invalid results
never render a number. Minor gap: numeric fields are not defensively checked with
`Number.isFinite` before formatting (backend currently guarantees float-or-null, so no NaN
can reach the DOM through the normal path — flagged as robustness only).

### Task 13 — Performance  NOT_EXECUTED (no timing evidence exists)
Instrumentation exists on both sides (`[PERF]` logger with per-stage timings; frontend
`performance.now()` stage logs; 60 s upload timeout; elapsed-seconds display; 5/15/30 s
waiting events; cancel and retry-from-validated-blob). No measurements were captured in this
session, and none are committed. Two structural risks are recorded: per-frame full-guide
`getImageData` plus template NCC on mobile CPUs (potential stability starvation on slow
devices), and Render cold start observed live as HTTP 503 during this audit.

### Task 14 — 200-test regression suite  NOT_EXECUTED (blocked), inventory VERIFIED
Available and awaiting execution: backend `tests/test_A…test_K` (+ `conftest.py`,
`run_all_tests.ps1`, in-repo legacy `app/models/test_*.py`), frontend
`tests/unit/{test_event_system_unit,test_strict_gate_unit,test_validator_unit}.js`,
`tests/run_tests.ps1`, plus committed deliverables under `tests/deliverables/`. The committed
summaries claim 405 automated backend scenarios + 40 frontend unit tests and 35 physical
tests NOT_EXECUTED; as stated above, no raw logs accompany these claims, so they remain
unverified until the suites are actually run.

## 2. Defect register (all verified by reading the cited code)

| ID | Severity | File / function | Defect | Required fix |
|---|---|---|---|---|
| D1 | High | events.js `_applyStatus` | `#status-title` is moved into a never-inserted `textNode`; the title line vanishes from the UI after the first action-bearing event (camera errors, red rejections). | Delete the textNode-construction block; create/append only the action button to `#status-bar`. |
| D2 | High | scanner-state.js `_applyStrictResult`; app.js `scanStep` | Capture fires automatically when validation passes; the capture icon and the "tap to capture" instruction are bypassed. | Remove the auto `executeCaptureAndAnalyse()` call (and the scan-sweep auto-capture); enable the button and wait for the user's tap. |
| D3 | High | ml-service app/main.py `analyze_test_strip`; color_detector; strict_gate.py | Backend performs no cassette-type verification; `hormone_type` is trusted from the client. Uncertain frontend classifications and gallery uploads of an FSH cassette are analysed with LH calibration. | Add server-side label/type verification (e.g. printed-label NCC or extractor-based label-region check) that rejects wrong-type requests with `error_type WRONG_TEST_TYPE` before any calculation. |
| D4 | High | validator.js `getGuideInCanvas` + app.js `analyseGalleryPhoto` | Captured-frame validator assumes guide-aligned camera framing; arbitrary gallery photos are tested against fixed normalized corners/edges/CRT rows, producing systematic false rejections (and, for bright rectangular subjects, possible false acceptances). | For gallery images, locate the cassette first (extractor-equivalent) and validate relative to the located cassette, or route gallery images exclusively to the backend gate. |
| D5 | Medium | index.html / app.js `switchTest` | No visible LH/FSH switch control exists (only keyboard "T" and a hidden button), yet events instruct "switch to the FSH scanner". Mobile users cannot comply. | Add a visible scanner-mode toggle wired to `switchTest()`. |
| D6 | Medium | scanner-state.js state machine | Implemented states (SEARCHING…RESULT) do not include the mandated camera lifecycle states (CAMERA_INITIALIZING, PERMISSION_REQUESTED, STREAM_STARTED, VIDEO_READY); camera progress is only inferred from event codes. | Introduce explicit camera states or document the event-code mapping as the canonical state model. |
| D7 | Medium | app.js `capture()` gallery branch | Gallery submissions intentionally bypass the capture-permission gate. | Keep the bypass only if D4 is fixed; otherwise run the strict gate on gallery frames too. |
| D8 | Low/Med | app.js `startCamera` | No OverconstrainedError retry with simpler constraints; no SecurityError-specific secure-context message. | Add the two handlers (constrained-retry and HTTPS guidance). |
| D9 | Medium | scanner-state.js `_checkMovement` | Movement detector compares guide-geometry-derived corner coordinates that are constant per frame; it can never detect motion. Stability is purely frame-count/duration based. | Track content-derived features (e.g. darkest-row positions or corner-patch luminance centroids) between frames. |
| D10 | Low | ml-service get_model_info; README_DEPLOY.md | Documentation drift: model-info thresholds describe the retired 4-band lookup, not the continuous RD×10 / RD×5.3 mapping; deploy README references `cycleiq-ml-service.onrender.com` while `config.js` uses `…-1.onrender.com`. | Regenerate docs from the live constants. |
| D11 | Info | style duplication | Guide geometry constants exist in three JS modules; consistent today (verified 0.29/0.10/0.42/0.80 everywhere) but a single drifted edit silently breaks containment mapping. | Centralize the guide constants (single module) or assert equality at startup. |
| D12 | Info | vercel.json | `Permissions-Policy: camera=*` is set (camera use permitted cross-origin); no CSP header restricts scripts; HTTPS is inherent to Vercel. No deployment blocker found. | None. |

## 3. What passed, what failed, what remains blocked

- **Passed by inspection (cannot fail at runtime for structural reasons):** camera opens
  independently of validation/backend; capture denied at load and on every non-READY event;
  TTL watchdog; single-capture/scanId guards; captured image drawn from native video pixels;
  JPEG 0.88/800 px encoding; T-line-faint acceptance policy on captured frames and backend;
  hormone calculation unreachable for gate-failing images (all INVALID payloads carry
  `hormone_level = None`); invalid results never rendered as numbers; event/message system
  coverage including all mandated phrasings.
- **Failed by inspection (defects D1–D9):** status-title detachment; auto-capture bypass;
  missing backend cassette-type gate; gallery validator framing mismatch; no visible scanner
  switch; camera-state model gaps; gallery permission bypass; camera error-branch gaps;
  ineffective motion detector.
- **Blocked / not executed:** every automated suite and physical-camera scenario (untrusted
  workspace terminal); all quantitative accuracy comparisons (no reference images or approved
  tolerances in evidence); performance timings.

## 4. Required next actions

1. Trust the workspace folder in the Kiro IDE (or reopen `…\Sample code by Claude` as the
   workspace root) so the terminal can run. Then, in order: record local git hashes; execute
   `python -m pytest tests/ -v` in `ml-service`; execute the three Node unit suites and
   `tests/run_tests.ps1` in `cycleiq-web`; capture raw logs into `tests/test_reports/`.
2. Apply fixes D1, D2, D5 first (small, frontend-only, no validation weakening), then D3 and
   D4 (backend + validator), then D6–D9. Rerun the affected suites after each fix and record
   before/after results; do not modify reference outputs or thresholds to move pass rates.
3. Place the reference strip images (Test Strips folder) and their verified concentrations,
   plus the approved tolerance, into the repositories (private storage if the images are
   sensitive) so LH_REFERENCE_OUTPUT_COMPARISON.csv can be filled with real numbers.
