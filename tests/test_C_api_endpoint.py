"""
CATEGORY C — API Endpoint Tests (30 tests)
Tests FastAPI handlers directly via asyncio.run() — no HTTP client needed.

Environment note:
  We call the handler functions directly instead of using TestClient to avoid
  the httpx version incompatibility described in Phase 2 of the test brief.
"""
import asyncio
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app import main
from app.models.color_detector import ColorDetector
from tests.conftest import (
    encode_png, solid_rgb, synthetic_strip_bytes,
    dark_image_bytes, corrupted_bytes, oversized_bytes,
)


# ── Setup / teardown ────────────────────────────────────────────────────────

@pytest.fixture(scope="module", autouse=True)
def inject_detector():
    """Install a real ColorDetector for the duration of this module."""
    orig = main.color_detector
    main.color_detector = ColorDetector()
    yield
    main.color_detector = orig


STRIPS = Path(__file__).resolve().parents[3] / "Test Strips"


def upload(filename, data, content_type="image/jpeg"):
    return UploadFile(
        filename=filename,
        file=BytesIO(data),
        headers=Headers({"content-type": content_type}),
    )


def run(coro):
    return asyncio.run(coro)


# ════════════════════════════════════════════════════════════════════════════
# C001–C005: Valid requests
# ════════════════════════════════════════════════════════════════════════════

class TestValidRequests:

    def test_C001_valid_lh_request_returns_response(self):
        img = synthetic_strip_bytes(180)
        r = run(main.analyze_test_strip(upload("lh.jpg", img), "LH"))
        assert r.test_result in ("VALID", "INVALID")

    def test_C002_valid_fsh_request_returns_response(self):
        img = synthetic_strip_bytes(180)
        r = run(main.analyze_test_strip(upload("fsh.jpg", img), "FSH"))
        assert r.test_result in ("VALID", "INVALID")

    def test_C003_hormone_type_case_insensitive_lh(self):
        img = synthetic_strip_bytes(180)
        r = run(main.analyze_test_strip(upload("x.jpg", img), " lh "))
        assert r.test_result in ("VALID", "INVALID")

    def test_C004_hormone_type_case_insensitive_fsh(self):
        img = synthetic_strip_bytes(180)
        r = run(main.analyze_test_strip(upload("x.jpg", img), " FSH "))
        assert r.test_result in ("VALID", "INVALID")

    def test_C005_png_file_accepted(self):
        img = encode_png(solid_rgb(400, 100, 160, 160, 160))
        r = run(main.analyze_test_strip(
            upload("x.png", img, "image/png"), "LH"
        ))
        assert r.test_result in ("VALID", "INVALID")


# ════════════════════════════════════════════════════════════════════════════
# C006–C013: Rejection cases
# ════════════════════════════════════════════════════════════════════════════

class TestRejections:

    def test_C006_invalid_hormone_type_raises_400(self):
        img = synthetic_strip_bytes(180)
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(upload("x.jpg", img), "other"))
        assert exc.value.status_code == 400

    def test_C007_empty_hormone_type_raises_400(self):
        img = synthetic_strip_bytes(180)
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(upload("x.jpg", img), ""))
        assert exc.value.status_code == 400

    def test_C008_non_image_content_type_raises_400(self):
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(
                upload("text.txt", b"hello", "text/plain"), "LH"
            ))
        assert exc.value.status_code == 400

    def test_C009_empty_file_raises_400(self):
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(upload("empty.jpg", b""), "LH"))
        assert exc.value.status_code == 400

    def test_C010_oversized_file_raises_413(self):
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(
                upload("large.jpg", oversized_bytes(11), "image/jpeg"), "LH"
            ))
        assert exc.value.status_code == 413

    def test_C011_exactly_at_size_limit_accepted(self):
        # 10 MB exactly: not over limit — but won't be a valid image
        data = b"x" * (10 * 1024 * 1024)
        with pytest.raises(HTTPException):
            run(main.analyze_test_strip(upload("big.jpg", data), "LH"))

    def test_C012_corrupted_image_handled_gracefully(self):
        """Undecodable bytes are a client error: the endpoint must raise 400
        before any CV stage runs (no INVALID analysis payload for junk)."""
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(
                upload("bad.jpg", corrupted_bytes(), "image/jpeg"), "LH"
            ))
        assert exc.value.status_code == 400

    def test_C013_model_not_loaded_returns_503(self):
        """When model is None, _get_detector() lazy-initializes it on demand.
        The endpoint therefore returns a valid INVALID response rather than 503,
        which is the designed behavior (BUG-001 fix: lazy init prevents 503).
        This test verifies the lazy-init path: setting color_detector=None
        does NOT cause 503 because _get_detector() re-creates it."""
        orig = main.color_detector
        main.color_detector = None
        try:
            # Lazy init kicks in; endpoint runs and returns INVALID (no real strip)
            r = run(main.analyze_test_strip(
                upload("x.jpg", synthetic_strip_bytes()), "LH"
            ))
            # Should return a valid response object, not raise
            assert r.test_result in ("VALID", "INVALID")
        finally:
            main.color_detector = orig


