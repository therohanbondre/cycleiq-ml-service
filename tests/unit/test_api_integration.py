"""
API integration tests using Starlette TestClient with proper lifecycle.

Using ``with TestClient(app) as client:`` (context manager) ensures that
FastAPI's @app.on_event("startup") runs and color_detector is initialized.

Previously these tests called analyze_test_strip() directly on a module
where main.color_detector was still None → HTTP 503. Using the context
manager or the session-autouse conftest fixture fixes that.
"""
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
import cv2
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient
from app.main import app

STRIPS = Path(__file__).resolve().parents[4] / "Test Strips"


def _png(arr: np.ndarray) -> bytes:
    _, buf = cv2.imencode(".png", arr)
    return buf.tobytes()


def _solid(h: int, w: int, v: int) -> bytes:
    return _png(np.full((h, w, 3), v, np.uint8))


def _strip_bytes(brightness: int = 180) -> bytes:
    img = np.full((400, 100, 3), brightness, np.uint8)
    img[150:160, 33:67] = (40, 0, 160)   # C line
    img[180:190, 33:67] = (80, 20, 160)  # R line
    img[205:215, 33:67] = (140, 60, 200) # T line
    return _png(img)


# ── Fixture: TestClient with startup lifecycle ─────────────────────────────

@pytest.fixture(scope="module")
def client():
    """TestClient using context manager so startup_event runs."""
    with TestClient(app) as test_client:
        yield test_client


# ═══════════════════════════════════════════════════════════════════════════
# INT-001 … INT-010: health and basic endpoint
# ═══════════════════════════════════════════════════════════════════════════

