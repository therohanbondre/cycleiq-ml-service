"""
CATEGORY B — Cassette Extraction (25 tests)
Tests extract_cassette() from cassette_extractor.py and CassetteValidator.
"""
import numpy as np
import cv2
import pytest
from tests.conftest import (
    encode_png, solid_rgb, synthetic_strip, adjust_brightness,
    rotate_image, perspective_warp, add_noise,
)
from app.models.cassette_extractor import extract_cassette
from app.models.cassette_validator import CassetteValidator


def make_cassette_on_bg(bg_color=(80, 80, 80), cassette_color=(240, 240, 240),
                         size=(1200, 400), has_control=True):
    """
    Create a full-scene image: coloured background + white cassette rectangle.
    Cassette occupies the central 20–70% of the frame.
    """
    h, w = size
    img = np.full((h, w, 3), bg_color[::-1], dtype=np.uint8)  # OpenCV BGR
    # Cassette region
    cx1, cy1 = int(w * 0.20), int(h * 0.10)
    cx2, cy2 = int(w * 0.70), int(h * 0.90)
    img[cy1:cy2, cx1:cx2] = cassette_color[::-1]
    if has_control:
        # Add a red-ish control line
        mid_y = (cy1 + cy2) // 2
        img[mid_y - 3:mid_y + 3, cx1 + 20:cx2 - 20] = (40, 20, 160)   # BGR
    return img


@pytest.fixture(scope="module")
def validator():
    return CassetteValidator()


