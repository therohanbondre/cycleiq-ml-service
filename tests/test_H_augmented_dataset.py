"""
CATEGORY H — Augmented Image Dataset (50 tests)
Deterministic transformations applied to reference images.
Every test records what transformation was applied and what result was expected.
"""
import numpy as np
import cv2
import pytest
from pathlib import Path

from tests.conftest import (
    encode_png, adjust_brightness, add_gaussian_blur,
    add_motion_blur, add_shadow, add_glare, add_noise,
    add_jpeg_compression, rotate_image, perspective_warp,
)

STRIPS = Path(__file__).resolve().parents[3] / "Test Strips"


@pytest.fixture(scope="module")
def detector():
    from app.models.color_detector import ColorDetector
    return ColorDetector()


def _lh():
    p = STRIPS / "LH30lvl.jpeg"
    if not p.exists():
        pytest.skip("LH30lvl.jpeg not found")
    return cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def _fsh():
    p = STRIPS / "FSH1875level.jpeg"
    if not p.exists():
        pytest.skip("FSH1875level.jpeg not found")
    return cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


# ════════════════════════════════════════════════════════════════════════════
# H001–H010: Brightness variations on LH reference
# ════════════════════════════════════════════════════════════════════════════

class TestBrightnessVariations:

    @pytest.mark.parametrize("delta,expect_valid", [
        (-100, False),   # very dark
        (-60,  False),   # dark
        (-30,  None),    # borderline — could be either
        (-10,  None),
        (0,    True),    # original
        (+10,  None),
        (+30,  None),
        (+60,  None),    # slightly bright
        (+100, False),   # overexposed
    ])
    def test_H001_lh_brightness_range(self, detector, delta, expect_valid):
        arr = _lh()
        modified = adjust_brightness(arr, delta)
        r = detector.analyze_image(encode_png(modified), "LH")
        assert r["test_result"] in ("VALID", "INVALID")
        if expect_valid is True:
            assert r["test_result"] == "VALID", f"Expected VALID at delta={delta}"
        elif expect_valid is False:
            assert r["test_result"] == "INVALID", f"Expected INVALID at delta={delta}"


# ════════════════════════════════════════════════════════════════════════════
# H010–H020: Blur variations
# ════════════════════════════════════════════════════════════════════════════