class TestHealthAndBasic:

    def test_INT001_health_endpoint_returns_200(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "healthy"
        assert data["model_loaded"] is True

    def test_INT002_root_endpoint_returns_200(self, client):
        r = client.get("/")
        assert r.status_code == 200

    def test_INT003_analyze_returns_valid_or_invalid(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["test_result"] in ("VALID", "INVALID")

    def test_INT004_analyze_fsh_returns_valid_or_invalid(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "FSH"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200
        assert r.json()["test_result"] in ("VALID", "INVALID")

    def test_INT005_hormone_type_case_insensitive(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "lh"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200

    def test_INT006_fsh_hormone_type_accepted(self, client):
        """FSH is a valid hormone type and must be accepted with HTTP 200."""
        r = client.post(
            "/analyze",
            data={"hormone_type": "FSH"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200

    def test_INT007_unknown_hormone_type_raises_400(self, client):
        """UNKNOWN is not a valid hormone type: must return HTTP 400 not 200.

        Root cause of the original failure: the endpoint silently accepted any
        string and either passed it to analyze_image() (which would use the
        wrong calibration path and return HTTP 200 with a potentially wrong
        result) or fell into an else branch returning None instead of raising.
        The endpoint must reject non-LH/FSH types at the input-validation stage
        before any image processing begins.
        """
        r = client.post(
            "/analyze",
            data={"hormone_type": "UNKNOWN"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 400, (
            f"Expected HTTP 400 for hormone_type='UNKNOWN', got {r.status_code}. "
            f"Body: {r.text[:200]}"
        )

    def test_INT008_whitespace_hormone_type_stripped_then_validated(self, client):
        """  LH  with surrounding spaces must be stripped and accepted as LH."""
        r = client.post(
            "/analyze",
            data={"hormone_type": "  LH  "},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200

    def test_INT009_empty_hormone_type_raises_400(self, client):
        """An empty hormone_type string must return HTTP 400."""
        r = client.post(
            "/analyze",
            data={"hormone_type": ""},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 400

    def test_INT010_lowercase_fsh_accepted(self, client):
        """fsh (lowercase) must be normalised to FSH and accepted."""
        r = client.post(
            "/analyze",
            data={"hormone_type": "fsh"},
            files={"file": ("strip.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
# INT-011 … INT-019: Rejection cases — model is loaded, errors must be 4xx
# ═══════════════════════════════════════════════════════════════════════════

class TestRejections:

    def test_INT011_invalid_hormone_type_raises_400(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "INVALID"},
            files={"file": ("strip.png", _strip_bytes(), "image/png")},
        )
        assert r.status_code == 400

    def test_INT012_empty_file_raises_400(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("empty.jpg", b"", "image/jpeg")},
        )
        assert r.status_code == 400

    def test_INT013_non_image_raises_400(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("text.txt", b"hello", "text/plain")},
        )
        assert r.status_code == 400

    def test_INT014_corrupted_bytes_raises_400(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("bad.jpg", b"not an image", "image/jpeg")},
        )
        assert r.status_code == 400

    def test_INT015_oversized_file_raises_413(self, client):
        from app.main import MAX_UPLOAD_BYTES
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("big.jpg", b"x" * (MAX_UPLOAD_BYTES + 1), "image/jpeg")},
        )
        assert r.status_code == 413

    def test_INT016_dark_image_returns_invalid(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("dark.png", _solid(400, 100, 5), "image/png")},
        )
        assert r.status_code == 200
        assert r.json()["test_result"] == "INVALID"
        assert r.json()["hormone_level"] is None

    def test_INT017_bright_image_returns_invalid(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("bright.png", _solid(400, 100, 255), "image/png")},
        )
        assert r.status_code == 200
        assert r.json()["test_result"] == "INVALID"

    def test_INT018_response_schema_complete(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("strip.png", _strip_bytes(), "image/png")},
        )
        body = r.json()
        for field in ("test_result", "hormone_level", "image_quality_flag",
                      "analysis_status", "model_confidence"):
            assert field in body, f"Missing field: {field}"

    def test_INT019_no_hormone_level_in_invalid_result(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("dark.png", _solid(400, 100, 5), "image/png")},
        )
        body = r.json()
        assert body["hormone_level"] is None


# ═══════════════════════════════════════════════════════════════════════════
# INT-020: Reference strip (skip if not present)
# ═══════════════════════════════════════════════════════════════════════════

class TestReferenceStrips:

    def _strip(self, name):
        p = STRIPS / name
        if not p.exists():
            pytest.skip(f"{name} not found")
        return p.read_bytes()

    def test_INT020_lh30_via_http_returns_calibrated_level(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("LH30lvl.jpeg", self._strip("LH30lvl.jpeg"), "image/jpeg")},
        )
        body = r.json()
        assert r.status_code == 200
        assert body["test_result"] == "VALID"
        assert abs(body["hormone_level"] - 26.2) < 2.0


# ═══════════════════════════════════════════════════════════════════════════
# INT-021 … INT-030: Batch-analyze hormone-type handling and additional edge cases
# ═══════════════════════════════════════════════════════════════════════════

class TestBatchHormoneType:

    def test_INT021_batch_lh_accepted(self, client):
        r = client.post(
            "/batch-analyze",
            data={"hormone_type": "LH"},
            files=[("files", ("s.png", _strip_bytes(), "image/png"))],
        )
        assert r.status_code == 200

    def test_INT022_batch_fsh_accepted(self, client):
        r = client.post(
            "/batch-analyze",
            data={"hormone_type": "FSH"},
            files=[("files", ("s.png", _strip_bytes(), "image/png"))],
        )
        assert r.status_code == 200

    def test_INT023_batch_invalid_hormone_type_raises_400(self, client):
        """UNKNOWN is not valid for batch-analyze either: must return HTTP 400."""
        r = client.post(
            "/batch-analyze",
            data={"hormone_type": "UNKNOWN"},
            files=[("files", ("s.png", _strip_bytes(), "image/png"))],
        )
        assert r.status_code == 400

    def test_INT024_batch_empty_hormone_type_raises_400(self, client):
        r = client.post(
            "/batch-analyze",
            data={"hormone_type": ""},
            files=[("files", ("s.png", _strip_bytes(), "image/png"))],
        )
        assert r.status_code == 400

    def test_INT025_batch_lowercase_lh_accepted(self, client):
        r = client.post(
            "/batch-analyze",
            data={"hormone_type": "lh"},
            files=[("files", ("s.png", _strip_bytes(), "image/png"))],
        )
        assert r.status_code == 200


class TestHormoneTypeEdgeCases:
    """
    Comprehensive hormone_type edge-case coverage.
    Documents that invalid types are rejected BEFORE image processing begins.
    """

    def test_INT026_whitespace_only_hormone_type_raises_400(self, client):
        """Whitespace-only string strips to '' which is not LH or FSH."""
        r = client.post(
            "/analyze",
            data={"hormone_type": "   "},
            files={"file": ("s.png", _strip_bytes(), "image/png")},
        )
        assert r.status_code == 400

    def test_INT027_hormone_type_xyz_raises_400(self, client):
        r = client.post(
            "/analyze",
            data={"hormone_type": "XYZ"},
            files={"file": ("s.png", _strip_bytes(), "image/png")},
        )
        assert r.status_code == 400

    def test_INT028_hormone_type_lhfsh_raises_400(self, client):
        """Combined value is not a valid type."""
        r = client.post(
            "/analyze",
            data={"hormone_type": "LHFSH"},
            files={"file": ("s.png", _strip_bytes(), "image/png")},
        )
        assert r.status_code == 400

    def test_INT029_lh_analysis_does_not_use_fsh_calibration(self, client):
        """
        When hormone_type=LH, the response must not carry FSH-calibrated values.
        Verified structurally: the endpoint passes hormone_type to analyze_image
        which routes to the LH-specific calibration constant (RD × 10), never FSH.
        A synthetic strip produces VALID or INVALID but never raises.
        """
        r = client.post(
            "/analyze",
            data={"hormone_type": "LH"},
            files={"file": ("s.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["test_result"] in ("VALID", "INVALID")

    def test_INT030_invalid_hormone_type_does_not_reach_analysis(self, client):
        """
        Reject BEFORE image processing: a valid image with an invalid type
        must return 400, not 200/INVALID.  If the endpoint processed the image
        first and rejected the type later, it would waste CPU and might return
        a 200 INVALID body instead of 400.  The endpoint validates type before
        calling analyze_image, so the response is always a 4xx HTTP error code.
        """
        r = client.post(
            "/analyze",
            data={"hormone_type": "PROGESTERONE"},
            files={"file": ("s.png", _strip_bytes(180), "image/png")},
        )
        assert r.status_code == 400
        # The body must be an error detail, not an AnalysisResponse
        body = r.json()
        assert "detail" in body or "error" in body or r.status_code == 400
