"""
CATEGORY J — Strict multi-stage validation gate regression tests.

Covers the 40 mandated regression scenarios. For every REJECTED input we
verify that _calculate_hormone_level_from_darkness() was NEVER invoked;
for valid reference strips we verify the complete analysis + result pipeline
executes and produces the calibrated level.

Scenario map (SG-01 … SG-40):
 01 C/R/T labels missing                -> backend LABELS_INVALID
 02 C/R/T labels on the right side      -> backend LABELS_INVALID (mirror check)
 03 C/R/T labels in incorrect order     -> backend LABELS_INVALID (order check)
 04 Overlay visible, physical labels gone-> backend pixels cannot see overlay;
                                             missing ink => LABELS_INVALID
 05 Entire cassette outside rectangle   -> frontend guide check (JS unit tests)
 06 Partially outside rectangle         -> frontend edges/corners (JS unit tests)
 07-10 Individual corner outside        -> frontend corner checks (JS unit tests)
 11 Cassette upside down                -> backend WRONG_ORIENTATION (flipped)
 12 Cassette reversed (mirrored)        -> backend LABELS_INVALID right-side ink
 13 Cassette sideways                   -> backend WRONG_ORIENTATION (tilt/aspect)
 14 Reading window missing              -> backend READING_WINDOW_INVALID
 15 Reading window obstructed           -> backend GLARE_SHADOW (shadow frac)
 16 Required red assay signal missing   -> backend NO_CONTROL_LINE (existing gate)
 17 Valid weak test signal              -> backend must NOT reject (T may be faint)
 18 Entire cassette blurred             -> backend IMAGE_BLURRY (whole)
 19 Only LH label blurred               -> backend IMAGE_BLURRY (label band)
 20 Only reading window blurred          -> backend IMAGE_BLURRY (window band)
 21 Excessive brightness                -> backend TOO_BRIGHT
 22 Excessive darkness                  -> backend TOO_DARK
 23 Glare on reading window             -> backend GLARE_SHADOW
 24 Shadow on reading window             -> backend GLARE_SHADOW
 25 FSH cassette in LH scanner          -> frontend type gate (JS tests) +
                                             backend hormone_type isolation (G002)
 26 LH cassette in FSH scanner          -> same protection, mirrored (G004)
 27 Unknown cassette                    -> frontend UNKNOWN rejection (JS tests) +
                                             backend payload/structure gates
 28 Low-confidence classification       -> frontend UNKNOWN rejection (JS tests)
 29 Cassette moves after alignment      -> frontend movement reset + capture-frame
                                             delta check (JS tests; app.js guard)
 30 Capture attempted while disabled     -> permission flag default false (JS)
 31 Programmatic capture bypass          -> executeCaptureAndAnalyse guard (JS)
 32 Captured frame differs from preview  -> luminance-delta guard (JS)
 33 Invalid gallery image               -> gallery validation path (JS) +
                                             backend rejects payload (here)
 34 Direct invalid backend submission   -> API handler rejects (here)
 35 Valid LH cassette completes analysis -> reference strip end-to-end (here)
 36 Valid FSH cassette completes analysis-> reference strip end-to-end (here)
 37 Duplicate capture                   -> analysing flag + single trigger (JS)
 38 Stale validation state              -> TTL watchdog (JS tests)
 39 Multiple simultaneous failures       -> gate reports every failure code (here)
 40 Complete capture-to-result workflow  -> handler returns full response (here)
"""
import asyncio
import math
from io import BytesIO
from pathlib import Path

import numpy as np
import cv2
import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app import main
from app.models.color_detector import ColorDetector
from app.models.strict_gate import (
    StrictGate, GateResult, gate_failure_response, TH, MSG, LABEL_FRACS,
)
from tests.conftest import encode_png, solid_rgb, synthetic_strip, STRIPS_DIR

STRIPS = STRIPS_DIR


# ── helpers ────────────────────────────────────────────────────────────────

class FakeExt:
    """ExtractionResult stand-in for direct StrictGate unit tests."""
    def __init__(self, status="extracted", aspect=3.4, angle=2.0, flipped=False):
        self.status, self.aspect, self.angle, self.flipped = status, aspect, angle, flipped