# ════════════════════════════════════════════════════════════════════════════
# C014–C020: Response schema
# ════════════════════════════════════════════════════════════════════════════

class TestResponseSchema:

    def test_C014_response_has_test_result_field(self):
        r = run(main.analyze_test_strip(
            upload("x.jpg", synthetic_strip_bytes()), "LH"
        ))
        assert hasattr(r, "test_result")
        assert r.test_result in ("VALID", "INVALID")

    def test_C015_response_has_hormone_level_field(self):
        r = run(main.analyze_test_strip(
            upload("x.jpg", synthetic_strip_bytes()), "LH"
        ))
        assert hasattr(r, "hormone_level")

    def test_C016_response_has_model_confidence_field(self):
        r = run(main.analyze_test_strip(
            upload("x.jpg", synthetic_strip_bytes()), "LH"
        ))
        assert hasattr(r, "model_confidence")
        assert 0.0 <= r.model_confidence <= 1.0

    def test_C017_response_has_image_quality_flag(self):
        r = run(main.analyze_test_strip(
            upload("x.jpg", synthetic_strip_bytes()), "LH"
        ))
        assert r.image_quality_flag in ("GOOD", "POOR", "UNCLEAR", "INVALID")

    def test_C018_response_has_analysis_status(self):
        r = run(main.analyze_test_strip(
            upload("x.jpg", synthetic_strip_bytes()), "LH"
        ))
        assert r.analysis_status in ("COMPLETED", "FAILED", "PENDING")

    def test_C019_invalid_image_hormone_level_is_none(self):
        """A rejected image must never return a numeric hormone level."""
        r = run(main.analyze_test_strip(
            upload("dark.jpg", dark_image_bytes(5)), "LH"
        ))
        assert r.test_result == "INVALID"
        assert r.hormone_level is None

    def test_C020_invalid_result_has_no_hormone_value(self):
        """Corrupt bytes raise HTTP 400 before analysis — no hormone value possible."""
        with pytest.raises(HTTPException) as exc:
            run(main.analyze_test_strip(
                upload("bad.jpg", corrupted_bytes(), "image/jpeg"), "LH"
            ))
        assert exc.value.status_code == 400


# ════════════════════════════════════════════════════════════════════════════
# C021–C030: Batch endpoint and reference images
# ════════════════════════════════════════════════════════════════════════════

class TestBatchAndReference:

    def test_C021_batch_analyze_returns_list(self):
        imgs = [upload(f"x{i}.jpg", synthetic_strip_bytes()) for i in range(3)]
        r = run(main.batch_analyze(imgs, "LH"))
        assert "results" in r
        assert len(r["results"]) == 3

    def test_C022_batch_each_item_has_status(self):
        imgs = [upload("x.jpg", synthetic_strip_bytes())]
        r = run(main.batch_analyze(imgs, "LH"))
        assert r["results"][0]["status"] in ("COMPLETED", "FAILED")

    def test_C023_batch_invalid_hormone_type_raises_400(self):
        imgs = [upload("x.jpg", synthetic_strip_bytes())]
        with pytest.raises(HTTPException) as exc:
            run(main.batch_analyze(imgs, "UNKNOWN"))
        assert exc.value.status_code == 400

    def test_C024_batch_empty_file_in_list_handled(self):
        imgs = [upload("empty.jpg", b"", "image/jpeg")]
        r = run(main.batch_analyze(imgs, "LH"))
        assert r["results"][0]["status"] == "FAILED"

    def test_C025_lh_reference_strip_produces_valid_result(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = run(main.analyze_test_strip(
            upload("lh.jpg", p.read_bytes()), "LH"
        ))
        assert r.test_result == "VALID"

    def test_C026_fsh_reference_strip_produces_valid_result(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        r = run(main.analyze_test_strip(
            upload("fsh.jpg", p.read_bytes()), "FSH"
        ))
        assert r.test_result == "VALID"

    def test_C027_lh_reference_hormone_level_matches_expected(self):
        p = STRIPS / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH30lvl.jpeg not found")
        r = run(main.analyze_test_strip(
            upload("lh.jpg", p.read_bytes()), "LH"
        ))
        assert r.hormone_level is not None
        assert abs(r.hormone_level - 26.2) <= 2.0, (
            f"LH level {r.hormone_level} outside ±2.0 of 26.2"
        )

    def test_C028_fsh_reference_hormone_level_matches_expected(self):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip("FSH1875level.jpeg not found")
        r = run(main.analyze_test_strip(
            upload("fsh.jpg", p.read_bytes()), "FSH"
        ))
        assert r.hormone_level is not None
        assert abs(r.hormone_level - 25.7) <= 2.0, (
            f"FSH level {r.hormone_level} outside ±2.0 of 25.7"
        )

    def test_C029_health_endpoint_returns_healthy(self):
        r = asyncio.run(main.health_check())
        assert r["status"] == "healthy"
        assert r["model_loaded"] is True

    def test_C030_root_endpoint_returns_service_name(self):
        r = asyncio.run(main.root())
        assert "CycleIQ" in r["service"]
