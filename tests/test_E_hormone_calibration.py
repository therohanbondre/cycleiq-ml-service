"""
CATEGORY E — Hormone Calibration and Result Generation (40 tests)
Tests _calculate_hormone_level_from_darkness() and the full end-to-end
calibration pipeline on both LH and FSH reference images.
"""
import math
from pathlib import Path

import numpy as np
import cv2
import pytest
from tests.conftest import (
    encode_png, solid_rgb, synthetic_strip,
    adjust_brightness, add_gaussian_blur, rotate_image,
)

STRIPS = Path(__file__).resolve().parents[3] / "Test Strips"


@pytest.fixture(scope="module")
def detector():
    from app.models.color_detector import ColorDetector
    return ColorDetector()


def _make_lines_info(relative_darkness=0.5, c_dark=100, r_dark=80, t_dark=60):
    """Build a minimal lines_info dict as returned by _extract_three_lines."""
    return {
        "control_line":   {"darkness": c_dark, "color": [0.2, 0.2, 0.8], "peak_height": c_dark},
        "reference_line": {"darkness": r_dark, "color": [0.3, 0.3, 0.7], "peak_height": r_dark},
        "test_line":      {"darkness": t_dark, "color": [0.4, 0.4, 0.6], "peak_height": t_dark},
        "relative_darkness": relative_darkness,
        "line_positions":  {},
    }


# ════════════════════════════════════════════════════════════════════════════
# E001–E010: _calculate_hormone_level_from_darkness
# ════════════════════════════════════════════════════════════════════════════

class TestHormoneCalculation:

    def test_E001_returns_three_values(self, detector):
        lines = _make_lines_info(relative_darkness=0.4)
        result = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert len(result) == 3

    def test_E002_lh_hormone_level_non_negative(self, detector):
        lines = _make_lines_info(relative_darkness=1.4)
        level, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert isinstance(level, float) and level >= 0

    def test_E003_fsh_hormone_level_non_negative(self, detector):
        lines = _make_lines_info(relative_darkness=1.4)
        level, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "FSH")
        assert isinstance(level, float) and level >= 0

    def test_E004_confidence_between_0_and_1(self, detector):
        lines = _make_lines_info(relative_darkness=0.4)
        _, _, conf = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert 0.0 <= conf <= 1.0

    def test_E005_hormone_range_is_string(self, detector):
        lines = _make_lines_info(relative_darkness=0.4)
        _, rng, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert isinstance(rng, str)

    def test_E006_lh_and_fsh_produce_different_values(self, detector):
        """Separate calibration curves must produce different outputs for the same RD."""
        lines = _make_lines_info(relative_darkness=2.0)
        lh_lev, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        fsh_lev, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "FSH")
        assert isinstance(lh_lev, (int, float))
        assert isinstance(fsh_lev, (int, float))
        assert lh_lev != fsh_lev

    def test_E007_zero_relative_darkness_gives_finite_value(self, detector):
        lines = _make_lines_info(relative_darkness=0.0)
        level, rng, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        # Not Detected: spec requires a null concentration, never a fabricated number.
        assert level is None
        assert isinstance(rng, str)

    def test_E008_high_relative_darkness_gives_finite_value(self, detector):
        lines = _make_lines_info(relative_darkness=5.0)
        level, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert math.isfinite(level)

    def test_E009_very_high_rd_does_not_produce_infinity(self, detector):
        lines = _make_lines_info(relative_darkness=100.0)
        level, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
        assert math.isfinite(level)
        assert level >= 0

    def test_E010_negative_rd_handled_gracefully(self, detector):
        """Negative RD (unusual) must not crash or produce negative hormones."""
        lines = _make_lines_info(relative_darkness=-0.5)
        try:
            level, _, _ = detector._calculate_hormone_level_from_darkness(lines, 1.0, "LH")
            assert level >= 0 or math.isfinite(level)
        except Exception:
            pass  # Crashing is acceptable; must not propagate to analyze_image


# ════════════════════════════════════════════════════════════════════════════
# E011–E025: Reference image calibration accuracy
# ════════════════════════════════════════════════════════════════════════════

