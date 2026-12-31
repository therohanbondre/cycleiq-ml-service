"""
conftest.py — pytest configuration and shared fixtures for CycleIQ test suite.

Environment fix:
  The previous TypeError: Client.__init__() got an unexpected keyword argument 'app'
  is caused by httpx >= 0.28 dropping the 'app' transport shorthand used by
  Starlette's TestClient in older releases.

  Resolution: use the starlette.testclient.TestClient directly (it bundles its
  own HTTPX transport and is unaffected by the httpx version).  Direct handler
  calls via asyncio.run() work without any HTTP layer at all.

  Dependencies required (do not change production requirements.txt):
      pip install pytest pytest-asyncio
      # httpx is NOT required for the tests in this suite.
"""

import io
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

# ---------------------------------------------------------------------------
# Ensure app package is importable when pytest is run from ml-service root
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Test Strips folder – resolved from any of the known project layouts so the
# genuine measured PathyaHealth cassettes are always found when present.
# NOTE: for this conftest file, parents[0]=tests, [1]=ml-service,
# [2]="Sample code by Claude", [3]="PathyaHealth 2".
_BASE = Path(__file__).resolve().parents[3]
_ROOT = Path(__file__).resolve().parents[1]
_STRIP_CANDIDATES = [
    _BASE / "Project Test Strip Analyser"
    / "Project Test Strip Analyser" / "Test Strips",                    # measured set
    _BASE / "Test Strips",                                             # project-root layout
    _ROOT.parents[1] / "Test Strips",                                  # repo sibling
]
STRIPS_DIR = next((p for p in _STRIP_CANDIDATES if p.exists()),
                  _STRIP_CANDIDATES[0])


# ---------------------------------------------------------------------------
# Image factory helpers
# ---------------------------------------------------------------------------

def encode_png(array: np.ndarray) -> bytes:
    """Encode a uint8 numpy array (H×W or H×W×3) to PNG bytes."""
    success, buf = cv2.imencode(".png", array)
    assert success, "cv2.imencode failed"
    return buf.tobytes()


def encode_jpeg(array: np.ndarray, quality: int = 90) -> bytes:
    """Encode a uint8 numpy array to JPEG bytes."""
    success, buf = cv2.imencode(".jpg", array, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert success, "cv2.imencode failed"
    return buf.tobytes()


def solid_rgb(h: int, w: int, r: int, g: int, b: int) -> np.ndarray:
    """Return a solid-colour H×W×3 uint8 image."""
    img = np.full((h, w, 3), (b, g, r), dtype=np.uint8)   # OpenCV is BGR
    return img


def synthetic_strip(
    brightness: int = 180,
    blur_sigma: float = 0.0,
    has_control_line: bool = True,
    control_color: tuple = (40, 0, 160),  # BGR dark-red/purple
) -> np.ndarray:
    """
    Minimal synthetic test-strip image (100×400 BGR).

    - White background
    - Red control line at y≈156 (matches _extract_three_lines C position)
    - Red reference line at y≈251 (R position)
    - Faint red test line at y≈352 (T position)
    """
    img = np.full((400, 100, 3), brightness, dtype=np.uint8)
    if has_control_line:
        img[150:160, 33:67] = control_color          # C line (dark)
        img[244:256, 33:67] = (80, 20, 160)          # R line
        img[344:356, 33:67] = (140, 60, 200)         # T line (faint)
    if blur_sigma > 0:
        img = cv2.GaussianBlur(img, (0, 0), blur_sigma)
    return img


def synthetic_strip_bytes(
    brightness: int = 180,
    blur_sigma: float = 0.0,
    has_control_line: bool = True,
) -> bytes:
    return encode_png(synthetic_strip(brightness, blur_sigma, has_control_line))


def dark_image_bytes(level: int = 10) -> bytes:
    return encode_png(solid_rgb(400, 100, level, level, level))


def bright_image_bytes(level: int = 255) -> bytes:
    return encode_png(solid_rgb(400, 100, level, level, level))


def blurry_strip_bytes() -> bytes:
    """Gradient image – very low Laplacian variance."""
    gradient = np.tile(
        np.linspace(80, 176, 400, dtype=np.uint8), (100, 1)
    ).T  # 400×100
    img = np.stack([gradient] * 3, axis=-1)
    return encode_png(img)


def noisy_image_bytes(seed: int = 42) -> bytes:
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 256, (400, 100, 3), dtype=np.uint8)
    return encode_png(img)


