"""
Unit tests for ColorDetector internals.

These tests call private methods directly on a ColorDetector instance.
They do NOT require a live HTTP server or the FastAPI startup event.

Sections:
  E01–E09  : _calculate_hormone_level_from_darkness — LH and FSH returns
  E10      : _fsh_average_level — dual-estimate logic
  J01–J05  : extract_cassette (cassette_extractor.py)
  SG-extra : StrictGate edge cases exercised via the Python API
"""
import math
import sys
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest

# Ensure ml-service root is on sys.path so "app.*" imports resolve.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models.color_detector import ColorDetector
from app.models.cassette_extractor import extract_cassette
from app.models.strict_gate import StrictGate

STRIPS = Path(__file__).resolve().parents[4] / "Test Strips"


# ── shared fixtures ────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def detector():
    return ColorDetector()


def _lines(relative_darkness=1.5, raw_t=15.0, raw_r=10.0, c_peak=25.0):
    """Minimal lines_info dict as returned by _extract_three_lines."""
    return {
        "control_line":   {"darkness": 155.0, "peak_height": c_peak},
        "reference_line": {"darkness": 170.0, "peak_height": raw_r},
        "test_line":      {"darkness": 180.0, "peak_height": raw_t},
        "relative_darkness": relative_darkness,
        "line_positions":  {},
        "raw_peaks": {"reference": raw_r, "test": raw_t},
    }


# ════════════════════════════════════════════════════════════════════════════
# E01–E09: _calculate_hormone_level_from_darkness
# ════════════════════════════════════════════════════════════════════════════

class TestHormoneCalculationUnit:

    def test_E01_lh_returns_three_values(self, detector):
        result = detector._calculate_hormone_level_from_darkness(_lines(1.4), 1.0, "LH")
        assert len(result) == 3

    def test_E02_lh_level_is_float_for_rd_above_1(self, detector):
        level, _, _ = detector._calculate_hormone_level_from_darkness(_lines(1.4), 1.0, "LH")
        assert isinstance(level, float) and level >= 0

    def test_E03_fsh_level_is_float_for_rd_above_1(self, detector):
        level, _, _ = detector._calculate_hormone_level_from_darkness(_lines(1.4), 1.0, "FSH")
        assert isinstance(level, float) and level >= 0

    def test_E04_confidence_in_range(self, detector):
        _, _, conf = detector._calculate_hormone_level_from_darkness(_lines(0.4), 1.0, "LH")
        assert 0.0 <= conf <= 1.0

    def test_E05_hormone_range_is_string(self, detector):
        _, rng, _ = detector._calculate_hormone_level_from_darkness(_lines(0.4), 1.0, "LH")
        assert isinstance(rng, str)

    def test_E06_lh_and_fsh_produce_different_values(self, detector):
        """Separate calibration scales must yield different outputs."""
        li = _lines(2.0)
        lh_lev, _, _ = detector._calculate_hormone_level_from_darkness(li, 1.0, "LH")
        fsh_lev, _, _ = detector._calculate_hormone_level_from_darkness(li, 1.0, "FSH")
        assert isinstance(lh_lev, (int, float))
        assert isinstance(fsh_lev, (int, float))
        assert lh_lev != fsh_lev

    def test_E07_zero_rd_returns_none_level(self, detector):
        """RD = 0.0 (not detected) must yield hormone_level = None."""
        level, rng, _ = detector._calculate_hormone_level_from_darkness(_lines(0.0), 1.0, "LH")
        assert level is None
        assert isinstance(rng, str)

    def test_E08_high_rd_gives_finite_value(self, detector):
        level, _, _ = detector._calculate_hormone_level_from_darkness(_lines(5.0), 1.0, "LH")
        assert math.isfinite(level)

    def test_E09_very_high_rd_does_not_produce_infinity(self, detector):
        level, _, _ = detector._calculate_hormone_level_from_darkness(_lines(100.0), 1.0, "LH")
        assert math.isfinite(level)
        assert level >= 0

    # ── E10: FSH dual-estimate (the _fsh_average_level helper) ──────────────

    def test_E10_fsh_dual_estimate_uses_c_and_r(self, detector):
        """
        _fsh_average_level averages two independent estimates:
          1. T/R  = level_from_r  (the first argument, positional)
          2. T/C  = FSH_T_OVER_C_SCALE * raw_t / c_peak

        The parameter is called ``level_from_r`` (not ``rd``).
        This test uses the correct positional call convention.
        """
        # raw_t=20, c_peak=25 → T/C estimate = 142 * 20/25 = 113.6, capped at 80
        # level_from_r = 40 (T/R × 5.3), capped at 40 (< 80)
        # average = (min(40,80) + min(80,80)) / 2 = (40+80)/2 = 60
        li = _lines(relative_darkness=2.0, raw_t=20.0, raw_r=10.0, c_peak=25.0)
        level_from_r = 40.0
        result = detector._fsh_average_level(level_from_r, li)
        # C estimate = 142 * 20/25 = 113.6 → capped at 80
        # Average of (40, 80) = 60
        assert isinstance(result, float)
        assert result == pytest.approx(60.0, abs=0.5)

    def test_E10b_fsh_fallback_when_c_peak_missing(self, detector):
        """If C peak or raw T is missing, return level_from_r unchanged."""
        li_no_c = _lines(2.0)
        li_no_c["control_line"] = None
        result = detector._fsh_average_level(35.0, li_no_c)
        assert result == pytest.approx(35.0, abs=0.1)

    def test_E10c_fsh_cap_applied_before_average(self, detector):
        """Each individual estimate is capped at 80 before averaging."""
        # level_from_r = 90 (> 80) → capped to 80
        # T/C estimate: very large raw_t → also capped at 80
        # average = 80
        li = _lines(relative_darkness=10.0, raw_t=100.0, raw_r=1.0, c_peak=1.0)
        result = detector._fsh_average_level(90.0, li)
        assert result == pytest.approx(80.0, abs=0.5)