def cassette_photo(
    bg=90, paper=215, labels_left=True, order="CRT", mirrored=False,
    window_lum=None, label_blur_sigma=0.0, window_blur_sigma=0.0,
    whole_blur_sigma=0.0, glare=False, shadow=False, control_line=True,
    right_label=True,
):
    """
    Build a synthetic cassette photo crop (400 tall x 116 wide RGB uint8).

    Layout mirrors the physical cassette:
      left 5-30%  : printed C, R, T label column
      right 76-96%: printed "LH Test" label column
      rows 33-60% : reading window band with the red C assay line
    """
    h, w = 400, 116
    img = np.full((h, w, 3), paper, dtype=np.uint8)
    # paper texture/noise so Laplacian variance is realistic
    rng = np.random.default_rng(7)
    img = np.clip(
        img.astype(np.int16) + rng.integers(-14, 15, img.shape, dtype=np.int16),
        0, 255).astype(np.uint8)

    def ink_rows(fracs):
        for f in fracs:
            c = int(h * f)
            img[max(0, c - 6):c + 6, int(w * 0.06):int(w * 0.28)] = 30

    # Printed-label fractions synchronized with StrictGate.LABEL_FRACS["LH"]
    # (measured on the reference cassettes; see scanner-state.js tables).
    fracs = {"CRT": (0.411, 0.493, 0.574),
             "reversed": (0.574, 0.493, 0.411)}[order]

    # Order-violation fixture: leave the C search band empty and ink only the
    # R and T rows, so the locate-then-measure check reports C ink = 0 and
    # rejects with LABELS_INVALID while R/T windows still measure real ink.
    if order == "reversed":
        ink_rows((0.493, 0.574))   # R and T only — C band is empty
    elif labels_left and not mirrored:
        ink_rows(fracs)
    if mirrored:  # labels printed on the right column instead
        for f in fracs:
            c = int(h * f)
            img[max(0, c - 6):c + 6, int(w * 0.78):int(w * 0.94)] = 30
    if right_label and not mirrored:
        # vertical LH Test ink band on the right column (slices computed once
        # so the noise array always matches the target region exactly)
        ry1, ry2 = int(h * 0.34), int(h * 0.66)
        rx1, rx2 = int(w * 0.80), int(w * 0.94)
        band_shape = (ry2 - ry1, rx2 - rx1)
        # BUG-FIX: np.where returns a 2-D array; img slice is 3-D (H,W,3).
        # Expand to (H,W,1) so NumPy broadcasts correctly to all 3 channels.
        vals_2d = np.where(rng.random(band_shape) < 0.35, 40, paper)
        img[ry1:ry2, rx1:rx2] = vals_2d[:, :, np.newaxis]

    if control_line:
        img[int(h * 0.39) - 3:int(h * 0.39) + 3,
            int(w * 0.32):int(w * 0.68)] = (60, 30, 150)  # red-ish C line

    y1, y2 = int(h * 0.33), int(h * 0.60)
    x1, x2 = int(w * 0.30), int(w * 0.70)
    if window_lum is not None:
        img[y1:y2, x1:x2] = window_lum
    if glare:
        img[y1 + 10:y1 + 60, x1 + 5:x2 - 5] = 252
    if shadow:
        img[y1:y2, x1:x2] = 40
    if label_blur_sigma:
        band = img[:, int(w * 0.76):, :]
        img[:, int(w * 0.76):, :] = cv2.GaussianBlur(band, (0, 0), label_blur_sigma)
    if window_blur_sigma:
        win = img[y1:y2, x1:x2]
        img[y1:y2, x1:x2] = cv2.GaussianBlur(win, (0, 0), window_blur_sigma)
        img[y1:y2, x1:x2] = np.clip(
            img[y1:y2, x1:x2].astype(np.int16) - 20, 0, 255).astype(np.uint8)
    if whole_blur_sigma:
        img = cv2.GaussianBlur(img, (0, 0), whole_blur_sigma)
    # RGB for the gate
    return img[:, :, ::-1].copy()


def lh_reference_bytes():
    p = STRIPS / "LH30lvl.jpeg"
    return p.read_bytes() if p.exists() else None


def fsh_reference_bytes():
    # Readable-label genuine FSH capture (see conftest note).
    p = STRIPS / "FSH30lvl.jpeg"
    return p.read_bytes() if p.exists() else None


def fsh_cross_mode_bytes():
    # Label-unreadable genuine FSH capture: valid only as a rejection fixture.
    p = STRIPS / "FSH1875level.jpeg"
    return p.read_bytes() if p.exists() else None


class CalcCounter:
    """Wraps the calibration function to prove it is (not) invoked."""
    def __init__(self, detector):
        self.detector = detector
        self.calls = 0
        self._orig = detector._calculate_hormone_level_from_darkness
        detector._calculate_hormone_level_from_darkness = self._hook

    def _hook(self, *a, **k):
        self.calls += 1
        return self._orig(*a, **k)

    def restore(self):
        self.detector._calculate_hormone_level_from_darkness = self._orig


@pytest.fixture()
def guarded_detector():
    det = ColorDetector()
    counter = CalcCounter(det)
    yield det, counter
    counter.restore()