def corrupted_bytes() -> bytes:
    return b"not an image at all"


def empty_bytes() -> bytes:
    return b""


def oversized_bytes(size_mb: int = 11) -> bytes:
    return b"x" * (size_mb * 1024 * 1024)


def add_gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    return cv2.GaussianBlur(img, (0, 0), sigma)


def add_motion_blur(img: np.ndarray, length: int = 15, angle: float = 0.0) -> np.ndarray:
    k = np.zeros((length, length))
    k[length // 2, :] = 1
    k = k / length
    m = cv2.getRotationMatrix2D((length // 2, length // 2), angle, 1)
    k = cv2.warpAffine(k, m, (length, length))
    k = k / (k.sum() or 1)
    return cv2.filter2D(img, -1, k)


def adjust_brightness(img: np.ndarray, delta: int) -> np.ndarray:
    return np.clip(img.astype(np.int16) + delta, 0, 255).astype(np.uint8)


def add_shadow(img: np.ndarray, region: tuple = (0, 0, 100, 100)) -> np.ndarray:
    out = img.copy()
    x1, y1, x2, y2 = region
    out[y1:y2, x1:x2] = (out[y1:y2, x1:x2] * 0.3).astype(np.uint8)
    return out


def add_glare(img: np.ndarray, region: tuple = (20, 20, 80, 60)) -> np.ndarray:
    out = img.copy()
    x1, y1, x2, y2 = region
    out[y1:y2, x1:x2] = np.clip(
        out[y1:y2, x1:x2].astype(np.int16) + 120, 0, 255
    ).astype(np.uint8)
    return out


def rotate_image(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), borderValue=(255, 255, 255))


def perspective_warp(img: np.ndarray, tilt_x: float = 0.1) -> np.ndarray:
    """Apply a simple perspective warp simulating lateral tilt."""
    h, w = img.shape[:2]
    shift = int(w * tilt_x)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[shift, 0], [w - shift, 0], [w, h], [0, h]])
    m = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img, m, (w, h), borderValue=(255, 255, 255))


def add_jpeg_compression(img: np.ndarray, quality: int = 15) -> np.ndarray:
    _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def add_noise(img: np.ndarray, std: int = 25, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.integers(-std, std + 1, img.shape, dtype=np.int16)
    return np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def detector():
    from app.models.color_detector import ColorDetector
    return ColorDetector()


@pytest.fixture(scope="session")
def strips_dir():
    return STRIPS_DIR


# ---------------------------------------------------------------------------
# Global model initialization
# Ensures main.color_detector is loaded for the entire test session so that
# handler-level tests (which call main.analyze_test_strip directly without an
# HTTP client) never see HTTP 503 "Model not loaded".  This mirrors what
# TestClient(app) would do through the startup lifecycle event.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def _ensure_model_loaded():
    """Load the ColorDetector once at session start and restore on teardown."""
    from app import main
    from app.models.color_detector import ColorDetector

    # Only initialize if not already loaded (avoids double-init if startup_event ran)
    _original = main.color_detector
    if _original is None:
        main.color_detector = ColorDetector()

    yield

    # Restore original state (None or whatever was there) on session teardown
    main.color_detector = _original


@pytest.fixture(scope="session")
def lh_strip_bytes(strips_dir):
    p = strips_dir / "LH30lvl.jpeg"
    if p.exists():
        return p.read_bytes()
    pytest.skip("LH30lvl.jpeg not found in Test Strips/")


@pytest.fixture(scope="session")
def fsh_strip_bytes(strips_dir):
    # FSH30lvl.jpeg carries independently resolvable printed C/R/T markings;
    # FSH1875level.jpeg does not (row-score <0.10 in the letter band) and is
    # therefore a strict-gate rejection fixture, not a reading reference.
    p = strips_dir / "FSH30lvl.jpeg"
    if p.exists():
        return p.read_bytes()
    pytest.skip("FSH30lvl.jpeg not found in Test Strips/")
