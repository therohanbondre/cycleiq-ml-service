"""
CATEGORY L — Backend cassette-type verification gate.

Proves that a confidently identified wrong-type cassette is rejected with
error_type WRONG_TEST_TYPE BEFORE _calculate_hormone_level_from_darkness can
run, while the matching type still analyses normally. Uses the two reference
strips whose photos the extractor confirms as cassette-normalized
(passthrough): LH375Level.png and LH_sheet_150.png.
"""
from pathlib import Path

import pytest

from app.models.color_detector import ColorDetector

STRIPS = Path(__file__).resolve().parents[3] / "Test Strips"


def _strip_path(name):
    p = STRIPS / name
    return p if p.exists() else None


@pytest.fixture(scope="module")
def detector():
    return ColorDetector()


@pytest.mark.parametrize("name", ["LH375Level.png", "LH_sheet_150.png"])
def test_L001_matching_type_still_valid(detector, name):
    p = _strip_path(name)
    if p is None:
        pytest.skip("reference strip unavailable")
    r = detector.analyze_image(p.read_bytes(), hormone_type="LH")
    assert r["test_result"] == "VALID"
    assert r["error_type"] is None


@pytest.mark.parametrize("name", ["LH375Level.png", "LH_sheet_150.png"])
def test_L002_wrong_type_rejected_before_calculation(detector, name):
    p = _strip_path(name)
    if p is None:
        pytest.skip("reference strip unavailable")
    r = detector.analyze_image(p.read_bytes(), hormone_type="FSH")
    assert r["test_result"] == "INVALID"
    assert r["error_type"] == "WRONG_TEST_TYPE"
    assert r["hormone_level"] is None
    assert r["failure_stage"] == "TEST_TYPE_VALIDATED"
    dbg = r.get("debug") or {}
    codes = [f.get("code") for f in (r.get("all_failures") or [])]
    assert "WRONG_TEST_TYPE" in codes
    assert dbg.get("relative_darkness") is None  # calc stage never ran


def test_L003_type_gate_records_ncc_evidence(detector):
    p = _strip_path("LH375Level.png")
    if p is None:
        pytest.skip("reference strip unavailable")
    r = detector.analyze_image(p.read_bytes(), hormone_type="LH")
    dbg = (r.get("debug") or {}).get("strict_gate_ok_info") or {}
    assert "label_type_ncc" in dbg or r["error_type"] == "WRONG_TEST_TYPE"