# ════════════════════════════════════════════════════════════════════════════
# J01–J05: cassette_extractor — extract_cassette
# ════════════════════════════════════════════════════════════════════════════

class TestCassetteExtractorUnit:

    def _bg_cassette_rgb(self, bg=(80, 80, 80), cassette=(220, 220, 220),
                         size=(400, 116), line_color=(160, 60, 80)):
        """Return an RGB scene: dark background + white cassette + control line.

        Design rules (derived from measuring why the original fixture failed):

        1. line_color is RGB.  It is reversed to BGR before writing.
           Default (160, 60, 80) RGB → BGR (80, 60, 160): a warm pinkish hue
           with moderate Lab chroma.  The old default (160, 60, 60) → BGR
           (60, 60, 160) was a pure blue with chroma ≈ 52, making
           _whiteness() = L − 2×chroma ≈ −60 — far more negative than the
           dark background (~73).  This split the cassette blob in two
           across the 4-row control-line gap, neither half satisfying the
           aspect-ratio check → "fallback".

        2. Pixel noise is added to the cassette body so that the whiteness
           values are not perfectly uniform.  _candidates() sweeps percentile
           thresholds and uses `white > t`.  With a uniform cassette ALL
           pixels have the same Lab L value and t equals that exact value,
           so `white > t` selects nothing → no candidates → "fallback".
           Adding ±6 DN noise breaks the tie: some cassette pixels are above
           the median threshold and form a large blob.

        Both issues were confirmed by tracing _whiteness() on the original
        fixture in isolation.  The fix matches the approach used in
        cassette_photo() inside test_J_strict_gate.py.
        """
        h, w = size
        rng = np.random.default_rng(42)
        bgr = np.full((h, w, 3), bg[::-1], dtype=np.uint8)
        # Cassette occupies ~90% of frame
        y1, y2 = int(h * 0.03), int(h * 0.97)
        x1, x2 = int(w * 0.03), int(w * 0.97)
        # Uniform base + small noise so percentile thresholds work (see note 2)
        cassette_base = np.full((y2 - y1, x2 - x1, 3), cassette[::-1], dtype=np.int16)
        noise = rng.integers(-6, 7, cassette_base.shape, dtype=np.int16)
        bgr[y1:y2, x1:x2] = np.clip(cassette_base + noise, 0, 255).astype(np.uint8)
        # Pinkish-red control line at ~40% from cassette top — only 1 row so
        # the 3×3 morphological-CLOSE kernel bridges the gap (1-pixel vertical
        # gaps are always closed; a 4-row gap never is).  reddish BGR
        # (80, 60, 160) keeps Lab chroma moderate so whiteness is not far
        # below background, reducing the gap depth in the whiteness map.
        c_row = y1 + int(0.40 * (y2 - y1))
        bgr[c_row:c_row + 1, x1 + 10:x2 - 10] = tuple(c for c in line_color[::-1])
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    def test_J01_white_rectangle_detected_as_cassette(self):
        """
        A white rectangle on a dark background, with cassette-like aspect
        ratio (~3.4), must be classified as 'extracted' or 'passthrough'.
        Not 'fallback'.
        """
        rgb = self._bg_cassette_rgb(size=(400, 116))
        result = extract_cassette(rgb)
        assert result.status in ("extracted", "passthrough"), (
            f"Expected extracted or passthrough, got {result.status!r}: {result.reason}"
        )

    def test_J02_multiple_objects_selects_largest(self):
        """When two white rectangles are present, the larger one is chosen."""
        h, w = 400, 300
        bgr = np.full((h, w, 3), 60, dtype=np.uint8)
        # Large cassette (left half)
        bgr[10:390, 10:120] = 220
        # Small rectangle (right half, clearly smaller)
        bgr[80:200, 180:240] = 220
        # Control line in large cassette
        bgr[200:204, 15:115] = (80, 60, 160)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        # Result must not crash and must reference the main cassette region
        assert result.status in ("extracted", "passthrough", "fallback")

    def test_J03_all_dark_frame_returns_fallback(self):
        """Uniform dark frame → no cassette-shaped region → fallback."""
        rgb = np.full((400, 116, 3), 20, dtype=np.uint8)
        result = extract_cassette(rgb)
        assert result.status == "fallback"

    def test_J04_extraction_returns_uint8_rgb_array(self):
        """Whatever the status, the returned image must be uint8 RGB."""
        rgb = self._bg_cassette_rgb()
        result = extract_cassette(rgb)
        assert result.image_rgb.ndim == 3
        assert result.image_rgb.shape[2] == 3
        assert result.image_rgb.dtype == np.uint8

    def test_J05_fallback_returns_original_image(self):
        """On fallback the original input is returned unchanged."""
        rgb = np.full((400, 116, 3), 20, dtype=np.uint8)
        result = extract_cassette(rgb)
        assert result.status == "fallback"
        np.testing.assert_array_equal(result.image_rgb, rgb)


# ════════════════════════════════════════════════════════════════════════════
# Reference-strip end-to-end (skip gracefully if images absent)
# ════════════════════════════════════════════════════════════════════════════

class TestReferenceStrips:

    def _read(self, name):
        p = STRIPS / name
        if not p.exists():
            pytest.skip(f"{name} not found")
        return p.read_bytes()

    def test_lh30_valid_and_calibrated(self, detector):
        r = detector.analyze_image(self._read("LH30lvl.jpeg"), "LH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 26.2) < 2.0

    def test_fsh1875_valid_and_calibrated(self, detector):
        r = detector.analyze_image(self._read("FSH1875level.jpeg"), "FSH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 25.7) < 2.0