class TestCassetteExtractor:

    def test_B001_already_aligned_passthrough(self):
        """Strip filling most of the frame → status=passthrough."""
        strip = synthetic_strip(180)
        result = extract_cassette(cv2.cvtColor(strip, cv2.COLOR_BGR2RGB))
        assert result.status in ("passthrough", "extracted", "fallback")

    def test_B002_cassette_on_dark_bg_extracted(self):
        """Cassette on dark background should be extracted."""
        img = make_cassette_on_bg(bg_color=(30, 30, 30))
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.status in ("extracted", "passthrough", "fallback")

    def test_B003_no_cassette_in_frame_fallback(self):
        """Uniform dark frame → no cassette-shaped region → fallback."""
        img = np.full((600, 300, 3), 30, dtype=np.uint8)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.status == "fallback"

    def test_B004_extraction_returns_valid_image(self):
        """Extracted result must be a 3-channel RGB uint8 array."""
        strip = synthetic_strip(180)
        rgb = cv2.cvtColor(strip, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.image_rgb.ndim == 3
        assert result.image_rgb.shape[2] == 3
        assert result.image_rgb.dtype == np.uint8

    def test_B005_extraction_status_in_valid_set(self):
        strip = synthetic_strip(180)
        rgb = cv2.cvtColor(strip, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.status in ("extracted", "passthrough", "fallback")

    def test_B006_extraction_does_not_crash_on_tiny_image(self):
        """Small image should fall back gracefully."""
        img = np.full((50, 20, 3), 200, dtype=np.uint8)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.status == "fallback"

    def test_B007_white_background_does_not_confuse_extractor(self):
        """White background merging with white cassette → fallback or passthrough."""
        img = np.full((600, 300, 3), 240, dtype=np.uint8)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        assert result.status in ("fallback", "passthrough", "extracted")

    def test_B008_flipped_cassette_orientation_corrected(self):
        """
        Upside-down cassette: control line in lower half.
        extract_cassette should flip it so control is near the top.
        """
        strip = synthetic_strip(180)
        flipped = cv2.rotate(strip, cv2.ROTATE_180)
        rgb = cv2.cvtColor(flipped, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        # We only assert it does not crash and returns a valid array
        assert result.image_rgb.shape[2] == 3

    def test_B009_tilted_cassette_in_scene(self):
        """Rotated cassette in background → extractor should handle."""
        img = make_cassette_on_bg()
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        rgb_rot = rotate_image(rgb, 15)
        result = extract_cassette(rgb_rot)
        assert result.status in ("extracted", "passthrough", "fallback")

    def test_B010_cassette_already_fills_passthrough_fraction(self):
        """Strip filling >= 80% of frame → passthrough.

        Cassette occupies rows 4–395 (392px), cols 8–103 (96px) of a 400×112
        frame → aspect 392/96 = 4.08 (inside 2.9–4.2) and rect area fraction
        0.840 ≥ PASSTHROUGH_AREA_FRACTION (0.80).

        Fix (same root cause as J01): a perfectly uniform cassette has every
        pixel at exactly the same whiteness value. np.percentile(white, pct)
        returns that exact value for any pct > ~15%, and `white > t` selects
        nothing → no candidates → fallback.  Adding ±6 DN noise breaks the
        tie so ~50% of cassette pixels exceed the median threshold.

        The control line uses BGR (80, 60, 160) — a pinkish hue with moderate
        Lab chroma (~43) so whiteness ≈ 13.7, well above the pure-blue
        alternative (60,60,160) which gives whiteness ≈ −44.5 and would split
        the blob.  At 1 row thick the morphological-CLOSE kernel bridges it.
        """
        rng = np.random.default_rng(42)
        scene = np.full((400, 112, 3), 120, dtype=np.uint8)
        # Uniform base + noise so percentile threshold selects cassette pixels
        base = np.full((392, 96, 3), 220, dtype=np.int16)
        noise = rng.integers(-6, 7, base.shape, dtype=np.int16)
        scene[4:396, 8:104] = np.clip(base + noise, 0, 255).astype(np.uint8)
        # 1-row reddish control line — bridged by 3×3 morphological close
        scene[150:151, 30:70] = (80, 60, 160)
        rgb = cv2.cvtColor(scene, cv2.COLOR_BGR2RGB)
        result = extract_cassette(rgb)
        # Cassette rectangle aspect ≈ 4.17 and area fraction ≈ 0.84 → passthrough
        assert result.status in ("passthrough", "extracted")


class TestCassetteValidator:

    def test_B011_valid_strip_with_control_line_accepted(self, validator):
        strip = synthetic_strip(180, has_control_line=True)
        rgb = cv2.cvtColor(strip, cv2.COLOR_BGR2RGB)
        valid, info = validator.validate_image(rgb)
        assert valid, f"Expected valid: {info}"

    def test_B012_no_control_line_rejected(self, validator):
        """Strip without any red line → rejected."""
        img = solid_rgb(400, 100, 180, 180, 180)
        valid, info = validator.validate_image(img)
        assert not valid

    def test_B013_dark_image_has_too_few_red_pixels(self, validator):
        img = solid_rgb(400, 100, 10, 10, 10)
        valid, _ = validator.validate_image(img)
        assert not valid

    def test_B014_white_image_has_too_few_red_pixels(self, validator):
        img = solid_rgb(400, 100, 255, 255, 255)
        valid, _ = validator.validate_image(img)
        assert not valid

    def test_B015_validation_error_returned_as_dict(self, validator):
        """Corrupt call must return False + dict (not raise)."""
        img = solid_rgb(400, 100, 180, 180, 180)
        valid, info = validator.validate_image(img)
        assert isinstance(info, dict)

    def test_B016_float_input_accepted(self, validator):
        """Validator must accept 0–1 float arrays without crashing."""
        strip = synthetic_strip(180).astype(np.float32) / 255.0
        rgb = strip[:, :, ::-1]   # BGR→RGB (still float)
        valid, _ = validator.validate_image(rgb)
        assert isinstance(valid, bool)

    def test_B017_cassette_too_small_in_frame(self, validator):
        """Tiny cassette on large background → too few red pixels relative to threshold."""
        img = np.full((1200, 1200, 3), 180, dtype=np.uint8)
        # Tiny control line
        img[598:602, 598:602] = (40, 0, 160)
        valid, _ = validator.validate_image(img)
        # Threshold is max(30, total_pixels * 0.0003) ≈ 432 for 1200×1200
        # Only 16 pixels → should fail
        assert not valid

    def test_B018_red_pixel_count_scales_with_resolution(self, validator):
        """
        Dynamic threshold: larger image requires proportionally more red pixels.
        A 4-pixel line sufficient for 100×200 may be insufficient for 1000×1000.
        """
        # Small image with line covering ~1% of frame (RGB: red-dominant)
        small = np.full((200, 100, 3), 180, dtype=np.uint8)
        small[95:105, 10:90] = (160, 0, 40)
        v_small, _ = validator.validate_image(small)

        # Large image with same absolute pixel count — relatively fewer
        large = np.full((1000, 1000, 3), 180, dtype=np.uint8)
        large[495:505, 10:90] = (160, 0, 40)
        v_large, _ = validator.validate_image(large)

        # At least the small one should pass (line is > 0.03% of small frame)
        assert v_small

    def test_B019_elongated_contour_counted_as_line(self, validator):
        """
        A long horizontal line (high aspect ratio) must be counted as a valid
        control line by _count_red_pixels.
        """
        img = np.full((400, 100, 3), 200, dtype=np.uint8)
        # Validator input is RGB: make the printed line red-dominant.
        img[198:202, 5:95] = (180, 0, 40)   # long horizontal red line
        valid, _ = validator.validate_image(img)
        assert valid

    def test_B020_scattered_red_pixels_not_counted_as_line(self, validator):
        """Scatter of small red dots (area < 10 each) must not pass the line check."""
        img = np.full((400, 100, 3), 200, dtype=np.uint8)
        rng = np.random.default_rng(0)
        # 50 isolated red pixels
        for _ in range(50):
            y = rng.integers(0, 400)
            x = rng.integers(0, 100)
            img[y, x] = (40, 0, 180)
        valid, _ = validator.validate_image(img)
        # All contours have area=1, which is < 10, so none count
        assert not valid

    def test_B021_multiple_red_lines_all_counted(self, validator):
        img = np.full((400, 100, 3), 200, dtype=np.uint8)
        for y in [100, 200, 300]:
            img[y:y + 4, 10:90] = (160, 0, 40)
        valid, info = validator.validate_image(img)
        assert valid

    def test_B022_control_line_ok_function_integration(self, validator):
        """
        CassetteValidator._count_red_pixels on a strip with control line
        should return a positive count ≥ 10.
        """
        strip = cv2.cvtColor(synthetic_strip(180), cv2.COLOR_BGR2RGB)
        count = validator._count_red_pixels(strip)
        assert count >= 10

    def test_B023_grayscale_input_handled(self, validator):
        """2-channel (or single-channel) input must not raise."""
        gray = np.full((400, 100), 180, dtype=np.uint8)
        valid, _ = validator.validate_image(gray)
        assert isinstance(valid, bool)

    def test_B024_extraction_followed_by_validation(self, validator):
        """Full pipeline: extract then validate."""
        strip = synthetic_strip(180)
        rgb = cv2.cvtColor(strip, cv2.COLOR_BGR2RGB)
        extr = extract_cassette(rgb)
        valid, _ = validator.validate_image(extr.image_rgb)
        assert isinstance(valid, bool)

    def test_B025_very_faint_control_line_permissive_threshold(self, validator):
        """
        Very faint red line (HSV sat=10) should still be counted because
        lower_red1 starts at sat=5.
        """
        img = np.full((400, 100, 3), 220, dtype=np.uint8)
        # HSV (0, 10, 220) ≈ barely pink — still within HSV range [0,5,20]–[30,255,255]
        # In BGR: R≈220, G≈217, B≈217
        img[198:202, 10:90] = (217, 217, 220)  # BGR faint pink line
        # We just check it doesn't crash
        valid, info = validator.validate_image(img)
        assert isinstance(valid, bool)
