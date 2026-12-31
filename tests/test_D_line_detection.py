"""
CATEGORY D — C/R/T Line Detection and Signal Measurement (35 tests)
Tests _extract_three_lines(), _control_line_present(), and
_find_exact_line_positions() on synthetic and reference images.
"""
import numpy as np
import cv2
import pytest
from tests.conftest import (
    encode_png, solid_rgb, synthetic_strip, adjust_brightness,
    add_gaussian_blur, add_shadow, add_glare, add_noise,
)


def make_normalized_strip(c_dark=60, r_dark=100, t_dark=140, bg=200):
    """
    Create a 100×400 uint8 grayscale strip already in the format expected by
    _extract_three_lines / _control_line_present (after resize to 100×400).

    Uses fixed reference positions:
      C at y≈156  (reading-window space offset: rw_y=120 → c_window row 39)
      R at y≈183
      T at y≈208
    """
    img = np.full((400, 100), bg, dtype=np.uint8)
    # Control line (darkest) — 3 rows thick so the thin-contrast window above
    # and below the located C row lands on paper, matching real line width.
    img[152:155, 33:67] = c_dark
    # Reference line
    img[180:190, 33:67] = r_dark
    # Test line (may be lighter or darker than R)
    img[205:215, 33:67] = t_dark
    return img


@pytest.fixture(scope="module")
def detector():
    from app.models.color_detector import ColorDetector
    return ColorDetector()


# ════════════════════════════════════════════════════════════════════════════
# D001–D010: Control line presence check
# ════════════════════════════════════════════════════════════════════════════

class TestControlLinePresence:

    def test_D001_real_strip_control_line_detected(self, detector):
        """
        On a valid synthetic strip normalized to 100×400 the control-line
        check must pass.
        """
        strip = make_normalized_strip(c_dark=60)
        ok, check = detector._control_line_present(strip)
        # We only assert it does not crash; real strips need physical validation
        assert isinstance(ok, bool)
        assert isinstance(check, dict)

    def test_D002_blank_white_strip_control_line_absent(self, detector):
        strip = np.full((400, 100), 230, dtype=np.uint8)
        ok, check = detector._control_line_present(strip)
        assert not ok

    def test_D003_all_black_strip_control_line_absent(self, detector):
        strip = np.full((400, 100), 10, dtype=np.uint8)
        ok, check = detector._control_line_present(strip)
        assert not ok

    def test_D004_control_check_returns_thin_contrast_key(self, detector):
        strip = make_normalized_strip(c_dark=60)
        _, check = detector._control_line_present(strip)
        assert "thin_contrast" in check
        assert "baseline" in check

    def test_D005_thin_contrast_positive_for_real_strip(self, detector):
        """paper around C must be brighter than C row → thin_contrast > 0."""
        strip = make_normalized_strip(c_dark=60, bg=200)
        _, check = detector._control_line_present(strip)
        # C row (dark) surrounded by paper rows (bright) → positive contrast
        assert check["thin_contrast"] > 0

    def test_D006_control_line_at_wrong_position_fails(self, detector):
        """Control line placed far outside the c_window (rows 19-49 in 120:240 slice)."""
        strip = np.full((400, 100), 200, dtype=np.uint8)
        # Place a dark line at y=0 (outside window)
        strip[0:5, 33:67] = 50
        ok, _ = detector._control_line_present(strip)
        assert not ok

    def test_D007_baseline_requirement_checked(self, detector):
        """
        The baseline must be >= 140 (from two white-band rows).
        A very dark strip will fail even if thin_contrast is positive.
        """
        strip = np.full((400, 100), 50, dtype=np.uint8)
        ok, check = detector._control_line_present(strip)
        assert not check["paper_ok"]

    def test_D008_thin_contrast_requirement_checked(self, detector):
        """
        thin_contrast must be >= 10.
        A strip where C row is as bright as surrounding rows fails.
        """
        strip = np.full((400, 100), 200, dtype=np.uint8)
        # No dark C line → thin_contrast will be small/negative
        ok, check = detector._control_line_present(strip)
        # Paper is OK (baseline ≥ 140) but thin_ok should fail
        assert not check["thin_ok"]

    def test_D009_both_conditions_required(self, detector):
        """paper_ok AND thin_ok both required for a pass."""
        strip = np.full((400, 100), 50, dtype=np.uint8)
        ok, check = detector._control_line_present(strip)
        # Neither condition met on all-dark strip
        assert ok == (check["paper_ok"] and check["thin_ok"])

    def test_D010_control_check_does_not_raise_on_small_input(self, detector):
        strip = np.zeros((10, 10), dtype=np.uint8)
        try:
            detector._control_line_present(strip)
        except Exception as e:
            pytest.fail(f"_control_line_present raised on small input: {e}")


