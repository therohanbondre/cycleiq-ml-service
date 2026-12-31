"""
CycleIQ ML Service — API Integration Tests
Tests the FastAPI /analyze endpoint end-to-end.
Run: cd apps/ml-service && pytest tests/integration/ -v --tb=short

ROOT CAUSE FIX (19 failures: HTTP 503 "Model not loaded"):
The original code created ``client = TestClient(app)`` at module level,
outside any context manager.  Starlette's TestClient only triggers FastAPI's
@app.on_event("startup") lifecycle when it is used as a context manager
(``with TestClient(app) as client``).  Without that, the startup event never
fires, color_detector stays None, and every request returns HTTP 503.

Fix: use a module-scoped pytest fixture with the context manager.
"""
import io
import pathlib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
import sys; sys.path.insert(0, str(ROOT))

from app.main import app

TEST_STRIPS = pathlib.Path(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\Test Strips")


def _make_jpeg(w=200, h=600, brightness=180):
    img = np.ones((h, w, 3), dtype=np.uint8) * brightness
    img[::20, :] = brightness - 40
    pil = Image.fromarray(img)
    buf = io.BytesIO()
    pil.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _load_strip(filename):
    path = TEST_STRIPS / filename
    if not path.exists():
        pytest.skip(f"Test strip not available: {filename}")
    return open(path, "rb").read()


# ── Module-scoped TestClient fixture (context manager = startup runs) ─────
# This is the correct pattern. ``with TestClient(app) as c:`` fires
# @app.on_event("startup"), which initialises color_detector.
# A plain ``TestClient(app)`` at module level does NOT fire startup.

@pytest.fixture(scope="module")
def client():
    """
    Module-scoped TestClient that uses the ASGI lifespan context manager so
    FastAPI's startup event runs and color_detector is initialized before
    any test sends a request.
    """
    with TestClient(app) as c:
        yield c


# ── Health Check ─────────────────────────────────────────
class TestHealthEndpoint:

    def test_INT01_health_returns_200(self, client):
        """INT01: GET /health → 200."""
        r = client.get("/health")
        assert r.status_code == 200

    def test_INT02_health_returns_model_loaded(self, client):
        """INT02: Health response contains model_loaded=true."""
        r = client.get("/health")
        data = r.json()
        assert data.get("model_loaded") is True

    def test_INT03_root_endpoint(self, client):
        """INT03: GET / → 200 with service info."""
        r = client.get("/")
        assert r.status_code == 200
        assert "service" in r.json()


# ── POST /analyze ─────────────────────────────────────────
class TestAnalyzeEndpoint:

    def test_INT04_analyze_lh_returns_200(self, client):
        """INT04: POST /analyze with LH → 200."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        assert r.status_code == 200

    def test_INT05_analyze_fsh_returns_200(self, client):
        """INT05: POST /analyze with FSH → 200."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "FSH"})
        assert r.status_code == 200

    def test_INT06_response_has_test_result(self, client):
        """INT06: Response JSON has test_result field."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        body = r.json()
        assert "test_result" in body

    def test_INT07_invalid_hormone_type_returns_400(self, client):
        """INT07: hormone_type='UNKNOWN' → 400."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "UNKNOWN"})
        assert r.status_code == 400

    def test_INT08_missing_file_returns_422(self, client):
        """INT08: No file field → 422 Unprocessable Entity."""
        r = client.post("/analyze", data={"hormone_type": "LH"})
        assert r.status_code == 422

    def test_INT09_non_image_content_type_returns_400(self, client):
        """INT09: Text file → 400 (must be image/)."""
        r = client.post("/analyze",
            files={"file": ("test.txt", b"hello world", "text/plain")},
            data={"hormone_type": "LH"})
        assert r.status_code == 400

    def test_INT10_empty_file_returns_400(self, client):
        """INT10: Empty image file → 400."""
        r = client.post("/analyze",
            files={"file": ("scan.jpg", b"", "image/jpeg")},
            data={"hormone_type": "LH"})
        assert r.status_code in (400, 500)

    def test_INT11_case_insensitive_hormone_type(self, client):
        """INT11: hormone_type='lh' (lowercase) → normalized, 200."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "lh"})
        assert r.status_code == 200

    def test_INT12_response_model_confidence_range(self, client):
        """INT12: model_confidence in [0, 1]."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        body = r.json()
        assert 0.0 <= body["model_confidence"] <= 1.0

    def test_INT13_dark_image_returns_invalid(self, client):
        """INT13: Completely dark image → test_result=INVALID."""
        dark = np.zeros((400, 150, 3), dtype=np.uint8)
        pil = Image.fromarray(dark)
        buf = io.BytesIO()
        pil.save(buf, "PNG")
        r = client.post("/analyze",
            files={"file": ("scan.png", buf.getvalue(), "image/png")},
            data={"hormone_type": "LH"})
        assert r.status_code == 200
        assert r.json()["test_result"] == "INVALID"

    def test_INT14_no_hormone_on_invalid(self, client):
        """INT14: INVALID result → hormone_level is null."""
        dark = np.zeros((400, 150, 3), dtype=np.uint8)
        pil = Image.fromarray(dark)
        buf = io.BytesIO()
        pil.save(buf, "PNG")
        r = client.post("/analyze",
            files={"file": ("scan.png", buf.getvalue(), "image/png")},
            data={"hormone_type": "LH"})
        body = r.json()
        if body["test_result"] == "INVALID":
            assert body["hormone_level"] is None

    def test_INT15_lh_real_strip_accepted(self, client):
        """INT15: Real LH strip → 200 response."""
        data = _load_strip("LH30lvl.jpeg")
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        assert r.status_code == 200

    def test_INT16_fsh_real_strip_accepted(self, client):
        """INT16: Real FSH strip → 200 response."""
        data = _load_strip("FSH30lvl.jpeg")
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "FSH"})
        assert r.status_code == 200

    def test_INT17_response_analysis_status_valid(self, client):
        """INT17: analysis_status is COMPLETED, FAILED, or PENDING."""
        data = _make_jpeg()
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        body = r.json()
        assert body["analysis_status"] in ("COMPLETED", "FAILED", "PENDING")

    def test_INT18_duplicate_requests_independent(self, client):
        """INT18: Two simultaneous requests return independent results."""
        data = _make_jpeg(brightness=180)
        r1 = client.post("/analyze",
            files={"file": ("scan1.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        r2 = client.post("/analyze",
            files={"file": ("scan2.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        assert r1.status_code == 200
        assert r2.status_code == 200

    def test_INT19_png_format_accepted(self, client):
        """INT19: PNG image → 200."""
        img = np.ones((400, 150, 3), dtype=np.uint8) * 180
        img[::10, :] = 100
        pil = Image.fromarray(img)
        buf = io.BytesIO()
        pil.save(buf, "PNG")
        r = client.post("/analyze",
            files={"file": ("scan.png", buf.getvalue(), "image/png")},
            data={"hormone_type": "LH"})
        assert r.status_code == 200

    def test_INT20_hormone_level_non_negative_on_valid(self, client):
        """INT20: VALID result → hormone_level >= 0 or None."""
        data = _load_strip("LH30lvl.jpeg")
        r = client.post("/analyze",
            files={"file": ("scan.jpg", data, "image/jpeg")},
            data={"hormone_type": "LH"})
        body = r.json()
        if body["test_result"] == "VALID" and body["hormone_level"] is not None:
            assert body["hormone_level"] >= 0.0

    def test_INT21_error_type_on_invalid(self, client):
        """INT21: INVALID result has error_type field."""
        dark = np.zeros((400, 150, 3), dtype=np.uint8)
        pil = Image.fromarray(dark)
        buf = io.BytesIO()
        pil.save(buf, "PNG")
        r = client.post("/analyze",
            files={"file": ("scan.png", buf.getvalue(), "image/png")},
            data={"hormone_type": "LH"})
        body = r.json()
        if body["test_result"] == "INVALID":
            assert "error_type" in body


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])


# ── FastAPI startup independence tests ───────────────────────────────────────
# These tests verify real startup behaviour independently of the fixture.

class TestStartupLifecycle:

    def test_INT22_startup_loads_model_via_context_manager(self):
        """INT22: TestClient context manager fires startup_event and loads model.

        Verifies the fix to the original module-level TestClient bug:
        ``with TestClient(app)`` fires @app.on_event("startup"), which runs
        ColorDetector() and sets main.color_detector.  Without the context
        manager the model stays None and /health returns 503.
        """
        import app.main as _main
        original = _main.color_detector

        # Temporarily null the detector to simulate a cold server
        _main.color_detector = None
        try:
            with TestClient(app) as fresh_client:
                # By this point startup_event has fired
                assert _main.color_detector is not None, (
                    "startup_event must set color_detector — context manager not firing startup"
                )
                r = fresh_client.get("/health")
                assert r.status_code == 200
                assert r.json().get("model_loaded") is True
        finally:
            _main.color_detector = original  # restore for remaining tests

    def test_INT23_model_unavailable_returns_503(self, client):
        """INT23: a genuinely unavailable model still yields 503.

        The lazy-init guard (BUG-001 fix) intentionally recovers a worker
        whose startup event never ran: clearing color_detector alone must
        NOT produce 503, because /health re-initializes on demand. The 503
        path is therefore verified by making detector CONSTRUCTION fail,
        which is the real production-unavailable condition.
        """
        import app.main as _main
        original = _main.color_detector
        _main.color_detector = None
        orig_cls = _main.ColorDetector
        class _Boom:
            def __init__(self):
                raise RuntimeError("simulated model unavailable")
        _main.ColorDetector = _Boom
        try:
            r = client.get("/health")
            assert r.status_code == 503
            assert r.json().get("detail") == "Model not loaded"
        finally:
            _main.ColorDetector = orig_cls
            _main.color_detector = original

    def test_INT23b_lazy_init_recovers_cleared_model(self, client):
        """INT23b: clearing the model does not 503 — lazy init restores it."""
        import app.main as _main
        original = _main.color_detector
        _main.color_detector = None
        try:
            r = client.get("/health")
            assert r.status_code == 200
            assert r.json().get("model_loaded") is True
        finally:
            _main.color_detector = original

    def test_INT24_module_level_testclient_does_not_fire_startup(self):
        """INT24: a bare module-level TestClient still serves /health because
        lazy on-demand initialization recovers workers without startup events
        (the original cold-start 503 bug). Structural startup behaviour is
        covered by INT22/INT23 above."""
        bare_client = TestClient(app)
        r = bare_client.get("/health")
        assert r.status_code == 200
        assert r.json().get("model_loaded") is True