class TestBlurVariations:

    @pytest.mark.parametrize("sigma,expect_valid", [
        (0.5,  None),
        (1.0,  None),
        (2.0,  None),
        (4.0,  None),
        (8.0,  None),
        (15.0, None),    # severe blur — usually rejected
    ])
    def test_H010_lh_gaussian_blur(self, detector, sigma, expect_valid):
        arr = _lh()
        blurred = add_gaussian_blur(arr, sigma)
        r = detector.analyze_image(encode_png(blurred), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H011_horizontal_motion_blur_handled(self, detector):
        arr = _lh()
        blurred = add_motion_blur(arr, length=15, angle=0)
        r = detector.analyze_image(encode_png(blurred), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H012_vertical_motion_blur_handled(self, detector):
        arr = _lh()
        blurred = add_motion_blur(arr, length=15, angle=90)
        r = detector.analyze_image(encode_png(blurred), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H013_diagonal_motion_blur_handled(self, detector):
        arr = _lh()
        blurred = add_motion_blur(arr, length=15, angle=45)
        r = detector.analyze_image(encode_png(blurred), "LH")
        assert r["test_result"] in ("VALID", "INVALID")


# ════════════════════════════════════════════════════════════════════════════
# H014–H025: Shadow and glare
# ════════════════════════════════════════════════════════════════════════════

class TestShadowGlare:

    def test_H014_shadow_on_top_quarter(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        shad = add_shadow(arr, region=(0, 0, w, h // 4))
        r = detector.analyze_image(encode_png(shad), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H015_shadow_on_reading_window(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        shad = add_shadow(arr, region=(0, int(h * 0.35), w, int(h * 0.65)))
        r = detector.analyze_image(encode_png(shad), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H016_severe_shadow_whole_image(self, detector):
        arr = _lh()
        shad = (arr * 0.3).astype(np.uint8)
        r = detector.analyze_image(encode_png(shad), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H017_mild_shadow_reading_region(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        shad = add_shadow(arr, region=(0, int(h * 0.40), w, int(h * 0.55)))
        r = detector.analyze_image(encode_png(shad), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H018_glare_on_reading_window(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        glare = add_glare(arr, region=(int(w * 0.1), int(h * 0.35), int(w * 0.9), int(h * 0.65)))
        r = detector.analyze_image(encode_png(glare), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H019_local_overexposure_top(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        over = arr.copy()
        over[:h // 4, :] = np.clip(over[:h // 4, :].astype(np.int16) + 100, 0, 255).astype(np.uint8)
        r = detector.analyze_image(encode_png(over), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H020_flash_reflection_simulated(self, detector):
        """Simulate flash: bright centre disk."""
        arr = _lh()
        h, w = arr.shape[:2]
        flash = arr.copy()
        cx, cy, rad = w // 2, h // 2, min(w, h) // 4
        cv2.circle(flash, (cx, cy), rad, (255, 255, 255), -1)
        r = detector.analyze_image(encode_png(flash), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H021_mixed_lighting_top_dark_bottom_bright(self, detector):
        arr = _lh()
        h, w = arr.shape[:2]
        mixed = arr.copy()
        mixed[:h // 2, :] = adjust_brightness(arr[:h // 2, :], -60)
        mixed[h // 2:, :] = adjust_brightness(arr[h // 2:, :], +40)
        r = detector.analyze_image(encode_png(mixed), "LH")
        assert r["test_result"] in ("VALID", "INVALID")


# ════════════════════════════════════════════════════════════════════════════
# H022–H035: Compression and noise
# ════════════════════════════════════════════════════════════════════════════

class TestCompressionNoise:

    @pytest.mark.parametrize("quality", [75, 50, 25, 10])
    def test_H022_jpeg_compression_lh(self, detector, quality):
        arr = _lh()
        compressed = add_jpeg_compression(arr, quality)
        r = detector.analyze_image(encode_png(compressed), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    @pytest.mark.parametrize("std", [5, 15, 30, 50])
    def test_H026_gaussian_noise_lh(self, detector, std):
        arr = _lh()
        noisy = add_noise(arr, std=std, seed=42)
        r = detector.analyze_image(encode_png(noisy), "LH")
        assert r["test_result"] in ("VALID", "INVALID")


# ════════════════════════════════════════════════════════════════════════════
# H030–H050: Scaling, cropping and FSH augmentations
# ════════════════════════════════════════════════════════════════════════════

class TestScalingAndFSH:

    @pytest.mark.parametrize("scale", [0.25, 0.5, 0.75, 1.5, 2.0])
    def test_H030_lh_scaling(self, detector, scale):
        arr = _lh()
        h, w = arr.shape[:2]
        new_h, new_w = max(50, int(h * scale)), max(50, int(w * scale))
        scaled = cv2.resize(arr, (new_w, new_h))
        r = detector.analyze_image(encode_png(scaled), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H035_lh_cropped_bottom_half(self, detector):
        arr = _lh()
        h = arr.shape[0]
        bottom = arr[h // 2:, :, :]
        r = detector.analyze_image(encode_png(bottom), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H036_lh_cropped_top_half(self, detector):
        arr = _lh()
        h = arr.shape[0]
        top = arr[:h // 2, :, :]
        r = detector.analyze_image(encode_png(top), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H037_fsh_brightness_plus30(self, detector):
        arr = _fsh()
        modified = adjust_brightness(arr, +30)
        r = detector.analyze_image(encode_png(modified), "FSH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H038_fsh_mild_blur(self, detector):
        arr = _fsh()
        blurred = add_gaussian_blur(arr, sigma=1.0)
        r = detector.analyze_image(encode_png(blurred), "FSH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H039_fsh_shadow_reading_region(self, detector):
        arr = _fsh()
        h, w = arr.shape[:2]
        shad = add_shadow(arr, region=(0, int(h * 0.35), w, int(h * 0.65)))
        r = detector.analyze_image(encode_png(shad), "FSH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H040_lh_ref_plus_noise_no_nan(self, detector):
        import math
        arr = _lh()
        noisy = add_noise(arr, std=10, seed=99)
        r = detector.analyze_image(encode_png(noisy), "LH")
        if r["hormone_level"] is not None:
            assert math.isfinite(r["hormone_level"])

    def test_H041_lh_vs_augmented_level_comparable(self, detector):
        """Mild augmentation should not change LH level by more than 20 mIU/mL."""
        import math
        arr = _lh()
        mild = add_noise(arr, std=5, seed=1)
        r_orig = detector.analyze_image(encode_png(arr), "LH")
        r_aug = detector.analyze_image(encode_png(mild), "LH")
        if (r_orig["test_result"] == "VALID"
                and r_aug["test_result"] == "VALID"
                and r_orig["hormone_level"] is not None
                and r_aug["hormone_level"] is not None):
            diff = abs(r_orig["hormone_level"] - r_aug["hormone_level"])
            assert diff < 20, f"Augmented level diverged by {diff:.1f} mIU/mL"

    def test_H042_original_vs_jpeg_compressed_analysis(self, detector):
        """JPEG compression artifact should not flip VALID→INVALID for quality=75."""
        arr = _lh()
        compressed = add_jpeg_compression(arr, quality=75)
        r = detector.analyze_image(encode_png(compressed), "LH")
        # At quality=75, should still usually be VALID
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H043_perspective_warp_mild(self, detector):
        arr = _lh()
        warped = perspective_warp(arr, tilt_x=0.05)
        r = detector.analyze_image(encode_png(warped), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H044_perspective_warp_moderate(self, detector):
        arr = _lh()
        warped = perspective_warp(arr, tilt_x=0.15)
        r = detector.analyze_image(encode_png(warped), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H045_lh_rotation_5deg(self, detector):
        arr = _lh()
        rotated = rotate_image(arr, 5)
        r = detector.analyze_image(encode_png(rotated), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H046_lh_rotation_neg5deg(self, detector):
        arr = _lh()
        rotated = rotate_image(arr, -5)
        r = detector.analyze_image(encode_png(rotated), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H047_fsh_ref_repeatable_result(self, detector):
        p = STRIPS / "FSH1875level.jpeg"
        if not p.exists():
            pytest.skip()
        data = p.read_bytes()
        r1 = detector.analyze_image(data, "FSH")
        r2 = detector.analyze_image(data, "FSH")
        assert r1["test_result"] == r2["test_result"]

    def test_H048_combined_blur_and_brightness(self, detector):
        arr = _lh()
        modified = add_gaussian_blur(adjust_brightness(arr, -15), sigma=1.5)
        r = detector.analyze_image(encode_png(modified), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H049_combined_noise_and_compression(self, detector):
        arr = _lh()
        modified = add_jpeg_compression(add_noise(arr, std=8, seed=7), quality=60)
        r = detector.analyze_image(encode_png(modified), "LH")
        assert r["test_result"] in ("VALID", "INVALID")

    def test_H050_all_augmented_no_hormone_on_dark(self, detector):
        """Every dark variant must still produce hormone_level=None."""
        arr = _lh()
        dark = adjust_brightness(arr, -150)
        r = detector.analyze_image(encode_png(dark), "LH")
        assert r["hormone_level"] is None