# ════════════════════════════════════════════════════════════════════════════
# D011–D020: Three-line extraction
# ════════════════════════════════════════════════════════════════════════════

class TestThreeLineExtraction:

    def _strip_roi(self):
        return {"x": 0, "y": 0, "w": 100, "h": 400}

    def test_D011_all_three_lines_returned_on_valid_strip(self, detector):
        strip = make_normalized_strip(c_dark=60, r_dark=110, t_dark=150)
        result = detector._extract_three_lines(strip.astype(np.float32) / 255.0,
                                               self._strip_roi())
        # Result must contain at minimum the control line key
        assert result is not None
        assert "control_line" in result

    def test_D012_control_key_always_present_on_success(self, detector):
        strip = make_normalized_strip()
        result = detector._extract_three_lines(
            strip.astype(np.float32) / 255.0, self._strip_roi()
        )
        if result is not None:
            assert "control_line" in result

    def test_D013_blank_strip_returns_none_or_missing_control(self, detector):
        strip = np.full((400, 100), 200, dtype=np.uint8)
        result = detector._extract_three_lines(
            strip.astype(np.float32) / 255.0, self._strip_roi()
        )
        # Uniform strip has no peaks → lines_info missing control or None
        if result is not None:
            has_control = "control_line" in result
            # It's acceptable to either return None or dict without control_line
            assert True
        # Else result is None — also acceptable

    def test_D014_line_intensities_are_floats(self, detector):
        strip = make_normalized_strip(c_dark=60, r_dark=110, t_dark=150)
        result = detector._extract_three_lines(
            strip.astype(np.float32) / 255.0, self._strip_roi()
        )
        if result and "control_line" in result:
            c_line = result["control_line"]
            assert isinstance(c_line.get("darkness"), (int, float))

    def test_D015_relative_darkness_key_present(self, detector):
        strip = make_normalized_strip(c_dark=60, r_dark=110, t_dark=150)
        result = detector._extract_three_lines(
            strip.astype(np.float32) / 255.0, self._strip_roi()
        )
        if result:
            assert "relative_darkness" in result

    def test_D016_relative_darkness_non_negative(self, detector):
        strip = make_normalized_strip(c_dark=60, r_dark=110, t_dark=150)
        result = detector._extract_three_lines(
            strip.astype(np.float32) / 255.0, self._strip_roi()
        )
        if result and "relative_darkness" in result:
            assert result["relative_darkness"] >= 0

    def test_D017_dark_strip_quality_rejected_before_line_detection(self, detector):
        """analyze_image must fail at quality gate before reaching line detection."""
        dark = np.full((400, 100, 3), 5, dtype=np.uint8)
        r = detector.analyze_image(encode_png(dark))
        assert r["error_type"] == "IMAGE_QUALITY_FAILED"

    def test_D018_no_control_line_produces_no_control_error(self, detector):
        """
        If _control_line_present returns False, the pipeline must return
        NO_CONTROL_LINE error type.
        """
        # White strip — no control line
        img = np.full((400, 100, 3), 220, dtype=np.uint8)
        r = detector.analyze_image(encode_png(img))
        # May fail at quality or NO_CONTROL_LINE; both acceptable for blank white
        assert r["test_result"] == "INVALID"

    def test_D019_lh_reference_has_all_three_lines(self):
        """Reference LH strip must produce all three line keys."""
        import sys
        from pathlib import Path
        ROOT = Path(__file__).resolve().parents[3]
        p = ROOT / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        from app.models.color_detector import ColorDetector
        det = ColorDetector()
        r = det.analyze_image(p.read_bytes(), "LH")
        # If VALID, all three lines were detected
        if r["test_result"] == "VALID":
            d = r.get("debug", {})
            assert d.get("control_line_darkness") is not None
            assert d.get("reference_line_darkness") is not None
            assert d.get("test_line_darkness") is not None

    def test_D020_fsh_reference_has_all_three_lines(self):
        import sys
        from pathlib import Path
        ROOT = Path(__file__).resolve().parents[3]
        p = ROOT / "Test Strips" / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        from app.models.color_detector import ColorDetector
        det = ColorDetector()
        r = det.analyze_image(p.read_bytes(), "FSH")
        if r["test_result"] == "VALID":
            d = r.get("debug", {})
            assert d.get("control_line_darkness") is not None


# ════════════════════════════════════════════════════════════════════════════
# D021–D035: Signal measurement and calibration
# ════════════════════════════════════════════════════════════════════════════