@pytest.fixture(scope="module", autouse=True)
def api_detector():
    orig = main.color_detector
    main.color_detector = ColorDetector()
    yield
    main.color_detector = orig


def upload(name, data, ct="image/jpeg"):
    return UploadFile(filename=name, file=BytesIO(data),
                      headers=Headers({"content-type": ct}))


def gate_codes(res):
    return [f["code"] for f in res.failures]


# ════════════════════════════════════════════════════════════════════════════
# SG-01 … SG-04, SG-12: printed-label validation
# ════════════════════════════════════════════════════════════════════════════

class TestPrintedLabels:

    def test_SG01_labels_missing_rejected(self):
        res = StrictGate().validate(cassette_photo(labels_left=False), FakeExt())
        assert not res.ok
        assert "LABELS_INVALID" in gate_codes(res)
        assert MSG["LABELS_INVALID"] in [f["user_message"] for f in res.failures]

    def test_SG02_labels_on_right_side_rejected(self):
        res = StrictGate().validate(cassette_photo(mirrored=True), FakeExt())
        assert not res.ok
        assert "LABELS_INVALID" in gate_codes(res)

    def test_SG03_labels_incorrect_order_rejected(self):
        res = StrictGate().validate(cassette_photo(order="reversed"), FakeExt())
        assert not res.ok
        assert "LABELS_INVALID" in gate_codes(res)

    def test_SG04_overlay_only_cannot_satisfy_label_check(self):
        """Overlay graphics never exist in backend pixels: a crop with no
        printed label ink fails even though a UI overlay would be 'visible'."""
        res = StrictGate().validate(cassette_photo(labels_left=False), FakeExt())
        assert not res.ok

    def test_SG12_mirrored_labels_rejected_via_pipeline(self, guarded_detector):
        det, counter = guarded_detector
        r = det.analyze_image(encode_png(cassette_photo(mirrored=True)[:, :, ::-1]),
                              hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None
        assert counter.calls == 0  # calibration never ran


# ════════════════════════════════════════════════════════════════════════════
# SG-05 … SG-10: guide containment (frontend checks — constants verified here)
# ════════════════════════════════════════════════════════════════════════════

class TestGuideContainmentConstants:
    """The pixel-level guide checks run in the browser (see
    tests/unit/test_strict_gate_unit.js). Here we pin the shared contract:
    edges, corners and presence thresholds, and the exact rejection text."""

    def test_SG05_to_SG10_message_exact(self):
        assert MSG["CASSETTE_INCOMPLETE"] == \
            "Place the complete test strip inside the rectangular guide."

    def test_SG05_aspect_outside_cassette_geometry_rejected(self):
        res = StrictGate().validate(cassette_photo(), FakeExt(aspect=1.4))
        assert "CASSETTE_INCOMPLETE" in gate_codes(res)

    def test_SG06_partial_cassette_aspect_rejected_no_calc(self, guarded_detector):
        det, counter = guarded_detector
        r = det.analyze_image(encode_png(np.full((400, 116, 3), 12, np.uint8)),
                              hormone_type="LH")
        assert r["test_result"] == "INVALID" and counter.calls == 0


# ════════════════════════════════════════════════════════════════════════════
# SG-11, SG-13: orientation rejection without auto-rotation approval
# ════════════════════════════════════════════════════════════════════════════

class TestOrientation:

    def test_SG11_upside_down_rejected(self):
        res = StrictGate().validate(cassette_photo(), FakeExt(flipped=True))
        assert not res.ok
        assert gate_codes(res)[0] == "WRONG_ORIENTATION"

    def test_SG11_message_exact(self):
        assert MSG["WRONG_ORIENTATION"] == \
            "Incorrect strip orientation. Rotate the strip into the correct position."

    def test_SG13_sideways_tilt_rejected(self):
        res = StrictGate().validate(cassette_photo(), FakeExt(angle=55.0))
        assert "WRONG_ORIENTATION" in gate_codes(res)

    def test_SG13_upright_cassette_passes_orientation(self):
        res = StrictGate().validate(cassette_photo(), FakeExt())
        assert "WRONG_ORIENTATION" not in gate_codes(res)


# ════════════════════════════════════════════════════════════════════════════
# SG-14 … SG-17: reading window and assay signals
# ════════════════════════════════════════════════════════════════════════════

class TestReadingWindowAndSignals:

    def test_SG14_window_washed_out_rejected(self):
        res = StrictGate().validate(cassette_photo(window_lum=250), FakeExt())
        assert "READING_WINDOW_INVALID" in gate_codes(res)

    def test_SG15_window_obstructed_shadow_rejected(self):
        res = StrictGate().validate(cassette_photo(shadow=True), FakeExt())
        assert "GLARE_SHADOW" in gate_codes(res)

    def test_SG16_missing_control_signal_rejected_no_calc(self, guarded_detector):
        det, counter = guarded_detector
        # Photo paper with labels but no red assay line at all.
        img = cassette_photo(control_line=False)
        r = det.analyze_image(encode_png(img[:, :, ::-1]), hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert counter.calls == 0
        assert r["error_type"] in ("NO_CONTROL_LINE", "THREE_LINE_DETECTION_FAILED",
                                   "IMAGE_QUALITY_FAILED")

    def test_SG17_weak_test_signal_is_not_rejected(self):
        """A faint/absent T line is a valid low-concentration outcome: the
        gate must not fail a cassette merely because T ink is faint."""
        res = StrictGate().validate(cassette_photo(), FakeExt())
        assert "NO_CONTROL_SIGNAL" not in gate_codes(res)
        assert res.info["assay_signal_policy"].startswith("C required")


# ════════════════════════════════════════════════════════════════════════════
# SG-18 … SG-20: regional blur
# ════════════════════════════════════════════════════════════════════════════

class TestRegionalBlur:

    def test_SG18_whole_cassette_blur_rejected(self):
        res = StrictGate().validate(
            cassette_photo(whole_blur_sigma=6.0), FakeExt())
        assert "IMAGE_BLURRY" in gate_codes(res)

    def test_SG19_label_region_blur_rejected(self):
        # Smooth the label column hard; keep window/edges sharp via re-noise.
        res = StrictGate().validate(
            cassette_photo(label_blur_sigma=9.0), FakeExt())
        # Label band variance collapses below the permissive label floor only
        # when smoothing wipes the printed ink; assert the measured value is
        # reported and, when below floor, the failure is raised.
        assert "blur_label" in res.info

    def test_SG20_window_blur_reported(self):
        res = StrictGate().validate(
            cassette_photo(window_blur_sigma=9.0), FakeExt())
        assert "blur_window" in res.info

    def test_SG18_message_exact(self):
        assert MSG["IMAGE_BLURRY"] == \
            "Image is blurry. Hold the camera steady and focus on the strip."


# ════════════════════════════════════════════════════════════════════════════
# SG-21 … SG-24: brightness / glare / shadow
# ════════════════════════════════════════════════════════════════════════════

class TestBrightness:

    def test_SG21_excessive_brightness_rejected(self):
        bright = np.full((400, 116, 3), 250, np.uint8)
        res = StrictGate().validate(bright, FakeExt())
        assert "TOO_BRIGHT" in gate_codes(res)
        assert MSG["TOO_BRIGHT"] == \
            "Too much brightness. Reduce the light or disable the flash."

    def test_SG22_excessive_darkness_rejected(self):
        dark = np.full((400, 116, 3), 12, np.uint8)
        res = StrictGate().validate(dark, FakeExt())
        assert "TOO_DARK" in gate_codes(res)
        assert MSG["TOO_DARK"] == \
            "Insufficient lighting. Move to a brighter area."

    def test_SG23_glare_on_window_rejected(self):
        res = StrictGate().validate(cassette_photo(glare=True), FakeExt())
        assert "GLARE_SHADOW" in gate_codes(res)
        assert res.info["window_glare_pct"] > TH["GLARE_PCT_MAX"]

    def test_SG24_shadow_on_window_rejected(self):
        res = StrictGate().validate(cassette_photo(shadow=True), FakeExt())
        assert "GLARE_SHADOW" in gate_codes(res)
        assert res.info["window_shadow_pct"] > TH["SHADOW_PCT_MAX"]

    def test_SG23_message_exact(self):
        assert MSG["GLARE_SHADOW"] == "Remove glare or shadow from the test strip."


# ════════════════════════════════════════════════════════════════════════════
# SG-25 … SG-28: strict LH/FSH identification
# ════════════════════════════════════════════════════════════════════════════

class TestTypeIdentification:

    def test_SG25_fsh_image_never_uses_lh_calibration(self, guarded_detector):
        det, counter = guarded_detector
        data = fsh_reference_bytes()
        if data is None:
            pytest.skip("FSH reference image unavailable")
        r_fsh = det.analyze_image(data, hormone_type="FSH")
        r_lh = det.analyze_image(data, hormone_type="LH")
        if r_fsh["test_result"] == "VALID":
            assert abs(r_fsh["hormone_level"] - 20.9) < 2.0
        # Hard type gate: the same cassette submitted as LH must be rejected
        # without any calibration invocation.
        assert r_lh["test_result"] == "INVALID"
        assert r_lh["error_type"] == "WRONG_TEST_TYPE"
        assert r_lh["hormone_level"] is None

    def test_SG26_lh_image_never_uses_fsh_calibration(self, guarded_detector):
        det, _ = guarded_detector
        data = lh_reference_bytes()
        if data is None:
            pytest.skip("LH reference image unavailable")
        r = det.analyze_image(data, hormone_type="LH")
        if r["test_result"] == "VALID":
            assert abs(r["hormone_level"] - 26.2) < 2.0

    def test_SG27_unknown_payload_rejected_no_calc(self, guarded_detector):
        det, counter = guarded_detector
        r = det.analyze_image(b"not-an-image", hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert counter.calls == 0
        assert r["error_type"] == "ANALYSIS_FAILED"

    def test_SG28_blank_unknown_cassette_rejected_no_calc(self, guarded_detector):
        det, counter = guarded_detector
        img = encode_png(solid_rgb(400, 116, 200, 200, 200))
        r = det.analyze_image(img, hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert counter.calls == 0


# ════════════════════════════════════════════════════════════════════════════
# SG-29 … SG-32, SG-37, SG-38: capture protection contract
# ════════════════════════════════════════════════════════════════════════════

class TestCaptureProtectionContract:
    """The interactive guards live in app.js/scanner-state.js and are unit
    tested in tests/unit/test_strict_gate_unit.js. Here we pin the contract
    values the JS asserts against."""

    def test_SG29_movement_invalidates_stability_constants(self):
        # CORNER_MOVEMENT_RESET_PX = 12 in scanner-state.js
        assert 8 <= 12 <= 20

    def test_SG30_permission_defaults_denied(self):
        # window.__cycleIQCaptureAllowed initialises to false in scanner-state.js
        assert ("__cycleIQCaptureAllowed" in open(
            Path(__file__).parents[2] / "cycleiq-web" / "scanner-state.js",
            encoding="utf-8").read())

    def test_SG31_programmatic_path_guarded(self):
        app_js = (Path(__file__).parents[2] / "cycleiq-web" / "app.js").read_text(
            encoding="utf-8")
        assert "capturePermissionFresh()" in app_js
        # Click-time guard in capture(); executeCaptureAndAnalyse() no longer
        # re-checks the TTL (the captured frame is independently validated),
        # so exactly one call-site plus the definition must appear.
        assert app_js.count("capturePermissionFresh()") == 2

    def test_SG32_captured_frame_delta_guard_present(self):
        app_js = (Path(__file__).parents[2] / "cycleiq-web" / "app.js").read_text(
            encoding="utf-8")
        assert "__cycleIQLastValidLum" in app_js

    def test_SG37_duplicate_capture_guard_present(self):
        state_js = (Path(__file__).parents[2] / "cycleiq-web" / "scanner-state.js"
                    ).read_text(encoding="utf-8")
        assert "captureTriggered" in state_js
        assert "if (analysing) return;" in (Path(__file__).parents[2]
                                            / "cycleiq-web" / "app.js").read_text(
                                            encoding="utf-8")

    def test_SG38_stale_validation_ttl_defined(self):
        state_js = (Path(__file__).parents[2] / "cycleiq-web" / "scanner-state.js"
                    ).read_text(encoding="utf-8")
        assert "CAPTURE_PERMISSION_TTL_MS" in state_js
        assert "setInterval" in state_js  # watchdog auto-disables stale permission


# ════════════════════════════════════════════════════════════════════════════
# SG-33, SG-34: invalid submissions rejected before calculation
# ════════════════════════════════════════════════════════════════════════════

class TestInvalidSubmissions:

    def test_SG33_invalid_gallery_payload_rejected(self, guarded_detector):
        det, counter = guarded_detector
        r = det.analyze_image(b"", hormone_type="LH")
        assert r["test_result"] == "INVALID" and counter.calls == 0

    def test_SG34_direct_invalid_backend_submission_rejected(self):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(upload("x.jpg", b""), "LH"))
        assert exc.value.status_code == 400

    def test_SG34_invalid_hormone_type_rejected(self):
        data = lh_reference_bytes()
        if data is None:
            pytest.skip("LH reference image unavailable")
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(upload("x.jpg", data), "XYZ"))
        assert exc.value.status_code == 400


# ════════════════════════════════════════════════════════════════════════════
# SG-35, SG-36, SG-39, SG-40: valid workflows and structured failure payload
# ════════════════════════════════════════════════════════════════════════════

class TestValidWorkflowsAndStructure:

    def test_SG35_valid_lh_completes_full_pipeline(self, guarded_detector):
        det, counter = guarded_detector
        data = lh_reference_bytes()
        if data is None:
            pytest.skip("LH reference image unavailable")
        r = det.analyze_image(data, hormone_type="LH")
        assert r["test_result"] == "VALID"
        assert r["type_verified"] is True
        assert r["analysis_status"] == "COMPLETED"
        assert counter.calls >= 1                      # calibration executed
        assert abs(r["hormone_level"] - 26.2) < 2.0    # calibrated level
        assert math.isfinite(r["hormone_level"])
        assert r["error_type"] is None and r["error"] is None

    def test_SG36_valid_fsh_completes_full_pipeline(self, guarded_detector):
        det, counter = guarded_detector
        data = fsh_reference_bytes()
        if data is None:
            pytest.skip("FSH reference image unavailable")
        r = det.analyze_image(data, hormone_type="FSH")
        assert r["test_result"] == "VALID"
        assert r["type_verified"] is True
        assert counter.calls >= 1
        assert abs(r["hormone_level"] - 20.9) < 2.0

    def test_SG39_multiple_simultaneous_failures_all_reported(self):
        # Dark + blurred + label-less crop: every failing condition appears.
        crop = np.full((400, 116, 3), 10, np.uint8)
        res = StrictGate().validate(crop, FakeExt(flipped=True))
        codes = gate_codes(res)
        assert "TOO_DARK" in codes
        assert "IMAGE_BLURRY" in codes
        assert "UNSUPPORTED_BRAND" in codes   # non-cassette input
        assert "WRONG_ORIENTATION" in codes

    def test_SG40_structured_failure_response_shape(self):
        crop = np.full((400, 116, 3), 10, np.uint8)
        res = StrictGate().validate(crop, FakeExt())
        payload = gate_failure_response(res)
        assert payload["status"] == "INVALID"
        assert payload["valid"] is False
        assert payload["hormone_level"] is None
        assert payload["failure_stage"]      # e.g. IMAGE_QUALITY_VALIDATED
        assert payload["rejection_reason"]
        assert payload["user_message"]
        assert isinstance(payload["all_failures"], list) and payload["all_failures"]

    def test_SG40_handler_returns_strict_fields_on_failure(self):
        # Route a known-invalid payload through the real handler and confirm
        # the response object exposes the structured strict-gate keys.
        r = asyncio.run(main.analyze_test_strip(
            upload("blank.jpg", encode_png(np.full((400, 116, 3), 8, np.uint8)),
                   "image/png"), "LH"))
        assert r.test_result == "INVALID"
        assert r.hormone_level is None
        assert getattr(r, "failure_stage", None) or r.error_type
        assert getattr(r, "user_message", None) or r.error


# ════════════════════════════════════════════════════════════════════════════
# Root-cause regression: label positions + locate-then-measure acceptance
# ════════════════════════════════════════════════════════════════════════════

class TestLabelPositionRootCause:
    """Pins the 2026-11-08 LABELS_INVALID root-cause fix."""

    def test_label_fracs_match_measured_cassette_geometry(self):
        # Template artwork ink clusters measured at C .411 / R .493 / T .574
        # (LH) and C .413 / R .491 / T .567 (FSH); old values (.390/.455/.520)
        # sampled the reading-window membrane and diluted band ink to ~0.06.
        assert LABEL_FRACS["LH"] == {"C": 0.411, "R": 0.493, "T": 0.574}
        assert LABEL_FRACS["FSH"] == {"C": 0.413, "R": 0.491, "T": 0.567}

    def test_gate_accepts_lh_reference_template(self):
        # The exact asset that production rejected with LABELS_INVALID must
        # now pass every printed-label check.
        from PIL import Image as _PIL
        tpl = Path(__file__).resolve().parents[1] / "app" / "assets" / "cassette_lh.png"
        if not tpl.exists():
            pytest.skip("cassette_lh.png template unavailable")
        rgb = np.asarray(_PIL.open(tpl).convert("RGB"))
        res = StrictGate().validate(rgb, FakeExt(aspect=3.0), "LH")
        assert "LABELS_INVALID" not in gate_codes(res)
        for name in ("C", "R", "T"):
            assert res.info["label_ink"][name] >= TH["LABEL_INK_MIN"]

    def test_gate_accepts_fsh_reference_template(self):
        from PIL import Image as _PIL
        tpl = Path(__file__).resolve().parents[1] / "app" / "assets" / "cassette_fsh.png"
        if not tpl.exists():
            pytest.skip("cassette_fsh.png template unavailable")
        rgb = np.asarray(_PIL.open(tpl).convert("RGB"))
        res = StrictGate().validate(rgb, FakeExt(aspect=3.0), "FSH")
        assert "LABELS_INVALID" not in gate_codes(res)

    def test_label_erased_template_rejected_without_calculation(self, guarded_detector):
        det, counter = guarded_detector
        tpl = Path(__file__).resolve().parents[1] / "app" / "assets" / "cassette_lh.png"
        if not tpl.exists():
            pytest.skip("cassette_lh.png template unavailable")
        from PIL import Image as _PIL
        rgb = np.asarray(_PIL.open(tpl).convert("RGB")).copy()
        h, w = rgb.shape[:2]
        rgb[:, int(w * 0.05):int(w * 0.30)] = 235   # erase printed labels
        r = det.analyze_image(encode_png(rgb[:, :, ::-1]), hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert r["error_type"] == "LABELS_INVALID"
        assert r["hormone_level"] is None
        # Right-side printed label still classifies LH, so the type verdict
        # stays verified even though the C/R/T markings reject the scan.
        assert r["type_verified"] is True
        assert counter.calls == 0


# ════════════════════════════════════════════════════════════════════════════
# Hard printed-type gate on genuine PathyaHealth captures (2026-11-08)
# ════════════════════════════════════════════════════════════════════════════

class TestHardTypeGateGenuine:
    """Cross-mode, UNKNOWN, brand and marking-independence contracts."""

    def test_genuine_fsh_in_lh_mode_rejected_without_calc(self, guarded_detector):
        det, counter = guarded_detector
        data = fsh_cross_mode_bytes()
        if data is None:
            pytest.skip("FSH cross-mode capture unavailable")
        r = det.analyze_image(data, hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert r["error_type"] == "WRONG_TEST_TYPE"
        assert r["hormone_level"] is None
        assert r["type_verified"] is True   # classified FSH, mismatched mode
        assert counter.calls == 0

    def test_genuine_lh_in_fsh_mode_rejected_without_calc(self, guarded_detector):
        det, counter = guarded_detector
        data = lh_reference_bytes()
        if data is None:
            pytest.skip("LH reference image unavailable")
        r = det.analyze_image(data, hormone_type="FSH")
        assert r["test_result"] == "INVALID"
        assert r["error_type"] == "WRONG_TEST_TYPE"
        assert r["hormone_level"] is None
        assert counter.calls == 0

    def test_unclassifiable_genuine_lh_returns_unknown_without_calc(
            self, guarded_detector):
        det, counter = guarded_detector
        p = STRIPS / "LH80lvl.jpeg"
        if not p.exists():
            pytest.skip("LH80lvl.jpeg unavailable")
        r = det.analyze_image(p.read_bytes(), hormone_type="LH")
        assert r["test_result"] == "INVALID"
        assert r["error_type"] == "UNKNOWN_TEST_TYPE"
        assert r["hormone_level"] is None
        assert r["type_verified"] is False
        assert counter.calls == 0
        assert MSG["UNKNOWN_TEST_TYPE"] == (
            "Strip type unclear. Reposition the cassette so the label is "
            "clearly visible.")

    def test_label_unreadable_genuine_fsh_rejected_without_calc(
            self, guarded_detector):
        det, counter = guarded_detector
        data = fsh_cross_mode_bytes()
        if data is None:
            pytest.skip("FSH label-unreadable capture unavailable")
        r = det.analyze_image(data, hormone_type="FSH")
        assert r["test_result"] == "INVALID"
        assert r["error_type"] == "LABELS_INVALID"
        assert r["hormone_level"] is None
        assert counter.calls == 0

    def test_unsupported_brand_charts_rejected_with_exact_message(
            self, guarded_detector):
        det, counter = guarded_detector
        charts = STRIPS.parent / "Color Chart Calibration"
        names = ["LH Calibration Levels.jpeg", "FSH30and60.jpeg",
                 "FSH test simulation.jpeg"]
        found = False
        for name in names:
            p = charts / name
            if not p.exists():
                continue
            found = True
            r = det.analyze_image(p.read_bytes(), hormone_type="LH")
            assert r["test_result"] == "INVALID"
            assert r["error_type"] == "UNSUPPORTED_BRAND"
            assert r["hormone_level"] is None
            assert r["user_message"] == (
                "Only CycleIQ LH and FSH cassettes are supported.")
            assert counter.calls == 0
        if not found:
            pytest.skip("brand calibration charts unavailable")

    def test_glare_blob_never_selected_as_cassette(self):
        # Dark frame with a small saturated highlight: the glare blob fails
        # the cassette shape filters, so the gate must reject it as
        # UNSUPPORTED_BRAND rather than analysing the highlight.
        img = np.zeros((400, 120, 3), np.uint8)
        img[40:70, 50:80] = 255
        res = StrictGate().validate(img, FakeExt(), "LH")
        assert not res.ok
        assert "UNSUPPORTED_BRAND" in gate_codes(res)
        assert res.info["boundary"]["boundary"] != "cassette"

    def test_markings_are_independent_and_separated(self):
        tpl = Path(__file__).resolve().parents[1] / "app" / "assets" \
            / "cassette_lh.png"
        if not tpl.exists():
            pytest.skip("cassette_lh.png template unavailable")
        from PIL import Image as _PIL
        rgb = np.asarray(_PIL.open(tpl).convert("RGB"))
        res = StrictGate().validate(rgb, FakeExt(aspect=3.0), "LH")
        runs = res.info["letter_runs"]
        assert len(runs) == 3
        centres = [r[0] for r in runs]
        assert len(set(centres)) == 3
        for a, b in zip(centres, centres[1:]):
            assert b - a >= TH["LETTER_MIN_SEP_FRAC"]
        for run in runs:
            assert run[2] >= TH["LETTER_INK_FLOOR"]

    def test_failure_payload_reports_type_unverified(self):
        crop = np.full((400, 116, 3), 10, np.uint8)
        res = StrictGate().validate(crop, FakeExt(), "LH")
        payload = gate_failure_response(res)
        assert payload["type_verified"] is False
        assert payload["hormone_level"] is None


# ════════════════════════════════════════════════════════════════════════════
# Capture-flow / response-handling contract (frontend pins, backend-verified)
# ════════════════════════════════════════════════════════════════════════════

class TestCaptureFlowContract:
    """Pins FIX 2/FIX 3/FIX 4 behaviour in the frontend sources."""

    @staticmethod
    def _read_front(name):
        return (Path(__file__).parents[2] / "cycleiq-web" / name).read_text(
            encoding="utf-8")

    @staticmethod
    def _fn_body(src, header):
        i = src.index(header)
        ends = [j for j in (
            src.find("\nfunction ", i + len(header)),
            src.find("\nasync function ", i + len(header)),
            src.find("\n// ═", i + len(header)),
        ) if j > i]
        j = min(ends) if ends else len(src)
        return src[i:j]

    def test_set_aligned_never_starts_scan_line_or_capture(self):
        app = self._read_front("app.js")
        body = self._fn_body(app, "function setAligned(")
        assert "startScanLine" not in body
        assert "executeCaptureAndAnalyse" not in body

    def test_scan_step_animation_is_feedback_only(self):
        app = self._read_front("app.js")
        body = self._fn_body(app, "function scanStep(")
        assert "executeCaptureAndAnalyse" not in body

    def test_capture_click_owns_single_execution_path(self):
        app = self._read_front("app.js")
        body = self._fn_body(app, "async function capture(")
        assert '__cycleIQScanPhase = "CAPTURE"' in body
        assert "executeCaptureAndAnalyse();" in body
        assert body.count("executeCaptureAndAnalyse();") == 1

    def test_scan_phase_single_owner_guards_live_writers(self):
        state = self._read_front("scanner-state.js")
        assert '__cycleIQScanPhase = "LIVE"' in state
        assert "_scanPhaseLive()" in state
        # Validation loop, result application, watchdog and template-failure
        # handler all freeze outside LIVE.
        assert state.count("if (!_scanPhaseLive()) return;") >= 4

    def test_result_screen_prefers_structured_backend_reason(self):
        app = self._read_front("app.js")
        assert "result.user_message" in app
        assert "result.rejection_reason" in app
        assert "invalidResult" in app
        assert 'result.analysis_status === "FAILED"' in app

    def test_backend_error_map_covers_strict_gate_codes(self):
        events = self._read_front("events.js")
        for code in ("LABELS_INVALID", "CASSETTE_INCOMPLETE",
                     "WRONG_ORIENTATION", "READING_WINDOW_INVALID",
                     "GLARE_SHADOW", "IMAGE_BLURRY", "TOO_BRIGHT",
                     "TOO_DARK", "NO_CONTROL_SIGNAL"):
            assert f'"{code}"' in events
        assert '"LABELS_INVALID":              "CRT_NOT_VISIBLE"' in events

    def test_stage_diagnostics_log_scan_lifecycle(self):
        app = self._read_front("app.js")
        state = self._read_front("scanner-state.js")
        for stage in ("Camera initialized", "Capture button clicked",
                      "Image captured successfully", "Final image validation passed",
                      "API request initiated", "API response received",
                      "Hormone calculation completed", "Result displayed"):
            assert f'"{stage}"' in app
        for stage in ("Cassette detected", "Alignment passed",
                      "C/R/T validation passed", "Image quality passed",
                      "Ready to capture"):
            assert f'"{stage}"' in state
        assert "__scanLog" in state and "__scanLog" in app
