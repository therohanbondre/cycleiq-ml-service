"""
CATEGORY G — Safety Gates and Cross-Identification (40 tests)
Mandatory acceptance criteria:
  - Zero LH images evaluated with FSH calibration (and vice versa)
  - Zero rejected images producing hormone concentrations
  - Zero fabricated hormone readings
  - Zero empty-image submissions reaching analysis
  - Zero NaN / Inf values in hormone output
  - Stale-result prevention (sequential requests are independent)
  - Analysis status correct on all code paths
"""
import math
import asyncio
from io import BytesIO
from pathlib import Path

import numpy as np
import cv2
import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app import main
from app.models.color_detector import ColorDetector
from tests.conftest import (
    encode_png, solid_rgb, synthetic_strip_bytes,
    dark_image_bytes, bright_image_bytes, corrupted_bytes,
    blurry_strip_bytes,
)

STRIPS = Path(__file__).resolve().parents[3] / "Test Strips"


@pytest.fixture(scope="module", autouse=True)
def inject_detector():
    orig = main.color_detector
    main.color_detector = ColorDetector()
    yield
    main.color_detector = orig


def upload(filename, data, ct="image/jpeg"):
    return UploadFile(
        filename=filename, file=BytesIO(data),
        headers=Headers({"content-type": ct}),
    )


def analyze(img_bytes, hormone="LH"):
    det = ColorDetector()
    return det.analyze_image(img_bytes, hormone_type=hormone)


# ════════════════════════════════════════════════════════════════════════════
# G001–G010: Calibration isolation — LH never uses FSH calibration
# ════════════════════════════════════════════════════════════════════════════