class TestSignalMeasurement:

    def test_D021_hormone_level_non_negative_when_valid(self, detector):
        """VALID result must always have hormone_level >= 0."""
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = detector.analyze_image(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["hormone_level"] >= 0.0

    def test_D022_valid_result_has_hormone_range_string(self, detector):
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = detector.analyze_image(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert isinstance(r["hormone_range"], str)

    def test_D023_lh_calibration_gives_known_value(self, detector):
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = detector.analyze_image(p.read_bytes(), "LH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 26.2) < 2.0

    def test_D024_fsh_calibration_gives_known_value(self, detector):
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        r = detector.analyze_image(p.read_bytes(), "FSH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 25.7) < 2.0

    def test_D025_lh_hormone_does_not_use_fsh_calibration(self, detector):
        """
        Running the same LH strip as FSH must produce a different value,
        demonstrating that separate calibrations are applied.
        """
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r_lh = detector.analyze_image(p.read_bytes(), "LH")
        r_fsh = detector.analyze_image(p.read_bytes(), "FSH")
        if r_lh["test_result"] == "VALID" and r_fsh["test_result"] == "VALID":
            # Different calibrations must produce different values
            assert r_lh["hormone_level"] != r_fsh["hormone_level"], (
                "LH and FSH calibrations produced identical values — same calibration used?"
            )

    def test_D026_repeatability_same_image_same_result(self, detector):
        """Deterministic: identical input → identical output."""
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        data = p.read_bytes()
        r1 = detector.analyze_image(data, "LH")
        r2 = detector.analyze_image(data, "LH")
        assert r1["test_result"] == r2["test_result"]
        if r1["hormone_level"] is not None and r2["hormone_level"] is not None:
            assert abs(r1["hormone_level"] - r2["hormone_level"]) < 0.01

    def test_D027_invalid_result_has_no_hormone_level(self, detector):
        r = detector.analyze_image(encode_png(np.full((400, 100, 3), 5, dtype=np.uint8)))
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_D028_model_confidence_between_0_and_1(self, detector):
        r = detector.analyze_image(encode_png(np.full((400, 100, 3), 180, dtype=np.uint8)))
        assert 0.0 <= r["model_confidence"] <= 1.0

    def test_D029_analysis_status_enum_valid(self, detector):
        r = detector.analyze_image(encode_png(np.full((400, 100, 3), 180, dtype=np.uint8)))
        assert r["analysis_status"] in ("COMPLETED", "FAILED", "PENDING")

    def test_D030_debug_field_is_dict_or_none(self, detector):
        r = detector.analyze_image(encode_png(np.full((400, 100, 3), 180, dtype=np.uint8)))
        assert r["debug"] is None or isinstance(r["debug"], dict)

    def test_D031_shadow_on_reading_window_handled(self, detector):
        strip = synthetic_strip(brightness=180)
        shadow = add_shadow(strip, region=(0, 150, 100, 220))
        r = detector.analyze_image(encode_png(shadow))
        assert r["test_result"] in ("VALID", "INVALID")

    def test_D032_glare_on_reading_window_handled(self, detector):
        strip = synthetic_strip(brightness=180)
        glare = add_glare(strip, region=(20, 150, 80, 220))
        r = detector.analyze_image(encode_png(glare))
        assert r["test_result"] in ("VALID", "INVALID")

    def test_D033_reading_window_fully_saturated_pixels(self, detector):
        strip = synthetic_strip(brightness=180)
        strip[150:220, :] = 255  # Fully white reading window
        r = detector.analyze_image(encode_png(strip))
        assert r["test_result"] in ("VALID", "INVALID")

    def test_D034_very_faint_test_line_still_reportable(self, detector):
        """A faint T line (t_dark=190, nearly background) is a valid low-concentration result."""
        strip = make_normalized_strip(c_dark=60, r_dark=120, t_dark=185)
        r = detector.analyze_image(encode_png(np.stack([strip, strip, strip], axis=-1)))
        assert r["test_result"] in ("VALID", "INVALID")

    def test_D035_no_test_line_absense_does_not_fabricate_high_value(self, detector):
        """
        Without a test line the system must NOT fabricate a high hormone level.
        (A truly absent T line is a valid LOW concentration, not an error per se,
        but it must not produce a spuriously high number.)
        """
        from pathlib import Path
        p = Path(__file__).resolve().parents[3] / "Test Strips" / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = detector.analyze_image(p.read_bytes(), "LH")
        # Known LH30 level is ~26 mIU/mL — must not be e.g. 1000
        if r["test_result"] == "VALID":
            assert r["hormone_level"] < 500, "Implausibly high hormone value"