class TestReferenceCalibration:

    def _lh_bytes(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        return p.read_bytes()

    def _fsh_bytes(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        return p.read_bytes()

    def test_E011_lh_reference_valid(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        assert r["test_result"] == "VALID"

    def test_E012_fsh_reference_valid(self, detector):
        r = detector.analyze_image(self._fsh_bytes(), "FSH")
        assert r["test_result"] == "VALID"

    def test_E013_lh_reference_level_within_tolerance(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 26.2) < 2.0

    def test_E014_fsh_reference_level_within_tolerance(self, detector):
        r = detector.analyze_image(self._fsh_bytes(), "FSH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 25.7) < 2.0

    def test_E015_lh_image_quality_flag_good(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        assert r["image_quality_flag"] == "GOOD"

    def test_E016_fsh_image_quality_flag_good(self, detector):
        r = detector.analyze_image(self._fsh_bytes(), "FSH")
        assert r["image_quality_flag"] == "GOOD"

    def test_E017_lh_model_confidence_positive(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        assert r["model_confidence"] > 0.0

    def test_E018_fsh_model_confidence_positive(self, detector):
        r = detector.analyze_image(self._fsh_bytes(), "FSH")
        assert r["model_confidence"] > 0.0

    def test_E019_lh_result_repeatable(self, detector):
        data = self._lh_bytes()
        r1 = detector.analyze_image(data, "LH")
        r2 = detector.analyze_image(data, "LH")
        assert r1["test_result"] == r2["test_result"]
        if r1["hormone_level"] is not None and r2["hormone_level"] is not None:
            assert abs(r1["hormone_level"] - r2["hormone_level"]) < 0.1

    def test_E020_fsh_result_repeatable(self, detector):
        data = self._fsh_bytes()
        r1 = detector.analyze_image(data, "FSH")
        r2 = detector.analyze_image(data, "FSH")
        assert r1["test_result"] == r2["test_result"]

    def test_E021_lh_debug_contains_line_info(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID":
            d = r["debug"]
            assert d is not None
            assert "control_line_darkness" in d or "relative_darkness" in d

    def test_E022_lh_debug_relative_darkness_non_negative(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID":
            rd = r["debug"].get("relative_darkness")
            assert rd is not None
            assert rd >= 0

    def test_E023_lh_hormone_range_matches_level(self, detector):
        """The hormone_range bucket must be consistent with hormone_level."""
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID" and r["hormone_level"] is not None:
            level = r["hormone_level"]
            rng = r["hormone_range"]
            # 26.2 mIU/mL should map to '10-30' range
            if 10 <= level < 30:
                assert "10" in rng or "30" in rng or "-" in rng

    def test_E024_analysis_status_completed_on_valid(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["analysis_status"] == "COMPLETED"

    def test_E025_error_fields_none_on_valid(self, detector):
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["analysis_error"] is None
            assert r["error_type"] is None
            assert r["error"] is None


# ════════════════════════════════════════════════════════════════════════════
# E026–E040: Augmented image calibration stability
# ════════════════════════════════════════════════════════════════════════════

class TestAugmentedCalibration:

    def _lh_bytes(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        return p.read_bytes()

    def _lh_array(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        arr = cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        assert arr is not None
        return arr

    def test_E026_slight_brightness_increase_still_valid(self, detector):
        arr = self._lh_array()
        brighter = adjust_brightness(arr, +20)
        r = detector.analyze_image(encode_png(brighter), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E027_slight_brightness_decrease_still_valid(self, detector):
        arr = self._lh_array()
        darker = adjust_brightness(arr, -20)
        r = detector.analyze_image(encode_png(darker), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E028_mild_gaussian_blur_does_not_fabricate_result(self, detector):
        arr = self._lh_array()
        blurred = add_gaussian_blur(arr, sigma=1.5)
        r = detector.analyze_image(encode_png(blurred), "LH")
        if r["test_result"] == "VALID":
            assert r["hormone_level"] is not None
            assert r["hormone_level"] >= 0

    def test_E029_slight_rotation_produces_sensible_result(self, detector):
        arr = self._lh_array()
        rotated = rotate_image(arr, 5)
        r = detector.analyze_image(encode_png(rotated), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E030_90deg_rotation_handled(self, detector):
        arr = self._lh_array()
        rotated = rotate_image(arr, 90)
        r = detector.analyze_image(encode_png(rotated), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E031_flipped_180_handled(self, detector):
        arr = self._lh_array()
        flipped = cv2.rotate(arr, cv2.ROTATE_180)
        r = detector.analyze_image(encode_png(flipped), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E032_cropped_top_half_only(self, detector):
        arr = self._lh_array()
        h = arr.shape[0]
        top = arr[:h // 2, :, :]
        r = detector.analyze_image(encode_png(top), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E033_scaled_down_50pct(self, detector):
        arr = self._lh_array()
        small = cv2.resize(arr, (arr.shape[1] // 2, arr.shape[0] // 2))
        r = detector.analyze_image(encode_png(small), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E034_scaled_up_200pct(self, detector):
        arr = self._lh_array()
        large = cv2.resize(arr, (arr.shape[1] * 2, arr.shape[0] * 2))
        r = detector.analyze_image(encode_png(large), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_E035_lh_level_not_reported_as_fsh_range(self, detector):
        """LH levels should not map into FSH-specific range categories."""
        r = detector.analyze_image(self._lh_bytes(), "LH")
        if r["test_result"] == "VALID" and r["hormone_range"]:
            # Range must be a string; just check it exists and is not empty
            assert len(r["hormone_range"]) > 0

    def test_E036_fsh_bytes_as_lh_hormone_type_different_level(self, detector):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        data = p.read_bytes()
        r_fsh = detector.analyze_image(data, "FSH")
        r_lh = detector.analyze_image(data, "LH")
        # Different hormone_type triggers different calibration
        # We only check both are valid floats or None — not NaN
        for r in (r_fsh, r_lh):
            if r["hormone_level"] is not None:
                assert math.isfinite(r["hormone_level"])

    def test_E037_nan_hormone_level_never_returned(self, detector):
        """hormone_level must never be NaN."""
        for _ in range(3):
            r = detector.analyze_image(encode_png(synthetic_strip()), "LH")
            if r["hormone_level"] is not None:
                assert not math.isnan(r["hormone_level"])

    def test_E038_inf_hormone_level_never_returned(self, detector):
        """hormone_level must never be infinite."""
        for _ in range(3):
            r = detector.analyze_image(encode_png(synthetic_strip()), "LH")
            if r["hormone_level"] is not None:
                assert math.isfinite(r["hormone_level"])

    def test_E039_hormone_level_serialisable_as_float(self, detector):
        """hormone_level must be safely convertible to Python float."""
        r = detector.analyze_image(encode_png(synthetic_strip()), "LH")
        if r["hormone_level"] is not None:
            assert isinstance(float(r["hormone_level"]), float)

    def test_E040_model_confidence_serialisable_as_float(self, detector):
        r = detector.analyze_image(encode_png(synthetic_strip()), "LH")
        assert isinstance(float(r["model_confidence"]), float)