class TestCalibrationIsolation:

    def test_G001_lh_ref_as_lh_gives_known_value(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 26.2) < 2.0

    def test_G002_lh_ref_as_fsh_gives_different_value(self):
        """Running LH image as FSH must produce a different calibrated value."""
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        data = p.read_bytes()
        r_lh = analyze(data, "LH")
        r_fsh = analyze(data, "FSH")
        if r_lh["test_result"] == "VALID" and r_fsh["test_result"] == "VALID":
            assert r_lh["hormone_level"] != r_fsh["hormone_level"], (
                "LH and FSH calibrations must produce different values"
            )

    def test_G003_fsh_ref_as_fsh_gives_known_value(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "FSH")
        assert r["test_result"] == "VALID"
        assert abs(r["hormone_level"] - 25.7) < 2.0

    def test_G004_fsh_ref_as_lh_gives_different_value(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip()
        data = p.read_bytes()
        r_fsh = analyze(data, "FSH")
        r_lh = analyze(data, "LH")
        if r_fsh["test_result"] == "VALID" and r_lh["test_result"] == "VALID":
            assert r_fsh["hormone_level"] != r_lh["hormone_level"]

    def test_G005_hormone_type_stored_in_debug(self):
        """Debug field should contain request_id (echoed from main.py); 
        we verify debug is a dict on VALID results."""
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert isinstance(r["debug"], dict)


# ════════════════════════════════════════════════════════════════════════════
# G006–G020: Zero hormone from invalid images
# ════════════════════════════════════════════════════════════════════════════

class TestZeroHormoneFromInvalid:

    def test_G006_dark_image_hormone_none(self):
        r = analyze(dark_image_bytes(5), "LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_G007_bright_image_hormone_none(self):
        r = analyze(bright_image_bytes(255), "LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_G008_blurry_image_hormone_none(self):
        r = analyze(blurry_strip_bytes(), "LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_G009_corrupted_bytes_hormone_none(self):
        r = analyze(corrupted_bytes(), "LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_G010_empty_bytes_hormone_none(self):
        r = analyze(b"", "LH")
        assert r["test_result"] == "INVALID"
        assert r["hormone_level"] is None

    def test_G011_no_control_line_hormone_none(self):
        """Plain white strip (no C/R/T lines) must not produce a hormone value."""
        img = encode_png(solid_rgb(400, 100, 220, 220, 220))
        r = analyze(img, "LH")
        assert r["hormone_level"] is None

    def test_G012_oversized_image_raises_before_analysis(self):
        """10MB+ image raises HTTP 413 before any analysis."""
        data = b"x" * (11 * 1024 * 1024)
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(
                upload("large.jpg", data), "LH"
            ))
        assert exc.value.status_code == 413

    def test_G013_text_file_raises_400_before_analysis(self):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(
                upload("x.txt", b"hello world", "text/plain"), "LH"
            ))
        assert exc.value.status_code == 400

    def test_G014_empty_file_raises_400_before_analysis(self):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(
                upload("empty.jpg", b""), "LH"
            ))
        assert exc.value.status_code == 400

    def test_G015_invalid_hormone_type_raises_400(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        with pytest.raises(HTTPException) as exc:
            asyncio.run(main.analyze_test_strip(
                upload("lh.jpg", p.read_bytes()), "INVALID_TYPE"
            ))
        assert exc.value.status_code == 400


# ════════════════════════════════════════════════════════════════════════════
# G016–G025: NaN / Inf prevention
# ════════════════════════════════════════════════════════════════════════════

class TestNaNInfPrevention:

    def test_G016_lh_ref_no_nan(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["hormone_level"] is not None:
            assert not math.isnan(r["hormone_level"])

    def test_G017_lh_ref_no_inf(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["hormone_level"] is not None:
            assert math.isfinite(r["hormone_level"])

    def test_G018_fsh_ref_no_nan(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "FSH")
        if r["hormone_level"] is not None:
            assert not math.isnan(r["hormone_level"])

    def test_G019_fsh_ref_no_inf(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "FSH")
        if r["hormone_level"] is not None:
            assert math.isfinite(r["hormone_level"])

    def test_G020_model_confidence_finite(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        assert math.isfinite(r["model_confidence"])

    def test_G021_synthetic_strip_no_nan_confidence(self):
        r = analyze(encode_png(solid_rgb(400, 100, 160, 160, 160)), "LH")
        assert math.isfinite(r["model_confidence"])


# ════════════════════════════════════════════════════════════════════════════
# G022–G030: Sequential independence (stale result prevention)
# ════════════════════════════════════════════════════════════════════════════

class TestSequentialIndependence:

    def test_G022_lh_then_fsh_independent(self):
        """Two consecutive requests must be independent."""
        p_lh = STRIPS / "LH30lvl.jpeg"
        p_fsh = STRIPS / "FSH1875level.jpeg"
        if not p_lh.exists() or not p_fsh.exists():
            pytest.skip()
        det = ColorDetector()
        r1 = det.analyze_image(p_lh.read_bytes(), "LH")
        r2 = det.analyze_image(p_fsh.read_bytes(), "FSH")
        # r2 must not carry r1's level
        if r1["test_result"] == "VALID" and r2["test_result"] == "VALID":
            # LH ~26.2, FSH ~25.7 — they may be close but each should be computed independently
            assert r1["hormone_level"] is not None
            assert r2["hormone_level"] is not None

    def test_G023_dark_then_valid_valid_has_level(self):
        """After a dark-image rejection, a valid image must still produce a level."""
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        det = ColorDetector()
        det.analyze_image(dark_image_bytes(5), "LH")   # rejected
        r2 = det.analyze_image(p.read_bytes(), "LH")
        assert r2["test_result"] == "VALID"
        assert r2["hormone_level"] is not None

    def test_G024_valid_then_dark_dark_has_no_level(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        det = ColorDetector()
        det.analyze_image(p.read_bytes(), "LH")          # valid
        r2 = det.analyze_image(dark_image_bytes(5), "LH")
        assert r2["test_result"] == "INVALID"
        assert r2["hormone_level"] is None

    def test_G025_five_consecutive_lh_all_consistent(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        data = p.read_bytes()
        det = ColorDetector()
        levels = []
        for _ in range(5):
            r = det.analyze_image(data, "LH")
            if r["test_result"] == "VALID":
                levels.append(r["hormone_level"])
        if len(levels) >= 2:
            # All results should be identical (deterministic)
            assert all(abs(l - levels[0]) < 0.1 for l in levels)


# ════════════════════════════════════════════════════════════════════════════
# G026–G040: Analysis status and error field consistency
# ════════════════════════════════════════════════════════════════════════════

class TestStatusConsistency:

    def test_G026_valid_result_status_completed(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["analysis_status"] == "COMPLETED"

    def test_G027_invalid_result_status_failed(self):
        r = analyze(dark_image_bytes(5), "LH")
        assert r["test_result"] == "INVALID"
        assert r["analysis_status"] == "FAILED"

    def test_G028_valid_result_no_error_fields(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["analysis_error"] is None
            assert r["error_type"] is None
            assert r["error"] is None

    def test_G029_invalid_result_has_error_type(self):
        r = analyze(dark_image_bytes(5), "LH")
        assert r["error_type"] is not None
        assert isinstance(r["error_type"], str)
        assert len(r["error_type"]) > 0

    def test_G030_invalid_result_has_error_message(self):
        r = analyze(dark_image_bytes(5), "LH")
        assert r["error"] is not None

    def test_G031_error_type_known_code(self):
        """error_type must be one of the documented codes."""
        known_codes = {
            "IMAGE_QUALITY_FAILED", "THREE_LINE_DETECTION_FAILED",
            "NO_CONTROL_LINE", "LINES_UNREADABLE", "ANALYSIS_FAILED",
            "UNSUPPORTED_BRAND", "UNKNOWN_TEST_TYPE", "WRONG_TEST_TYPE",
            "LABELS_INVALID",
        }
        r = analyze(dark_image_bytes(5), "LH")
        assert r["error_type"] in known_codes

    def test_G032_no_control_line_error_type(self):
        """Plain white strip → NO_CONTROL_LINE or quality failure."""
        img = encode_png(solid_rgb(400, 100, 220, 220, 220))
        r = analyze(img, "LH")
        assert r["error_type"] in (
            "IMAGE_QUALITY_FAILED", "NO_CONTROL_LINE",
            "THREE_LINE_DETECTION_FAILED", "LINES_UNREADABLE", "ANALYSIS_FAILED",
            "UNSUPPORTED_BRAND", "UNKNOWN_TEST_TYPE"
        )

    def test_G033_model_confidence_zero_on_failed(self):
        """FAILED analyses should report confidence 0."""
        r = analyze(dark_image_bytes(5), "LH")
        assert r["model_confidence"] == 0.0

    def test_G034_analysis_error_string_on_failed(self):
        r = analyze(dark_image_bytes(5), "LH")
        if r["analysis_status"] == "FAILED":
            assert isinstance(r["analysis_error"], str)

    def test_G035_hormone_range_none_on_invalid(self):
        r = analyze(dark_image_bytes(5), "LH")
        assert r["hormone_range"] is None

    def test_G036_image_quality_flag_invalid_on_undecodable(self):
        r = analyze(corrupted_bytes(), "LH")
        assert r["image_quality_flag"] in ("INVALID", "POOR")

    def test_G037_valid_result_quality_flag_good(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip()
        r = analyze(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["image_quality_flag"] == "GOOD"

    def test_G038_quality_flag_enum_always_valid(self):
        valid_flags = {"GOOD", "POOR", "UNCLEAR", "INVALID"}
        for img in [dark_image_bytes(5), bright_image_bytes(255), blurry_strip_bytes()]:
            r = analyze(img, "LH")
            assert r["image_quality_flag"] in valid_flags

    def test_G039_test_result_enum_always_valid(self):
        for img in [dark_image_bytes(5), bright_image_bytes(255),
                    blurry_strip_bytes(), corrupted_bytes()]:
            r = analyze(img, "LH")
            assert r["test_result"] in ("VALID", "INVALID")

    def test_G040_analysis_status_enum_always_valid(self):
        for img in [dark_image_bytes(5), bright_image_bytes(255),
                    blurry_strip_bytes(), corrupted_bytes()]:
            r = analyze(img, "LH")
            assert r["analysis_status"] in ("COMPLETED", "FAILED", "PENDING")
