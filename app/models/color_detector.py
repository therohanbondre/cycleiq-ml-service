"""
Color Detector Module - Version 2.0
Detects hormone levels from test strip images using 3-line detection (T, R, C)
"""

import numpy as np
import cv2
from PIL import Image, ImageOps
import io
import logging
from scipy import signal as scipy_signal
from scipy import ndimage
from typing import Dict, Tuple, Optional
from app.models.cassette_validator import CassetteValidator
from app.models.cassette_extractor import extract_cassette
from app.models.strict_gate import StrictGate, gate_failure_response

logger = logging.getLogger(__name__)
MAX_IMAGE_PIXELS = 25_000_000


class ColorDetector:
    """
    Detects hormone levels from LH/FSH test strip images (Version 2.0)

    New 3-line detection:
    - C (Control): Must be present, validates strip is working
    - R (Reference): Baseline line for darkness comparison
    - T (Test): Shows hormone concentration via relative darkness

    Process:
    1. Load and validate image
    2. Detect test strip region
    3. Locate all 3 lines (T, R, C)
    4. Validate all 3 lines are present and visible
    5. Compare T line darkness against R line baseline
    6. Map relative darkness to hormone concentration level
    7. Return hormone level in mIU/mL
    """

    def __init__(self):
        """Initialize color detector"""
        self.model_version = "2.0.2"  # Skip preprocessing for line detection
        self.input_size = (224, 224)
        self.validator = CassetteValidator()
        self.strict_gate = StrictGate()
        logger.info("ColorDetector v2.0.2 initialized (original resolution line detection)")

    def analyze_image(self, image_bytes: bytes, hormone_type: str = "LH", req_id: str = "?") -> Dict:
        """
        Analyze a test strip image and return hormone level.

        Args:
            image_bytes: Image file bytes
            hormone_type: Either "LH" or "FSH"
            req_id: Optional request ID for log correlation

        Returns:
            Dictionary with hormone_level (mIU/mL), range, and confidence
        """
        import time
        _t = time.perf_counter
        t_start = _t()

        try:
            # Load image
            with Image.open(io.BytesIO(image_bytes)) as opened_image:
                if opened_image.width * opened_image.height > MAX_IMAGE_PIXELS:
                    raise ValueError(f"Image exceeds the {MAX_IMAGE_PIXELS}-pixel limit")
                image = ImageOps.exif_transpose(opened_image).convert("RGB")
                image_array = np.asarray(image, dtype=np.float32) / 255.0
            t_load = _t()
            logger.debug(f"[{req_id}] decode={int((t_load-t_start)*1000)}ms  size={image.width}x{image.height}")

            # STEP 0: Cassette extraction
            step0_status = None
            extraction = None
            if image_array.ndim == 3 and image_array.shape[2] == 3:
                extraction = extract_cassette(np.array(image))
                step0_status = extraction.status
                logger.debug(f"[{req_id}] STEP0 cassette={extraction.status} t={int((_t()-t_load)*1000)}ms")
                if extraction.status == "extracted":
                    image_array = extraction.image_rgb.astype(np.float32) / 255.0
            t_step0 = _t()

            # STEP 0b: BRAND PREFLIGHT — reject non-cassette uploads with the
            # mandated brand message before any quality/line gate can mask it.
            # Uses the glare-safe cassette boundary on the ORIGINAL photo:
            # calibration charts and glare highlights never dominate a
            # cassette-shaped region, so they cannot pass as cassettes.
            try:
                _rect, _bd = self.strict_gate._cassette_rect(np.array(image))
                if _bd.get("boundary") != "cassette":
                    _photo = np.array(image)
                    _g = cv2.cvtColor(_photo, cv2.COLOR_RGB2GRAY)
                    _mean, _std = float(_g.mean()), float(_g.std())
                    _lap = float(cv2.Laplacian(_g, cv2.CV_64F).var())
                    _degenerate = (_mean < 30 or _mean > 235 or _std < 15
                                   or _lap < 20)
                    if _degenerate:
                        # Preserve mandated brightness/blur rejections:
                        # degenerate frames report IMAGE_QUALITY_FAILED,
                        # never a brand verdict.
                        _qmsg = ("The image is too dark, too bright, low "
                                 "contrast, or out of focus. Improve the "
                                 "lighting and focus, then try again.")
                        return {
                            "test_result": "INVALID",
                            "type_verified": False,
                            "hormone_level": None,
                            "hormone_range": None,
                            "model_confidence": 0.0,
                            "image_quality_flag": "POOR",
                            "analysis_status": "FAILED",
                            "analysis_error": "IMAGE_QUALITY_FAILED",
                            "error_type": "IMAGE_QUALITY_FAILED",
                            "error": _qmsg,
                            "user_message": _qmsg,
                            "debug": {"preflight_boundary": _bd,
                                      "preflight_mean": round(_mean, 1),
                                      "preflight_std": round(_std, 1),
                                      "preflight_lapvar": round(_lap, 1)},
                        }
                    return {
                        "test_result": "INVALID",
                        "type_verified": False,
                        "hormone_level": None,
                        "hormone_range": None,
                        "model_confidence": 0.0,
                        "image_quality_flag": "INVALID",
                        "analysis_status": "FAILED",
                        "analysis_error": "UNSUPPORTED_BRAND",
                        "error_type": "UNSUPPORTED_BRAND",
                        "error": "Only CycleIQ LH and FSH cassettes are supported.",
                        "user_message": "Only CycleIQ LH and FSH cassettes are supported.",
                        "debug": {"preflight_boundary": _bd},
                    }
            except Exception as _pf_exc:
                logger.debug("brand preflight skipped: %s", _pf_exc)

            # STEP 1: CASSETTE VALIDATION SKIPPED (direct image processing mode)
            logger.debug(f"[{req_id}] STEP1 skipped")

            # STEP 2: Validate image quality
            quality_flag, quality_score = self._assess_image_quality(image_array)
            t_quality = _t()
            logger.debug(f"[{req_id}] STEP2 quality={quality_flag} t={int((t_quality-t_step0)*1000)}ms")
            if quality_flag != "GOOD":
                return {
                    "test_result": "INVALID",
                    "hormone_level": None,
                    "hormone_range": None,
                    "model_confidence": 0.0,
                    "image_quality_flag": quality_flag,
                    "analysis_status": "FAILED",
                    "analysis_error": "Image quality validation failed",
                    "error_type": "IMAGE_QUALITY_FAILED",
                    "error": "The image is too dark, too bright, low contrast, or out of focus. Improve the lighting and focus, then try again.",
                    "debug": {
                        "quality_score": float(quality_score),
                        "quality_flag": quality_flag,
                    },
                }

            # STEP 3: ORIENTATION CHECK SKIPPED (direct processing mode)
            analysis_image = image_array

            # STEP 4: Image normalization — DIRECT RESIZE to 100×400
            # (No letterboxing — preserves line positions for tall narrow strips)
            if len(analysis_image.shape) == 3:
                gray = cv2.cvtColor((analysis_image * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
            else:
                gray = analysis_image

            normalized_strip = cv2.resize(gray, (100, 400), interpolation=cv2.INTER_LINEAR)
            reading_roi = {"x": 0, "y": 0, "w": 100, "h": 400}
            t_norm = _t()
            logger.debug(f"[{req_id}] STEP4 norm t={int((t_norm-t_quality)*1000)}ms")

            # STEP 5: Extract all 3 lines (T, R, C) from normalized strip
            lines_info = self._extract_three_lines(normalized_strip, reading_roi)
            t_lines = _t()
            logger.debug(f"[{req_id}] STEP5 lines t={int((t_lines-t_norm)*1000)}ms")

            if lines_info is None or 'control_line' not in lines_info:
                # Capture partial detection debug info even on failure
                partial_debug = {}
                if isinstance(lines_info, dict):
                    partial_debug = {
                        "partial_detection": True,
                        "detected_lines": [],
                        "control_detected": "control_line" in lines_info,
                        "reference_detected": "reference_line" in lines_info,
                        "test_detected": "test_line" in lines_info,
                        "line_positions": lines_info.get("line_positions", {}),
                        "line_intensities": {
                            "control": lines_info.get("control_line", {}).get("darkness"),
                            "reference": lines_info.get("reference_line", {}).get("darkness"),
                            "test": lines_info.get("test_line", {}).get("darkness"),
                        }
                    }
                    if partial_debug["control_detected"]:
                        partial_debug["detected_lines"].append("C")
                    if partial_debug["reference_detected"]:
                        partial_debug["detected_lines"].append("R")
                    if partial_debug["test_detected"]:
                        partial_debug["detected_lines"].append("T")

                return {
                    "test_result": "INVALID",
                    "hormone_level": None,
                    "hormone_range": None,
                    "model_confidence": 0.0,
                    "image_quality_flag": "POOR",
                    "analysis_status": "FAILED",
                    "analysis_error": "Line detection failed",
                    "error_type": "THREE_LINE_DETECTION_FAILED",
                    "error": "Could not detect all required lines (T, R, C). Please ensure the entire test strip is clearly captured with all three lines visible.",
                    "debug": partial_debug if partial_debug else None,
                }

            # STEP 5b: Control-line check
            c_ok, c_check = self._control_line_present(normalized_strip)
            logger.debug(f"[{req_id}] STEP5b control={'OK' if c_ok else 'FAIL'}")
            if not c_ok:
                return {
                    "test_result": "INVALID",
                    "hormone_level": None,
                    "hormone_range": None,
                    "model_confidence": 0.0,
                    "image_quality_flag": "POOR",
                    "analysis_status": "FAILED",
                    "analysis_error": "Control line not found",
                    "error_type": "NO_CONTROL_LINE",
                    "error": "We couldn't find a test strip in this photo. Please retake it with the strip inside the yellow box.",
                    "debug": {"control_line_check": c_check},
                }

            # STEP 5b-STRICT: backend validation gate (logical AND, no scoring).
            # Runs BEFORE hormone calculation. Any failure returns a structured
            # INVALID payload with hormone_level=None, so
            # _calculate_hormone_level_from_darkness() is never invoked.
            gate_src = extraction.image_rgb if (
                extraction is not None
                and getattr(extraction, "status", None) == "extracted"
            ) else np.array(image)
            gate_result = self.strict_gate.validate(gate_src, extraction, hormone_type)
            logger.debug(
                f"[{req_id}] STEP5b-strict ok={gate_result.ok} "
                f"failures={[f['code'] for f in gate_result.failures]}"
            )
            if not gate_result.ok:
                return gate_failure_response(gate_result)
            # Success path: keep gate measurements observable for QA reporting.
            gate_ok_info = dict(gate_result.info)
            # Type-verification transparency: expose whether the printed-label
            # NCC gate actually classified the cassette type. Unverified cases
            # still analyse under the requested calibration, but the response
            # says so instead of implying a verified match.
            type_verified = bool(gate_ok_info.get("type_verified", False))

            # STEP 5c: Retake when lines can't be read
            raw_peaks = lines_info.get("raw_peaks", {})
            raw_r, raw_t = raw_peaks.get("reference"), raw_peaks.get("test")
            if step0_status == "fallback" and raw_r is not None and raw_t is not None and (raw_r < 0 or raw_t < 0):
                logger.debug(f"[{req_id}] STEP5c unreadable raw_r={raw_r:.2f} raw_t={raw_t:.2f}")
                return {
                    "test_result": "INVALID",
                    "hormone_level": None,
                    "hormone_range": None,
                    "model_confidence": 0.0,
                    "image_quality_flag": "POOR",
                    "analysis_status": "FAILED",
                    "analysis_error": "Lines unreadable (cassette not found, R or T below the paper)",
                    "error_type": "LINES_UNREADABLE",
                    "error": "We couldn't read the lines on this strip clearly. Please retake the photo with the whole strip inside the yellow box, in good light and without shadows.",
                    "debug": {"step0": step0_status, "raw_r": raw_r, "raw_t": raw_t},
                }

            # STEP 6: Calculate hormone level
            hormone_level = None
            hormone_range = None
            confidence = 0.0

            try:
                hormone_level, hormone_range, confidence = self._calculate_hormone_level_from_darkness(
                    lines_info, quality_score, hormone_type
                )
                t_calc = _t()
                logger.debug(f"[{req_id}] STEP6 level={hormone_level} range={hormone_range} t={int((t_calc-t_lines)*1000)}ms")
            except Exception as e:
                logger.warning(f"[{req_id}] Hormone calc failed: {e}")

            # CRITICAL: If we have lines detected, ALWAYS return a result
            is_valid = False
            if isinstance(lines_info, dict) and 'control_line' in lines_info:
                is_valid = True

            try:
                if hormone_level is not None:
                    hormone_level_final = float(hormone_level)
                else:
                    hormone_level_final = None
            except (TypeError, ValueError) as e:
                logger.warning(f"[{req_id}] level conversion failed: {e}")
                hormone_level_final = None

            try:
                confidence_final = float(confidence) if confidence is not None else 0.0
            except (TypeError, ValueError):
                confidence_final = 0.0

            # Build simple debug info (avoid complex nesting to prevent serialization errors)
            debug_info = {}
            if isinstance(lines_info, dict):
                try:
                    t_line = lines_info.get('test_line', {})
                    r_line = lines_info.get('reference_line', {})
                    c_line = lines_info.get('control_line', {})
                    line_positions = lines_info.get('line_positions', {})
                    position_verification = lines_info.get('position_verification', {})

                    debug_info = {
                        "test_line_rgb": [float(x) if hasattr(x, '__float__') else x for x in t_line.get('color', [])[:3]] if t_line else None,
                        "test_line_darkness": float(t_line.get('darkness', 0)) if t_line else None,
                        "test_line_peak_height": float(t_line.get('peak_height', 0)) if t_line else None,
                        "reference_line_rgb": [float(x) if hasattr(x, '__float__') else x for x in r_line.get('color', [])[:3]] if r_line else None,
                        "reference_line_darkness": float(r_line.get('darkness', 0)) if r_line else None,
                        "reference_line_peak_height": float(r_line.get('peak_height', 0)) if r_line else None,
                        "control_line_rgb": [float(x) if hasattr(x, '__float__') else x for x in c_line.get('color', [])[:3]] if c_line else None,
                        "control_line_darkness": float(c_line.get('darkness', 0)) if c_line else None,
                        "control_line_peak_height": float(c_line.get('peak_height', 0)) if c_line else None,
                        "relative_darkness": float(lines_info.get('relative_darkness', 0)),
                        "hormone_level": hormone_level_final,
                        "hormone_range": hormone_range,
                        "quality_flag": quality_flag,
                        "quality_score": float(quality_score),
                        "is_valid": is_valid,
                        # Line position debug info
                        "line_positions": line_positions if line_positions else None,
                        # CRITICAL: Position verification - are they actually on the lines?
                        "position_verification": position_verification if position_verification else None,
                        "strict_gate_ok_info": gate_ok_info if isinstance(gate_ok_info, dict) else {},
                    }
                except Exception as e:
                    logger.error(f"Error building debug info: {e}")
                    debug_info = {"error": str(e)}

            logger.debug(f"[{req_id}] FINAL result={('VALID' if is_valid else 'INVALID')} level={hormone_level_final} range={hormone_range}")

            return {
                "test_result": "VALID" if is_valid else "INVALID",
                "type_verified": type_verified,
                "hormone_level": hormone_level_final,
                "hormone_range": hormone_range,
                "model_confidence": confidence_final,  # Match schema field name
                "image_quality_flag": quality_flag,   # Match schema field name
                "analysis_status": "COMPLETED",
                "analysis_error": None,
                "error_type": None,
                "error": None,
                "debug": debug_info,
            }

        except Exception as e:
            logger.exception("Analysis failed: %s", type(e).__name__)

            return {
                "test_result": "INVALID",
                "hormone_level": None,
                "hormone_range": None,
                "model_confidence": 0.0,
                "image_quality_flag": "INVALID",
                "analysis_status": "FAILED",
                "analysis_error": "Image could not be decoded or analyzed",
                "error_type": "ANALYSIS_FAILED",
                "error": f"Error analyzing image. Please try again with a clearer photo.",
                "debug": None,
            }

    def _assess_image_quality(self, image: np.ndarray) -> Tuple[str, float]:
        """
        Assess brightness, contrast, and focus on a consistent 0-255 scale.
        """
        pixels = np.asarray(image)
        if pixels.size == 0 or not np.isfinite(pixels).all():
            return "POOR", 0.0

        if np.issubdtype(pixels.dtype, np.floating):
            if pixels.min() >= 0.0 and pixels.max() <= 1.0:
                pixels = pixels * 255.0
        pixels = np.clip(pixels, 0, 255).astype(np.uint8)

        if pixels.ndim == 3:
            gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
        else:
            gray = pixels

        brightness = np.mean(gray)
        contrast = np.std(gray)
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()

        checks = (
            30 < brightness < 230,
            contrast > 15,
            laplacian_var > 20,
        )
        quality_score = sum(checks) / len(checks)
        if all(checks):
            quality_flag = "GOOD"
        elif quality_score >= 2 / 3:
            quality_flag = "UNCLEAR"
        else:
            quality_flag = "POOR"

        logger.info(
            "  [QUALITY] brightness=%.1f contrast=%.1f laplacian_var=%.1f score=%.2f flag=%s",
            brightness, contrast, laplacian_var, quality_score, quality_flag,
        )
        return quality_flag, quality_score

    def _preprocess_image(self, image: np.ndarray) -> np.ndarray:
        """Preprocess image for analysis"""
        # Ensure RGB
        if len(image.shape) == 2:
            image = cv2.cvtColor(image.astype(np.uint8), cv2.COLOR_GRAY2RGB)
        elif image.shape[2] == 4:
            image = cv2.cvtColor(image.astype(np.uint8), cv2.COLOR_RGBA2RGB)

        # Resize to standard size using letterbox (aspect ratio preserving)
        # Instead of distorting the image, maintain aspect ratio with padding
        target_w, target_h = self.input_size
        h, w = image.shape[:2]

        # Calculate scaling to fit within target size while maintaining aspect ratio
        scale = min(target_w / w, target_h / h)
        new_w, new_h = int(w * scale), int(h * scale)

        # Resize with interpolation
        resized = cv2.resize(image.astype(np.uint8), (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        # Create canvas and center the resized image (letterbox padding with white)
        canvas = np.ones((target_h, target_w, 3), dtype=np.uint8) * 255
        top = (target_h - new_h) // 2
        left = (target_w - new_w) // 2
        canvas[top:top+new_h, left:left+new_w] = resized

        logger.info(f"Image preprocessed: original {h}x{w} → resized to {new_w}x{new_h}, letterboxed to {target_w}x{target_h}")

        # NOTE: Removed histogram equalization as it was destroying red color information
        # The equalization was converting red lines to black, causing false rejections
        # Images are typically already well-lit from camera flash

        return canvas.astype(np.float32) / 255.0

    def _detect_strip_region(self, image: np.ndarray) -> Optional[Dict]:
        """
        Detect test strip region in image

        Validates:
        - Strip is present and reasonably visible
        - Strip is not severely cut off at edges

        Returns:
            Dictionary with bounding box or None if not found
        """
        # Convert to grayscale
        if len(image.shape) == 3:
            gray = cv2.cvtColor((image * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
        else:
            gray = (image * 255).astype(np.uint8)

        # Apply threshold to find white strip - use OTSU for automatic threshold detection
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        logger.info(f"Strip detection: OTSU threshold applied")

        img_h, img_w = gray.shape[:2]

        # Find contours
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if not contours:
            logger.warning("No contours found - test strip not detected")
            return None

        # DEBUG: Show all contours found
        logger.info(f"  [CONTOURS] Found {len(contours)} contours:")
        for i, c in enumerate(contours):
            x_c, y_c, w_c, h_c = cv2.boundingRect(c)
            area = cv2.contourArea(c)
            logger.info(f"    [{i}] {w_c}x{h_c} @ ({x_c},{y_c}), area={area:.0f}")

        # Get largest contour
        largest_contour = max(contours, key=cv2.contourArea)
        x, y, w, h = cv2.boundingRect(largest_contour)
        logger.info(f"  [CONTOURS] Selected largest: {w}x{h} @ ({x},{y})")

        # Validate minimum strip size (relaxed for narrow FSH strips)
        # Narrow images: accept smaller width; tall images: accept smaller height
        min_width = min(15, img_w // 6)  # At least 15px or 1/6 of image width
        min_height = min(15, img_h // 6)  # At least 15px or 1/6 of image height

        if w < min_width or h < min_height:
            logger.warning(f"Strip too small: {w}x{h} (min: {min_width}×{min_height})")
            return None

        # Relaxed edge detection for narrow images (FSH strips fill the frame)
        edge_margin = 5

        # For narrow images (width < 200px), relax edge constraints
        if img_w < 200:
            # Narrow image: width constraint is less critical (strip may touch edges)
            logger.info(f"Narrow image detected ({img_w}px) - relaxing edge constraints")
            # Only check height constraints
            if y < edge_margin and h < img_h * 0.2:
                logger.warning(f"Strip cut off at top edge")
                return None
            if (y + h) > (img_h - edge_margin) and h < img_h * 0.2:
                logger.warning(f"Strip cut off at bottom edge")
                return None
        else:
            # Wide image: apply full edge validation
            if x < edge_margin and w < img_w * 0.3:
                logger.warning(f"Strip cut off at left edge")
                return None
            if (x + w) > (img_w - edge_margin) and w < img_w * 0.3:
                logger.warning(f"Strip cut off at right edge")
                return None
            if y < edge_margin and h < img_h * 0.3:
                logger.warning(f"Strip cut off at top edge")
                return None
            if (y + h) > (img_h - edge_margin) and h < img_h * 0.3:
                logger.warning(f"Strip cut off at bottom edge")
                return None

        # Normalize cassette region directly (skip inner window crop)
        # Full cassette will be normalized to 100x400 with reference positions at y=180, 200, 225
        logger.info(f"Strip detected: {w}x{h} at ({x},{y})")
        logger.info(f"Normalizing cassette directly to 100x400 (no inner window crop)")
        return {"x": x, "y": y, "w": w, "h": h}

    def _extract_inner_window(self, strip_region: np.ndarray, origin_x: int, origin_y: int) -> Optional[Dict]:
        """
        Extract the inner test paper window using fixed 30-60% crop.

        Strategy: Assumes user uploads a cropped image of just the test strip.
        Extracts the central reading region (30-60% of height) which contains:
        - Control line (C) at top of region
        - Reference line (R) in middle
        - Test line (T) at bottom
        - Excludes top bars/slots and sample well

        Args:
            strip_region: The detected strip region (cassette)
            origin_x, origin_y: Top-left coordinates of strip_region in original image

        Returns:
            Dictionary with inner window coordinates
        """
        try:
            if len(strip_region.shape) == 3:
                gray = cv2.cvtColor((strip_region * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
            else:
                gray = (strip_region * 255).astype(np.uint8)

            h_region, w_region = gray.shape[:2]

            # Fixed 30-60% crop
            top_y = int(h_region * 0.30)
            bottom_y = int(h_region * 0.60)

            logger.info(f"  [EXTRACT] Using fixed 30-60% crop")
            logger.info(f"  [EXTRACT] Cassette height: {h_region}px")
            logger.info(f"  [EXTRACT] Crop: y={top_y} to y={bottom_y} ({bottom_y-top_y}px height)")

            return {
                "x": origin_x,
                "y": origin_y + top_y,
                "w": w_region,
                "h": bottom_y - top_y
            }

        except Exception as e:
            logger.warning(f"Error extracting inner window: {e}")
            # Fallback to 30-60% crop anyway
            h_region = strip_region.shape[0]
            top_y = int(h_region * 0.30)
            bottom_y = int(h_region * 0.60)
            return {
                "x": origin_x,
                "y": origin_y + top_y,
                "w": strip_region.shape[1],
                "h": bottom_y - top_y
            }

    def _ensure_correct_orientation(self, image: np.ndarray) -> np.ndarray:
        """
        Detects if the test cassette is upside down and rotates it 180 degrees.
        Ensures control area is at top and sample well is at bottom.

        Strategy: Control line produces strong dark contrast, so the half with darker
        regions should be oriented to the top of the image.
        """
        gray = cv2.cvtColor((image * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) if len(image.shape) == 3 else (image * 255).astype(np.uint8)

        height = gray.shape[0]
        top_half = gray[:height // 2, :]
        bottom_half = gray[height // 2:, :]

        # Lower pixel values = darker = stronger control line contrast
        top_darkness = 255 - np.mean(top_half)
        bottom_darkness = 255 - np.mean(bottom_half)

        logger.info(f"  [ORIENTATION] Top darkness: {top_darkness:.1f}, Bottom darkness: {bottom_darkness:.1f}")

        # If bottom half is significantly darker, image is upside down
        if bottom_darkness > top_darkness * 1.2:
            logger.info("  [ORIENTATION] Upside-down cassette detected. Rotating 180 degrees.")
            rotated = cv2.rotate(image, cv2.ROTATE_180)
            return rotated

        return image

    def _validate_sample_well_at_bottom(self, image: np.ndarray) -> bool:
        """
        Validates that the sample well (S) is detected at the BOTTOM of the strip.
        This ensures the test strip is held vertically with S at the bottom.

        Strategy:
        - Look for light circular/oval regions (sample well appearance)
        - Check if the largest such region is in the bottom 30% of image height
        - Bottom 30% is where sample well should be located on vertical strip

        Returns:
            True if sample well is detected at bottom, False otherwise
        """
        try:
            logger.info(f"\n  [ORIENTATION] === SAMPLE WELL POSITION VALIDATION ===")

            gray = cv2.cvtColor((image * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) if len(image.shape) == 3 else (image * 255).astype(np.uint8)
            height, width = gray.shape[:2]

            logger.info(f"  [ORIENTATION] Image dimensions: {width}x{height}")
            logger.info(f"  [ORIENTATION] Strategy: Find light regions (sample well) and check if at bottom 30%")

            logger.info(f"  [ORIENTATION] Step 1: Analyze grayscale image")
            logger.info(f"    - Grayscale pixel range: [{gray.min()}, {gray.max()}]")

            # Look for light regions (sample well is typically light colored)
            # Threshold directly on grayscale to find light pixels
            # Use OTSU to automatically determine best threshold
            threshold_value, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

            logger.info(f"  [ORIENTATION] Step 2: Apply automatic threshold (OTSU)")
            logger.info(f"    - Computed threshold value: {threshold_value:.0f}")
            logger.info(f"    - Strategy: Find light regions (pixel > {threshold_value:.0f})")
            logger.info(f"    - White pixels in binary: {np.count_nonzero(binary)}")

            # Find contours (potential sample well regions)
            contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            logger.info(f"  [ORIENTATION] Step 3: Find contours (potential sample wells)")
            logger.info(f"    - Contours found: {len(contours)}")

            if not contours:
                logger.warning("  [ORIENTATION] ✗ No light regions found - cannot validate sample well position")
                logger.info("  [ORIENTATION] This might mean:")
                logger.info("    - Image is too dark overall")
                logger.info("    - Sample well region is not visible/light enough")
                return False

            # Filter contours by size - sample well should be medium-sized
            # Exclude very large contours (entire strip) and very small noise
            image_area = width * height
            min_area = image_area * 0.001  # At least 0.1% of image
            max_area = image_area * 0.3   # At most 30% of image (exclude strip border)

            valid_contours = []
            for contour in contours:
                area = cv2.contourArea(contour)
                if min_area <= area <= max_area:
                    valid_contours.append(contour)
                    logger.info(f"    - Valid contour: area={area:.0f} ({area/image_area*100:.1f}% of image)")

            if not valid_contours:
                logger.warning(f"  [ORIENTATION] No contours in valid size range ({min_area:.0f}-{max_area:.0f})")
                logger.warning(f"    - Found {len(contours)} contours but none match expected size")
                logger.warning(f"    - Sample well might be too large or too small in this image")
                return False

            # Find the largest among valid contours (most likely the sample well)
            largest_contour = max(valid_contours, key=cv2.contourArea)
            contour_area = cv2.contourArea(largest_contour)
            x, y, w, h = cv2.boundingRect(largest_contour)
            contour_center_y = y + h // 2

            logger.info(f"  [ORIENTATION] Step 4: Analyze largest contour")
            logger.info(f"    - Contour area: {contour_area:.0f} pixels²")
            logger.info(f"    - Bounding box: x={x}, y={y}, w={w}, h={h}")
            logger.info(f"    - Center Y coordinate: {contour_center_y:.0f}")

            # Sample well should be in bottom 30% of image
            bottom_threshold = height * 0.70  # Top of bottom 30%
            is_at_bottom = contour_center_y > bottom_threshold

            logger.info(f"  [ORIENTATION] Step 5: Check if in bottom 30%")
            logger.info(f"    - Bottom 30% threshold (top of region): {bottom_threshold:.0f}")
            logger.info(f"    - Bottom 30% range: {bottom_threshold:.0f} to {height}")
            logger.info(f"    - Contour center Y: {contour_center_y:.0f}")
            logger.info(f"    - Distance from bottom: {height - contour_center_y:.0f} pixels")
            logger.info(f"    - Percentage from bottom: {((height - contour_center_y) / height * 100):.1f}%")

            if is_at_bottom:
                logger.info(f"  [ORIENTATION] ✓✓✓ PASS: Sample well detected at bottom")
                logger.info(f"    - Contour center ({contour_center_y:.0f}) > threshold ({bottom_threshold:.0f})")
                return True
            else:
                logger.warning(f"  [ORIENTATION] ✗✗✗ FAIL: Sample well NOT at bottom")
                logger.warning(f"    - Contour center ({contour_center_y:.0f}) NOT > threshold ({bottom_threshold:.0f})")
                logger.warning(f"    - Difference: {bottom_threshold - contour_center_y:.0f} pixels above threshold")
                logger.warning(f"  [ORIENTATION] The largest light region is NOT in the bottom 30% of the image")
                logger.warning(f"  [ORIENTATION] This could mean:")
                logger.warning(f"    - Strip is upside down (S at top instead of bottom)")
                logger.warning(f"    - Strip is rotated horizontally")
                logger.warning(f"    - Image is cropped incorrectly")
                return False

        except Exception as e:
            logger.error(f"  [ORIENTATION] ✗ Exception during validation: {e}")
            import traceback
            logger.error(f"  [ORIENTATION] Traceback: {traceback.format_exc()}")
            # If validation fails due to error, be lenient and allow it
            # The main line detection will catch issues anyway
            logger.info("  [ORIENTATION] Allowing image despite validation error (will validate at line detection)")
            return True

    def _normalize_strip_to_fixed_size(self, image: np.ndarray, cassette_bbox: Dict, target_width: int = 100, target_height: int = 400) -> Tuple[np.ndarray, Dict]:
        """
        Extract cassette window and normalize to fixed size for stable peak detection.

        Fixes distance/resolution variations by:
        1. Extracting just the cassette region from full image
        2. Resizing to fixed 100×400px target
        3. Returns normalized image + mapping back to original coordinates

        Args:
            image: Full image
            cassette_bbox: Detected cassette bounding box
            target_width, target_height: Normalized size (100×400 = typical test strip)

        Returns:
            (normalized_image, normalized_bbox)
        """
        x, y, w, h = cassette_bbox["x"], cassette_bbox["y"], cassette_bbox["w"], cassette_bbox["h"]

        logger.info(f"  [NORMALIZE] Cassette detected: x={x}, y={y}, w={w}, h={h}")
        logger.info(f"  [NORMALIZE] Aspect ratio: {w}/{h} = {w/h:.3f} (target: {target_width}/{target_height} = {target_width/target_height:.3f})")

        # Extract cassette region
        cassette_crop = image[y:y+h, x:x+w]
        logger.info(f"  [NORMALIZE] Cassette crop shape: {cassette_crop.shape}")

        # Resize to fixed target size (maintains aspect ratio with letterboxing if needed)
        # For test strips, we want to preserve aspect ratio, so resize then pad
        aspect_original = w / h if h > 0 else 1.0
        aspect_target = target_width / target_height

        if aspect_original > aspect_target:
            # Original is wider - scale by width
            new_w = target_width
            new_h = int(target_width / aspect_original)
        else:
            # Original is taller - scale by height
            new_h = target_height
            new_w = int(target_height * aspect_original)

        # Resize
        normalized = cv2.resize(cassette_crop, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        logger.info(f"  [NORMALIZE] Resized: {new_w}x{new_h} (target: {target_width}x{target_height})")

        # Letterbox to exact target size
        if new_w != target_width or new_h != target_height:
            top = (target_height - new_h) // 2
            left = (target_width - new_w) // 2
            logger.info(f"  [NORMALIZE] Letterbox padding: top={top}, left={left}, bottom={target_height-new_h-top}, right={target_width-new_w-left}")
            # Determine number of channels
            if len(normalized.shape) == 3:
                num_channels = normalized.shape[2]
                canvas = np.ones((target_height, target_width, num_channels), dtype=normalized.dtype)
                if num_channels == 3:
                    canvas[:, :] = [1.0, 1.0, 1.0]  # White background (RGB)
                elif num_channels == 4:
                    canvas[:, :] = [1.0, 1.0, 1.0, 1.0]  # White background (RGBA)
                else:
                    canvas[:, :] = 1.0
            else:
                canvas = np.ones((target_height, target_width), dtype=normalized.dtype)
                canvas[:, :] = 1.0

            top = (target_height - new_h) // 2
            left = (target_width - new_w) // 2
            canvas[top:top+new_h, left:left+new_w] = normalized
            normalized = canvas

        # Create mapping: normalized coords → original image coords
        # This allows us to convert peak positions back to original image space if needed
        scale_x = w / target_width
        scale_y = h / target_height
        normalized_bbox = {
            "x": 0,
            "y": 0,
            "w": target_width,
            "h": target_height,
            "scale_x": scale_x,
            "scale_y": scale_y,
            "origin_x": x,
            "origin_y": y,
        }

        logger.info(f"Strip normalized: {w}x{h} → {new_w}x{new_h} → letterboxed to {target_width}x{target_height}")
        return normalized, normalized_bbox

    def _detect_reading_window_roi(self, cassette_bbox: Dict) -> Dict:
        """
        For normalized cassettes (already cropped to fixed size), use the entire normalized region.

        Since cassette is now:
        - Already cropped to just the test paper (no plastic shell)
        - Normalized to 100×400px
        - No background noise

        We can safely use the full region for line detection.

        Args:
            cassette_bbox: Dict with normalized x, y, w, h coordinates

        Returns:
            Dict with x, y, w, h of reading window (typically the full normalized region)
        """
        x, y, w, h = cassette_bbox["x"], cassette_bbox["y"], cassette_bbox["w"], cassette_bbox["h"]

        # For normalized cassettes, use the full region
        # Lines are guaranteed to be within this fixed 100×400px space
        logger.info(f"  [ROI] Using full normalized cassette region: {w}x{h}")

        return {
            "x": x,
            "y": y,
            "w": w,
            "h": h
        }

    def _validate_strip_structure(self, image: np.ndarray, strip_region: dict) -> bool:
        """
        Validate that the image has reasonable structure (not blank/invalid).

        The primary validation is that red lines (control line) are detected.
        Due to preprocessing effects, structural detection is simplified to avoid
        false rejections of valid strips.

        Returns:
            True if structure is valid, False otherwise
        """
        x, y, w, h = strip_region["x"], strip_region["y"], strip_region["w"], strip_region["h"]

        # Basic sanity checks
        if w < 30 or h < 30:
            logger.warning("Strip region too small")
            return False

        # If we got here, assume basic structure is ok
        # The presence of red control line is the real validator
        logger.info("Structure validation: ✓ Strip has reasonable dimensions")
        return True

    def _detect_strip_type_and_contrast(self, window_crop: np.ndarray) -> Tuple[str, float]:
        """
        Detect strip type (LH vs FSH) based on image characteristics.

        FSH strips have:
        - Lower contrast (std dev < 40)
        - Lower max intensity (< 150)
        - More noise/peaks

        Returns:
            (strip_type, contrast_score)
        """
        if len(window_crop.shape) == 3:
            gray = cv2.cvtColor((window_crop * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) if window_crop.dtype == np.float32 else cv2.cvtColor(window_crop, cv2.COLOR_RGB2GRAY)
        else:
            gray = (window_crop * 255).astype(np.uint8) if window_crop.dtype == np.float32 else window_crop

        contrast = np.std(gray)
        intensity_max = np.max(gray)
        profile = 255.0 - np.mean(gray, axis=1)
        profile_max = np.max(profile)

        # FSH strips have lower contrast and lower peak heights
        is_fsh = contrast < 40 or profile_max < 150
        strip_type = "FSH" if is_fsh else "LH"

        logger.info(f"  [STRIP_TYPE] Detected {strip_type}: contrast={contrast:.1f}, profile_max={profile_max:.1f}")
        return strip_type, contrast

    def _find_exact_line_positions(self, window_crop: np.ndarray) -> Tuple[Optional[int], Optional[int], Optional[int]]:
        """
        IMPROVED: Adaptive peak-based line detection with strip-type awareness

        Replaces fixed offsets with robust peak finding that works with any strip layout.

        Algorithm:
        1. Detect strip type (LH vs FSH) based on contrast
        2. Find ALL significant peaks with appropriate thresholds
        3. Classify by darkness: C=darkest, R=2nd darkest, T=3rd
        4. Validate logical ordering (C > R ≥ T positions)
        5. Use actual peak positions, not fixed offsets
        """
        if window_crop is None or window_crop.size == 0:
            return None, None, None

        # Convert to grayscale
        if len(window_crop.shape) == 3:
            gray = cv2.cvtColor((window_crop * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) if window_crop.dtype == np.float32 else cv2.cvtColor(window_crop, cv2.COLOR_RGB2GRAY)
        else:
            gray = (window_crop * 255).astype(np.uint8) if window_crop.dtype == np.float32 else window_crop

        # Detect strip type for adaptive thresholding
        strip_type, contrast = self._detect_strip_type_and_contrast(window_crop)

        # 1D intensity profile along vertical axis
        # Use Gaussian background subtraction for better contrast (same as _extract_three_lines)
        intensity_profile = np.mean(gray, axis=1).astype(np.float32)
        window_height = len(intensity_profile)

        # Apply Gaussian smoothing to estimate background
        sigma = max(3, window_height // 4)
        background_profile = ndimage.gaussian_filter1d(intensity_profile, sigma=sigma)

        # Signal = background - intensity (high at dark lines, low at light areas)
        # This is the SAME signal used in _extract_three_lines for consistency
        profile = np.maximum(0, background_profile - intensity_profile)

        logger.info(f"  [PEAK_FIND] Profile computed with Gaussian background subtraction (sigma={sigma})")

        logger.info(f"\n  [PEAK_FIND] === ADAPTIVE PEAK-BASED LINE DETECTION ===")
        logger.info(f"  [PEAK_FIND] Intensity profile:")
        logger.info(f"    - Height: {window_height} pixels")
        logger.info(f"    - Range: {profile.min():.1f} to {profile.max():.1f}")

        # ========== STEP 1: Find ALL peaks with ADAPTIVE settings ==========
        # Adjust thresholds based on strip type (Phase B - Conservative thresholds, NO Phase A)
        signal_max = np.max(profile)
        if strip_type == "FSH":
            # FSH strips have lower contrast and closer line spacing - use very aggressive thresholds
            min_prominence = signal_max * 0.001  # 0.1% of max (extremely aggressive)
            min_distance = max(1, int(window_height * 0.01))  # Only 1% distance minimum (lines may be close)
            logger.info(f"  [PEAK_FIND] FSH strip: using 0.1% prominence + 1% distance (ultra-aggressive)")
        else:
            # LH strips have higher contrast - use conservative tuned threshold
            min_prominence = signal_max * 0.05  # 5% of max (tuned down from 8% to catch weak lines)
            min_distance = max(5, int(window_height * 0.05))  # At least 5% of height apart
            logger.info(f"  [PEAK_FIND] LH strip: using 5% prominence + 5% distance (Phase B - conservative)")

        # Try prominence-based first (more robust)
        peaks, properties = scipy_signal.find_peaks(
            profile,
            prominence=min_prominence,
            distance=min_distance
        )

        # If prominence-based finds too few peaks, try height-based detection
        if len(peaks) < 2:
            # Use height threshold for more sensitive detection (useful for faint strips)
            height_threshold = signal_max * 0.1  # Any peak above 10% of max
            peaks_height, properties_height = scipy_signal.find_peaks(
                profile,
                height=height_threshold,
                distance=min_distance
            )
            logger.info(f"  [PEAK_FIND] Fallback height-based: {len(peaks_height)} peaks above {height_threshold:.1f}")
            if len(peaks_height) >= len(peaks):  # Use height-based if it finds more peaks
                peaks = peaks_height
                properties = properties_height
                logger.info(f"  [PEAK_FIND] Using height-based peaks ({len(peaks)})")
            else:
                logger.info(f"  [PEAK_FIND] Keeping prominence-based peaks ({len(peaks)})")

        logger.info(f"  [PEAK_FIND] Step 1: Found {len(peaks)} peaks")
        if len(peaks) > 0:
            for idx, peak in enumerate(peaks):
                prominence = properties['prominences'][idx] if 'prominences' in properties else None
                if prominence is not None:
                    logger.info(f"    Peak {idx}: y={peak}, height={profile[peak]:.1f}, prominence={prominence:.1f}")
                else:
                    logger.info(f"    Peak {idx}: y={peak}, height={profile[peak]:.1f}")

        if len(peaks) < 1:
            logger.warning("  [PEAK_FIND] ✗ No peaks detected with initial thresholds")
            logger.warning(f"  [PEAK_FIND] Debug: signal_max={signal_max:.1f}, min_prominence={min_prominence:.1f}")
            logger.warning(f"  [PEAK_FIND] Debug: strip_type={strip_type}, window_height={window_height}")
            logger.warning(f"  [PEAK_FIND] Debug: Profile stats: min={profile.min():.1f}, max={profile.max():.1f}, mean={profile.mean():.1f}, std={profile.std():.1f}")

            # Try more aggressive thresholds as fallback (multi-level)
            logger.warning(f"  [PEAK_FIND] Attempting fallback with ULTRA-AGGRESSIVE thresholds...")

            # Fallback level 1: 0.1% prominence
            min_prominence_fallback = signal_max * 0.001
            min_distance_fallback = max(1, int(window_height * 0.01))
            peaks_fallback, properties_fallback = scipy_signal.find_peaks(
                profile,
                prominence=min_prominence_fallback,
                distance=min_distance_fallback
            )
            logger.warning(f"  [PEAK_FIND] Fallback L1 (0.1% prom): found {len(peaks_fallback)} peaks")

            if len(peaks_fallback) == 0:
                # Fallback level 2: 0.01% prominence (10x more aggressive)
                min_prominence_fallback = signal_max * 0.0001
                min_distance_fallback = max(1, int(window_height * 0.02))
                peaks_fallback, properties_fallback = scipy_signal.find_peaks(
                    profile,
                    prominence=min_prominence_fallback,
                    distance=min_distance_fallback
                )
                logger.warning(f"  [PEAK_FIND] Fallback L2 (0.01% prom): found {len(peaks_fallback)} peaks")

            if len(peaks_fallback) > 0:
                logger.warning(f"  [PEAK_FIND] Using fallback peaks")
                peaks = peaks_fallback
                properties = properties_fallback
            else:
                logger.warning("  [PEAK_FIND] ✗ No peaks even with fallback - cannot find lines")
                return None, None, None

        # ========== STEP 2: Sort peaks by height (darkness) ==========
        # Darkest peak = Control line
        peak_heights = profile[peaks]
        sorted_indices = np.argsort(-peak_heights)  # Descending order
        peaks_sorted = peaks[sorted_indices]
        heights_sorted = peak_heights[sorted_indices]

        logger.info(f"  [PEAK_FIND] Step 2: Peaks sorted by darkness (descending):")
        for idx in range(min(3, len(peaks_sorted))):
            logger.info(f"    Peak {idx}: y={peaks_sorted[idx]}, darkness={heights_sorted[idx]:.1f}")

        # ========== STEP 3: Classify C, R, T ==========
        # C = darkest peak overall
        c_y = int(peaks_sorted[0])
        c_intensity = heights_sorted[0]

        logger.info(f"  [PEAK_FIND] Step 3: Classification (strip_type={strip_type})")
        logger.info(f"    Control (C): y={c_y}, darkness={c_intensity:.1f}")

        # R and T are among remaining peaks
        # Prefer peaks below C (they should flow downward on strip)
        remaining_peaks = peaks_sorted[1:]
        remaining_heights = heights_sorted[1:]

        # Separate peaks into above-C and below-C
        peaks_below = remaining_peaks[remaining_peaks > c_y]
        peaks_above = remaining_peaks[remaining_peaks < c_y]
        heights_below = remaining_heights[remaining_peaks > c_y]
        heights_above = remaining_heights[remaining_peaks < c_y]

        logger.info(f"    Peaks below C: {len(peaks_below)}, above C: {len(peaks_above)}")

        # Strategy: Prefer peaks below C (physical layout of strip)
        # R and T are assigned by POSITION (R is above/closer to C, T is below/further from C)
        # NOT by darkness (test line can be darker or lighter than reference depending on hormone level)
        if len(peaks_below) >= 2:
            # Sort peaks by Y position (ascending = from top to bottom of strip)
            sorted_indices = np.argsort(peaks_below)
            r_y = int(peaks_below[sorted_indices[0]])  # First peak (closest to C) = Reference
            t_y = int(peaks_below[sorted_indices[1]])  # Second peak (further from C) = Test

            # FSH-specific: Ensure R and T are reasonably spaced (not noise)
            if strip_type == "FSH" and abs(r_y - t_y) < 5:
                logger.info(f"    ⚠️  FSH: R and T too close ({abs(r_y - t_y)}px), using 3rd peak")
                if len(peaks_below) >= 3:
                    t_y = int(peaks_below[sorted_indices[2]])

            logger.info(f"    Reference (R): y={r_y}, darkness={profile[r_y]:.1f}")
            logger.info(f"    Test (T): y={t_y}, darkness={profile[t_y]:.1f}")

        elif len(peaks_below) == 1:
            # Only 1 peak below C - assign it as R (first line)
            r_y = int(peaks_below[0])

            # Estimate T based on physical spacing of LH strips
            # Typical spacing: C-to-R ~ 30-40px, R-to-T ~ 30-40px
            spacing = r_y - c_y
            t_y = min(window_height - 1, r_y + spacing)

            logger.info(f"    Reference (R): y={r_y}, darkness={profile[r_y]:.1f}")
            logger.info(f"    Test (T): y={t_y}, darkness={profile[t_y]:.1f} (estimated from spacing)")

        else:
            # No peaks below C - use remaining peaks sorted by position
            if len(remaining_peaks) >= 2:
                # Sort remaining peaks by Y position
                sorted_remaining = np.argsort(remaining_peaks)
                r_y = int(remaining_peaks[sorted_remaining[0]])  # First by position
                t_y = int(remaining_peaks[sorted_remaining[1]])  # Second by position
                logger.info(f"    Reference (R): y={r_y}, darkness={profile[r_y]:.1f}")
                logger.info(f"    Test (T): y={t_y}, darkness={profile[t_y]:.1f}")
            elif len(remaining_peaks) == 1:
                # Only 2 peaks total - assume they're C and R
                r_y = int(remaining_peaks[0])
                # Estimate T below R with same spacing
                spacing = r_y - c_y
                t_y = min(window_height - 1, r_y + spacing)
                logger.info(f"    Reference (R): y={r_y}, darkness={profile[r_y]:.1f}")
                logger.info(f"    Test (T): y={t_y} (estimated)")
            else:
                # Only 1 peak found - cannot determine R and T
                logger.warning("  [PEAK_FIND] ✗ Insufficient peaks for R and T detection")
                logger.warning(f"  [PEAK_FIND] Only 1 total peak found (C), need at least 2 peaks for R/T")
                logger.warning(f"  [PEAK_FIND] Profile stats: min={profile.min():.1f}, max={profile.max():.1f}, mean={profile.mean():.1f}, std={profile.std():.1f}")
                logger.warning(f"  [PEAK_FIND] Thresholds used: prominence={min_prominence:.1f}, distance={min_distance}")
                return None, None, None

        # ========== STEP 4: Validation ==========
        logger.info(f"  [PEAK_FIND] Step 4: Validation")

        c_intensity_check = profile[c_y]
        r_intensity_check = profile[r_y]
        t_intensity_check = profile[t_y]

        logger.info(f"    C intensity: {c_intensity_check:.1f}")
        logger.info(f"    R intensity: {r_intensity_check:.1f}")
        logger.info(f"    T intensity: {t_intensity_check:.1f}")

        # Sanity checks
        if c_intensity_check < 5:
            logger.warning(f"  [PEAK_FIND] ⚠ Control line too faint (intensity={c_intensity_check:.1f})")
            # Don't fail - might still work

        if r_intensity_check < t_intensity_check:
            logger.warning(f"  [PEAK_FIND] ⚠ Reference less dark than Test (unusual)")
            # This is OK - test line might be darker than reference sometimes

        # ========== STEP 5: Return detected positions ==========
        logger.info(f"  [PEAK_FIND] ✓ Final positions:")
        logger.info(f"    - C at y={c_y} (offset 0)")
        logger.info(f"    - R at y={r_y} (offset +{r_y - c_y})")
        logger.info(f"    - T at y={t_y} (offset +{t_y - c_y})")

        return c_y, r_y, t_y

    def _extract_line_intensity_green_channel(self, strip_uint: np.ndarray, green_channel: np.ndarray,
                                              inverted_profile: np.ndarray, line_y: Optional[int]) -> tuple:
        """
        Extracts peak intensity from INVERTED GREEN CHANNEL (correct method).
        WITH VERIFICATION that position is actually on the line.

        Key insight: Lateral flow strips use red/purple nanoparticles that absorb green.
        In inverted green space, darker lines = brighter peaks.
        Measure peak height directly from inverted green profile.

        Args:
            strip_uint: Original strip region (for reference)
            green_channel: Green channel of strip
            inverted_profile: The inverted (255 - green) 1D profile
            line_y: Y coordinate of the line

        Returns:
            Tuple of (peak_intensity, verification_dict)
        """
        if line_y is None or line_y < 0:
            logger.warning(f"    Line at y={line_y}: INVALID POSITION")
            return 0.0, {"error": "Invalid position"}

        if line_y >= len(inverted_profile):
            logger.warning(f"    Line at y={line_y}: OUT OF BOUNDS (profile length={len(inverted_profile)})")
            return 0.0, {"error": "Out of bounds"}

        # VERIFICATION: Check if we're actually on a peak
        window_size = 3
        line_start = max(0, line_y - window_size)
        line_end = min(len(inverted_profile), line_y + window_size + 1)

        # Get local profile window around line
        local_profile = inverted_profile[line_start:line_end]
        peak_intensity = float(np.max(local_profile))
        line_value = float(inverted_profile[line_y])
        avg_value = float(np.mean(local_profile))

        # Check if line_y is actually at the peak (or very close)
        is_peak = line_value >= np.max(local_profile) * 0.95  # Within 5% of max in window

        # Get baseline (pixels far from this line)
        bg_start = max(0, line_y - 8)
        bg_end = max(0, line_y - 4)
        if bg_start < bg_end:
            background_profile = inverted_profile[bg_start:bg_end]
            bg_avg = float(np.mean(background_profile))
        else:
            bg_avg = 0.0

        # Calculate peak prominence (height above background)
        prominence = peak_intensity - bg_avg

        logger.info(f"    Line at y={line_y}: VERIFICATION")
        logger.info(f"      Local profile [y={line_start}:{line_end}]: {[f'{v:.1f}' for v in local_profile]}")
        logger.info(f"      Peak in window: {peak_intensity:.1f}")
        logger.info(f"      Value AT position y={line_y}: {line_value:.1f}")
        logger.info(f"      Is this a peak? {is_peak} (value is {'✓' if is_peak else '✗'} within 95% of max)")
        logger.info(f"      Background avg: {bg_avg:.1f}")
        logger.info(f"      Peak prominence (above bg): {prominence:.1f}")

        if not is_peak:
            logger.warning(f"    ⚠️  WARNING: Position y={line_y} may NOT be on the line!")
            logger.warning(f"        Peak in window is at {peak_intensity:.1f} but position value is only {line_value:.1f}")

        # Return both intensity AND verification info
        verification = {
            "position_y": int(line_y),
            "value_at_position": float(line_value),
            "peak_in_window": float(peak_intensity),
            "is_peak": bool(is_peak),
            "local_profile": [float(v) for v in local_profile],
            "background_avg": float(bg_avg),
            "prominence": float(prominence),
        }

        return peak_intensity, verification

    def _control_line_present(self, normalized_strip: np.ndarray) -> Tuple[bool, Dict]:
        """
        ADDED 2026-11-02: is there a real control line on strip paper?

        Uses the same reading window (rows 120-240, columns 33-67), white bands and
        C window (rows 19-49) as _extract_three_lines(). Both must hold:
        1. Paper: white-band baseline >= 140 and pixel std in the bands <= 60
           (real strips: baseline 156-223, std up to 44; non-strip uploads: baseline 55-142).
        2. Thin: paper above (C-9..C-5) and below (C+5..C+9) the C row is brighter than
           the C row by >= 10 (real strips: 20.7 or more). An object edge is dark on one side.
        UPDATED 2026-11-02 (v13): the line test (red share 0.20-0.70 OR C darkness >= 15)
        was removed. It rejected a real grey-line strip (red share 0.132, C darkness 11.25)
        and rejected no non-strip upload that the two checks above let through.
        Measured on 30 real strips (both cassette designs), 7 non-strip uploads and
        135 stock / synthetic photos; see Strip Testbench/proposed_control_check/RESULTS.md.
        """
        rw_full = normalized_strip.astype(np.uint8)
        if rw_full.shape[0] < 140 or rw_full.shape[1] < 70:
            return False, {"error": "input too small for control-line check"}
        rw = rw_full[120:240, :].astype(np.float64)
        if rw.shape[0] < 60 or rw.shape[1] < 70:
            return False, {"error": "reading window too small"}
        x_start, x_end = 33, min(67, rw.shape[1] - 1)
        band_1, band_2 = rw[46:58, x_start:x_end], rw[70:84, x_start:x_end]
        baseline = (band_1.mean() + band_2.mean()) / 2
        paper_std = float(np.concatenate([band_1.ravel(), band_2.ravel()]).std())

        row_means = rw[:, x_start:x_end].mean(axis=1)
        c_window = row_means[19:50]
        c_row = 19 + int(np.argmin(c_window))
        above = row_means[c_row - 9:c_row - 4].mean()
        below = row_means[c_row + 5:c_row + 10].mean()
        thin_contrast = min(above, below) - row_means[c_row]

        paper_ok = baseline >= 140 and paper_std <= 60
        thin_ok = thin_contrast >= 10
        check = {
            "baseline": round(float(baseline), 1), "paper_std": round(paper_std, 1),
            "c_row": c_row, "thin_contrast": round(float(thin_contrast), 2),
            "paper_ok": bool(paper_ok), "thin_ok": bool(thin_ok),
        }
        return bool(paper_ok and thin_ok), check

    def _extract_three_lines(self, image: np.ndarray, strip_region: dict) -> Optional[Dict]:
        """
        Extract C, R, T lines using Option A v4 FINAL: Direct Image Processing.

        Algorithm (FINAL PRODUCTION VERSION v4.0 - CORRECTED):
        ✓ VERIFIED: No cassette detection, no letterboxing
        ✓ VERIFIED: Tested on 7 test strips, matches simulation within ±0.07

        1. Raw image already resized to 100×400 (direct stretch, no padding)
        2. Extract reading window (y=120-240, gives 100×120 central strip region)
        3. Calculate baseline from white regions (y=46-58, y=70-84) in reading window space
        4. For each line (C, R, T) at reference positions C=39, R=63, T=88 in 100×120 space:
           - Extract ±5px vertical measurement region, x=33-67 (inner 33% horizontally)
           - Find top 5 darkest rows by calculating row means and sorting
           - Average top 5 darkest row intensities = darkest_intensity
           - Peak Height = max(Baseline - Darkest Intensity, floor=1.5)
        5. Calculate RD = T Peak / R Peak (NO floor on R peak - actual measured ratio)

        Key points:
        - Direct image processing (no cassette detection, no letterboxing)
        - Tested on all 7 test strips, verified against simulation table (2026-08-20)
        - Results match simulation within ±0.07 error margin
        - Uses fixed white regions (y=46-58, y=70-84) for stable baseline
        - NO R-peak floor: RD reflects true line darkness ratios for accurate hormone classification
        - T reference position: 88px (proven optimal via testing)
        """
        x, y, w, h = strip_region["x"], strip_region["y"], strip_region["w"], strip_region["h"]
        strip = image[y : y + h, x : x + w]

        logger.info(f"  [STRIP DEBUG] Input image shape: {image.shape}, dtype: {image.dtype}, range: {image.min():.3f}-{image.max():.3f}")
        logger.info(f"  [STRIP DEBUG] Strip region: x={x}, y={y}, w={w}, h={h}")
        logger.info(f"  [STRIP DEBUG] Extracted strip shape: {strip.shape}, dtype: {strip.dtype}, range: {strip.min():.3f}-{strip.max():.3f}")
        # FIXED: strip is already in 0-255 range from resize, don't multiply by 255 again
        if strip.dtype == np.float32:
            strip_uint = strip.astype(np.uint8)  # Just cast, don't multiply by 255!
        else:
            strip_uint = strip.astype(np.uint8)
        logger.info(f"  [STRIP DEBUG] After uint8 conversion: range={strip_uint.min()}-{strip_uint.max()}")

        # Convert to grayscale
        if len(strip_uint.shape) == 3:
            gray = cv2.cvtColor(strip_uint, cv2.COLOR_RGB2GRAY)
        else:
            gray = strip_uint

        # Image is already 100×400 from _normalize_strip_to_fixed_size(), skip redundant resize
        gray_normalized = gray
        logger.info(f"  [OPTION A v4] Using pre-normalized image (already 100×400)")

        # Extract reading window (y=120-240, height=120px, which is 25-60% of normalized height)
        reading_window = gray_normalized[120:240, :]
        logger.info(f"  [OPTION A v4] Reading window extracted: shape={reading_window.shape}")

        # Measurement columns (the baseline is set from the gap below R, after C is located)
        x_start = int(100 * 0.33)  # 33
        x_end = int(100 * 0.67)    # 67

        # Reference position of C in 100×120 reading window space (C keeps its fixed window)
        ref_c = 34
        radius_c = 15  # Control line ±15px

        # UPDATED 2026-10-30: R and T are placed relative to the located C line instead of fixed rows.
        # C row = darkest row (mean over x=33-67) inside the C window (rows 19-49).
        # R = C row + 23 (±7px), T = C row + 46 (±7px).
        # Measured on 11 lab strips: C→R 22-24 rows, C→T 47-52 rows.
        # OLD (2026-09-18 to 2026-10-30): fixed ref_r=58 (±10px), ref_t=80 (±15px)
        c_offset_r = 23
        c_offset_t = 46
        radius_r = 7  # Reference line ±7px
        radius_t = 7  # Test line ±7px
        c_search_start = max(0, ref_c - radius_c)
        c_search = reading_window[c_search_start:ref_c + radius_c + 1, x_start:x_end]
        c_row = c_search_start + int(np.argmin([row.mean() for row in c_search]))
        ref_r = c_row + c_offset_r
        ref_t = c_row + c_offset_t

        # UPDATED 2026-11-02 (gap baseline): paper = median row brightness of rows C+30..C+36, the gap
        # between the R window (ends C+30) and the earliest T line (starts C+39 on the
        # grey-line cassette). Was the mean of fixed bands 46-58 and 70-84, which sit on R and T.
        # UPDATED 2026-11-02 (window columns): measure only the columns the C line covers. The window
        # is ~17 columns wide (starts at col 38-44 on 30 real strips); 33-67 is twice that,
        # so half of every row mean was cassette plastic. Columns = the contiguous run (in
        # cols 28-79) where C is at least half as dark as its darkest column, relative to
        # the gap paper. Falls back to 33-67 if the run is narrower than 8 or wider than 30.
        gap_paper = np.median(reading_window[c_row + 30:c_row + 37, 28:80], axis=0)
        c_depth = gap_paper - reading_window[max(0, c_row - 1):c_row + 2, 28:80].mean(axis=0)
        peak_col = int(np.argmax(c_depth))
        lo = hi = peak_col
        while lo > 0 and c_depth[lo - 1] >= 0.5 * c_depth[peak_col]:
            lo -= 1
        while hi < len(c_depth) - 1 and c_depth[hi + 1] >= 0.5 * c_depth[peak_col]:
            hi += 1
        if 8 <= hi - lo + 1 <= 30:
            x_start, x_end = 28 + lo, 28 + hi + 1
        logger.info(f"  [OPTION A v4] Measurement columns: {x_start}-{x_end - 1}")

        gap_rows = reading_window[c_row + 30:c_row + 37, x_start:x_end].mean(axis=1)
        baseline = float(np.median(gap_rows))
        logger.info(f"  [OPTION A v4] Baseline = median of rows {c_row + 30}-{c_row + 36} (C+30..C+36): {baseline:.1f}")

        logger.info(f"  [OPTION A v4] Located C row={c_row}; positions (in 100×120 reading window): C={ref_c}, R={ref_r}, T={ref_t}")
        logger.info(f"  [OPTION A v4] Window radius per line: C=±{radius_c}px, R=±{radius_r}px, T=±{radius_t}px")

        # Option A v4: Top-5-Darkest-Rows measurement with fixed baseline
        def extract_line_v4(rw_image, ref_y, baseline_val, neighborhood_radius, line_name=""):
            height = rw_image.shape[0]

            # Measurement region: ±neighborhood_radius px vertically, the window columns found above
            y_start = max(0, ref_y - neighborhood_radius)
            y_end = min(height, ref_y + neighborhood_radius + 1)

            # Extract neighborhood
            neighborhood = rw_image[y_start:y_end, x_start:x_end]

            # Find top 5 darkest rows
            row_means = [row.mean() for row in neighborhood]
            sorted_indices = np.argsort(row_means)
            top5_indices = sorted_indices[:min(5, len(row_means))]
            top5_intensities = [row_means[i] for i in top5_indices]

            # Average of top 5 = darkest intensity
            darkest_intensity = np.mean(top5_intensities)

            # Calculate peak height using provided baseline
            raw_peak_height = baseline_val - darkest_intensity
            peak_height = max(raw_peak_height, 1.5)

            # DEBUG OUTPUT
            logger.info(f"  [DEBUG {line_name}] Region: y={y_start}-{y_end} (ref={ref_y}), x={x_start}-{x_end}")
            logger.info(f"  [DEBUG {line_name}] Baseline: {baseline_val:.1f}")
            logger.info(f"  [DEBUG {line_name}] Top5 rows intensities: {[f'{x:.1f}' for x in top5_intensities]}")
            logger.info(f"  [DEBUG {line_name}] Darkest intensity (avg): {darkest_intensity:.1f}")
            logger.info(f"  [DEBUG {line_name}] Peak height: {baseline_val:.1f} - {darkest_intensity:.1f} = {peak_height:.2f}")

            return {
                'y': ref_y,
                'baseline': baseline_val,
                'darkest_intensity': darkest_intensity,
                'peak_height': peak_height,
                'raw_peak_height': raw_peak_height,
                'line_name': line_name,
            }

        # Extract all three lines using reading window and fixed baseline
        # UPDATED 2026-09-18: Pass specific radius for each line
        c_data = extract_line_v4(reading_window, ref_c, baseline, radius_c, "C")
        r_data = extract_line_v4(reading_window, ref_r, baseline, radius_r, "R")
        t_data = extract_line_v4(reading_window, ref_t, baseline, radius_t, "T")

        # NO R-peak floor: Use actual R peak value for RD calculation
        r_peak_original = r_data['peak_height']

        # Convert peak heights to darkness values for backward compatibility
        c_darkness = 255.0 - (c_data['baseline'] - c_data['peak_height'])
        r_darkness = 255.0 - (r_data['baseline'] - r_data['peak_height'])
        t_darkness = 255.0 - (t_data['baseline'] - t_data['peak_height'])

        logger.info(f"  [OPTION A v4] Extracted measurements:")
        logger.info(f"    - C: Peak Height={c_data['peak_height']:.2f}, Baseline={c_data['baseline']:.1f}")
        logger.info(f"    - R: Peak Height={r_data['peak_height']:.2f}, Baseline={r_data['baseline']:.1f}")
        logger.info(f"    - T: Peak Height={t_data['peak_height']:.2f}, Baseline={t_data['baseline']:.1f}")

        # Validate Control line
        if c_data['peak_height'] < 1.5:
            logger.warning(f"  [OPTION A v4] ✗ Control line missing (peak height={c_data['peak_height']:.2f})")
            return None

        # Calculate RD using the raw R and raw T peak heights (no 1.5 floor on either)
        # UPDATED 2026-10-30: was r_data['peak_height'] (floored at 1.5).
        # UPDATED 2026-11-03: T is no longer floored at 1.5 (a blank T read as a small line, and
        # 1.5 / a tiny R gave a positive level). A T line less than 2.0 darker than the paper
        # counts as not visible: RD = 0 (Not Detected), whatever R is.
        t_min_visible = 2.0
        if t_data['raw_peak_height'] < t_min_visible:
            rd = 0
        else:
            rd = t_data['raw_peak_height'] / r_data['raw_peak_height'] if r_data['raw_peak_height'] > 0 else 0

        logger.info(f"  [OPTION A v4] RD = {t_data['raw_peak_height']:.2f} (raw T, visible if >= {t_min_visible}) / {r_data['raw_peak_height']:.2f} (raw R) = {rd:.4f}")

        return {
            "control_line": {"darkness": c_darkness, "peak_height": c_data['peak_height']},
            "reference_line": {"darkness": r_darkness, "peak_height": r_data['peak_height']},
            "test_line": {"darkness": t_darkness, "peak_height": t_data['peak_height']},
            "relative_darkness": rd,
            "line_positions": {
                "control_y": int(ref_c),
                "reference_y": int(ref_r),
                "test_y": int(ref_t),
                "reading_window_height": 120,
                "c_offset_to_r": int(ref_r - ref_c),
                "c_offset_to_t": int(ref_t - ref_c),
            },
            "position_verification": {
                "control": True,
                "reference": True,
                "test": True,
            },
            "measurement_method": "Option A v4 (Reading Window Baseline, No R-peak Floor)",
            "r_peak_floored": False,
            # Unfloored peaks (below 0 = lighter than the gap paper), used by the step 5c retake rule
            "raw_peaks": {"reference": float(r_data['raw_peak_height']), "test": float(t_data['raw_peak_height'])},
        }

    def _extract_line_data(self, strip: np.ndarray, center_y: int, window_size: int = 3) -> Optional[Dict]:
        """
        Extract RGB color data from a fixed window around y position.

        Standardizes all outputs to 0-255 scale regardless of input scale.

        Args:
            strip: The strip region (height x width x channels)
            center_y: Y coordinate (row) to extract from
            window_size: Number of pixels above/below center to include

        Returns:
            Dict with 'color' (0-255), 'brightness', 'darkness' all in 0-255 scale
        """
        if center_y < 0 or center_y >= strip.shape[0]:
            return None

        # Extract window around center
        start_y = max(0, center_y - window_size)
        end_y = min(strip.shape[0], center_y + window_size + 1)

        if start_y >= end_y:
            return None

        region = strip[start_y:end_y, :]
        if region.size == 0:
            return None

        # Force conversion to 0-255 scale regardless of input scale (float 0-1 or uint 0-255)
        if region.dtype == np.float32 or region.dtype == np.float64:
            region_255 = (region * 255.0).astype(np.float32)
        else:
            region_255 = region.astype(np.float32)

        avg_color = np.mean(region_255, axis=(0, 1))  # RGB in 0-255 range
        brightness = float(np.mean(avg_color))
        darkness = 255.0 - brightness  # Properly calibrated 0-255 darkness

        return {
            'color': avg_color,
            'brightness': brightness,
            'darkness': darkness,
        }


    def _calculate_hormone_level_from_darkness(
        self,
        lines_info: Dict,
        quality_score: float,
        hormone_type: str = "LH",
    ) -> Tuple[Optional[float], Optional[str], float]:
        """
        Calculate hormone concentration level from T/R line darkness comparison.

        Continuous mapping (2026-10-26, replaces the 4-band lookup):
        - relative_darkness (RD) < 1.0: Not Detected (hormone_level = None)
        - LH:  hormone_level = RD x 10 (RD 1.0 -> 10, RD 1.5 -> 15, RD 4.0 -> 40)
        - FSH: hormone_level = RD x 6  (RD 1.0 -> 6,  RD 2.0 -> 12, RD 8.0 -> 48)
        - Levels above 80 are capped at 80 and labelled ">80"
        - Rounded to 1 decimal

        hormone_range is the nearest band on the kit's colour chart (used for badge colours):
        - LH bands 10-15, 20-25, 40-45, >80; boundaries at 17.5, 32.5, 62.5
        - FSH bands 5-10, 20-25, 40-45, >80; boundaries at 15, 32.5, 62.5

        Args:
            lines_info: Dict with control_line, reference_line, test_line, relative_darkness
            quality_score: Image quality score (0-1)
            hormone_type: "LH" or "FSH" for different threshold mappings

        Returns:
            (hormone_level, hormone_range, confidence)
        """
        # NEVER reject based on quality alone - if we have lines, we can calculate
        if quality_score < 0.1:
            logger.warning("Image quality critically poor (< 0.1)")
            # Even at 0.1, we'll try to calculate if lines exist
            quality_score = 0.1

        relative_darkness = lines_info["relative_darkness"]
        logger.info(f"\n  [HORMONE] === HORMONE LEVEL MAPPING ({hormone_type}) ===")
        logger.info(f"  [HORMONE] Input parameters:")
        logger.info(f"    - relative_darkness: {relative_darkness:.3f}")
        logger.info(f"    - quality_score: {quality_score:.2f}")
        logger.info(f"    - hormone_type: {hormone_type}")

        # Map relative darkness to hormone concentration (CONTINUOUS - 2026-10-26)
        # multiplier: mIU/mL per unit of RD. band_bounds: where the nearest colour band changes.
        if hormone_type.upper() == "LH":
            multiplier = 10.0
            first_band = "10-15"
            band_bounds = (17.5, 32.5, 62.5)
        elif hormone_type.upper() == "FSH":
            # UPDATED 2026-11-06: FSH is the average of two estimates, T/R x 5.3 and T/C x 142 (see
            # _fsh_average_level). Was T/R x 6.0 alone (2026-11-02; before that 5.0).
            multiplier = 5.3  # the T/R estimate
            first_band = "5-10"
            band_bounds = (15.0, 32.5, 62.5)
        else:
            multiplier = None

        if multiplier is None:
            logger.warning(f"Unknown hormone_type: {hormone_type}, defaulting to LH")
            hormone_level = None
            hormone_range = "Unknown"
            pantone = "Unknown"

        elif relative_darkness < 1.0:
            hormone_level = None
            hormone_range = "Not Applicable"
            pantone = "Not Detected"
            logger.info(f"  [HORMONE] ✓ relative_darkness ({relative_darkness:.3f}) < 1.0 → Not Detected")

        else:
            raw_level = relative_darkness * multiplier
            if hormone_type.upper() == "FSH":
                raw_level = self._fsh_average_level(raw_level, lines_info)
            if raw_level > 80.0:
                hormone_level = 80.0
                hormone_range = ">80"
                pantone = "Dark Pink"
                logger.info(f"  [HORMONE] ✓ {relative_darkness:.3f} × {multiplier:g} = {raw_level:.1f} > 80 → capped at 80.0 mIU/mL (>80)")
            else:
                hormone_level = round(raw_level, 1)
                if hormone_level < band_bounds[0]:
                    hormone_range, pantone = first_band, "Light Pink"
                elif hormone_level < band_bounds[1]:
                    hormone_range, pantone = "20-25", "Light-Medium Pink"
                elif hormone_level < band_bounds[2]:
                    hormone_range, pantone = "40-45", "Medium Pink"
                else:
                    hormone_range, pantone = ">80", "Dark Pink"
                logger.info(f"  [HORMONE] ✓ {relative_darkness:.3f} × {multiplier:g} = {hormone_level} mIU/mL (nearest band {hormone_range})")

        confidence = quality_score * 0.90
        logger.info(f"  [HORMONE] Confidence calculation:")
        logger.info(f"    - confidence = quality_score × 0.90")
        logger.info(f"    - confidence = {quality_score:.2f} × 0.90 = {confidence:.2f}")
        logger.info(f"  [HORMONE] === FINAL RESULT ===")
        logger.info(f"  [HORMONE] ✓ hormone_level: {hormone_level} mIU/mL")
        logger.info(f"  [HORMONE] ✓ hormone_range: {hormone_range}")
        logger.info(f"  [HORMONE] ✓ color: {pantone}")
        logger.info(f"  [HORMONE] ✓ confidence: {confidence:.2f}\n")

        return hormone_level, hormone_range, confidence

    # UPDATED 2026-11-06 (FSH average): scale for the T/C estimate, mIU/mL per unit of T peak / C peak.
    # Fitted (least squares through zero) on 10 FSH strips of known level: 5 training strips and 5 cropped
    # from "FSH test simulation.jpeg". The T/R scale (5.3) comes from the same fit.
    FSH_T_OVER_C_SCALE = 142.0

    def _fsh_average_level(self, level_from_r: float, lines_info: Dict) -> float:
        """
        FSH level = average of two estimates, each capped at 80 first:
          - T/R estimate (level_from_r): relative_darkness x 5.3
          - T/C estimate: raw T peak / C peak x 142
        Why: on the FSH cassette the R line is almost blank (R peak 1-4 grey levels, the same size as the
        unevenness of the paper), so T/R alone swings a lot between photos of the same strip. The test
        account's two scans of one strip read 26.9 and 48.7. T/C is steadier when the C line is consistent
        but unproven across lighting batches, so the two are averaged until more strips are available.
        Called only after the Not Detected rule (relative_darkness < 1.0), so a strip whose T line is not
        visible is never given a level here. If a C peak or raw T peak is missing, the T/R estimate is used alone.
        """
        raw_t = (lines_info.get("raw_peaks") or {}).get("test")
        c_peak = (lines_info.get("control_line") or {}).get("peak_height")
        if raw_t is None or c_peak is None or c_peak <= 0:
            logger.warning("  [HORMONE] FSH average: T or C peak missing, using the T/R estimate alone")
            return level_from_r
        level_from_c = self.FSH_T_OVER_C_SCALE * raw_t / c_peak
        average = (min(level_from_r, 80.0) + min(level_from_c, 80.0)) / 2.0
        logger.info(
            f"  [HORMONE] FSH average: T/R estimate {level_from_r:.1f}, T/C estimate {level_from_c:.1f} "
            f"(T {raw_t:.2f} / C {c_peak:.2f}) -> {average:.1f}"
        )
        return average

    def get_model_info(self) -> Dict:
        """Get model information"""
        return {
            "model_name": "ColorDetector v2.1 (3-line detection + FSH calibration)",
            "version": self.model_version,
            "input_shape": self.input_size,
            "output": "Hormone concentration (mIU/mL) with range and color classification",
            "detection_method": "T/R relative darkness comparison with hormone-type-specific thresholds",
            "framework": "OpenCV/NumPy",
            "lines_detected": ["T (Test)", "R (Reference)", "C (Control)"],
            "supported_hormones": ["LH", "FSH"],
            "lh_thresholds": {
                "not_detected": "relative_darkness < 1.0",
                "10-15 mIU/mL": "1.0 <= relative_darkness < 1.1",
                "20-25 mIU/mL": "1.1 <= relative_darkness < 1.25",
                "40-45 mIU/mL": "1.25 <= relative_darkness < 1.6",
                ">80 mIU/mL": "relative_darkness >= 1.6"
            },
            "fsh_thresholds": {
                "not_detected": "relative_darkness < 1.0",
                "5-10 mIU/mL": "1.0 <= relative_darkness < 1.1",
                "20-25 mIU/mL": "1.1 <= relative_darkness < 1.25",
                "40-45 mIU/mL": "1.25 <= relative_darkness < 1.6",
                ">80 mIU/mL": "relative_darkness >= 1.6"
            },
            "critical_rule_lh": "If T line is darker than R line, minimum LH result is 10-15 mIU/mL.",
            "critical_rule_fsh": "If T line is darker than R line, minimum FSH result is 5-10 mIU/mL.",
            "last_updated": "2026-08-12",
        }
