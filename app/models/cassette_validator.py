"""
Cassette Validator Module
Validates that the image contains a complete, properly framed LH/FSH test cassette
before attempting color analysis.
"""

import numpy as np
import cv2
from typing import Tuple, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class CassetteValidator:
    """
    Validates test cassette images for proper framing and completeness.

    Criteria for VALID image:
    - Entire plastic cassette visible within frame
    - Both Sample Well (circular, marked 'S') and Result Window (rectangular, marked 'C'/'T') fully visible
    - Cassette takes up at least 20% of frame
    - Cassette not significantly cropped at edges

    Criteria for INVALID image:
    - Cassette cut off at image edges
    - Only sample well visible without result window
    - Only result window visible without sample well
    - Cassette too small or too large
    """

    def __init__(self):
        """Initialize validator"""
        self.min_cassette_area_ratio = 0.15  # Cassette should be at least 15% of frame
        self.max_cassette_area_ratio = 0.95  # Cassette shouldn't be >95% of frame
        logger.info("CassetteValidator initialized")

    def validate_image(self, image: np.ndarray) -> Tuple[bool, Dict]:
        """
        Validate that image contains a test cassette with red control line.
        Uses simplified logic focused on red line presence.

        Args:
            image: numpy array of image (RGB, values 0-1 float or 0-255 uint8)

        Returns:
            (is_valid, info_dict)
        """
        try:
            # Ensure uint8
            if image.dtype == np.float32 or image.dtype == np.float64:
                image_uint8 = (image * 255).astype(np.uint8)
            else:
                image_uint8 = image.astype(np.uint8)

            img_h, img_w = image_uint8.shape[:2]
            total_pixels = img_h * img_w
            logger.info(f"Simple cassette validation: {img_w}x{img_h}")

            # Check: Does image have RED CONTROL LINES (not just scattered red pixels)?
            # Valid test strips have significant red line pixels, invalid ones have minimal red
            red_line_pixels = self._count_red_pixels(image_uint8)

            # Dynamic threshold: Scale based on image resolution to handle different input sizes
            # For standard 960×1280 image: 960*1280*0.0003 ≈ 368 pixels
            # For low-res 300×200 image: 300*200*0.0003 ≈ 18 pixels (clamped to 30)
            # This fixes resolution-dependent failures on cropped/low-res images
            min_red_threshold = max(30, int(total_pixels * 0.0003))

            logger.info(f"  [CASSETTE] Red line pixels: {red_line_pixels:.0f} (threshold: >{min_red_threshold})")
            if red_line_pixels < min_red_threshold:
                logger.warning(f"  [CASSETTE] ✗ Too few red pixels ({red_line_pixels:.0f}) - control line not detected")
                return False, {
                    "valid": False,
                    "error": "Control line not detected",
                    "details": "This does not appear to be a complete test strip with a red control line"
                }

            logger.info(f"  [CASSETTE] ✓ Valid test strip with {red_line_pixels:.0f} red pixels")
            return True, {
                "valid": True,
                "red_pixel_count": red_line_pixels,
                "details": "Test strip has valid control line"
            }

        except Exception as e:
            logger.error(f"Validation error: {e}")
            return False, {
                "valid": False,
                "error": "Validation error",
                "details": f"Error validating image: {str(e)}"
            }

    def _count_red_pixels(self, image: np.ndarray) -> int:
        """
        Count red pixels that form LINE shapes (not scattered pixels).
        A valid control line should be:
        1. Elongated (aspect ratio > 1.2)
        2. At least 10 pixels
        3. Faint T/R lines count too
        """
        if len(image.shape) != 3 or image.shape[2] < 3:
            return 0

        hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)

        # Red in HSV - VERY permissive to match color_detector's thresholds for faint lines
        # Must match color_detector's ranges to avoid rejecting images with faint T/R lines
        lower_red1 = np.array([0, 5, 20])      # Min saturation 5 (very faint pinks OK), min value 20
        upper_red1 = np.array([30, 255, 255]) # Extended hue to 30 for broader red spectrum
        lower_red2 = np.array([130, 5, 20])   # Extended lower hue to 130
        upper_red2 = np.array([180, 255, 255])

        mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
        mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
        mask = cv2.bitwise_or(mask1, mask2)

        # Find contours in red mask
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        # Count red regions that are line-shaped (can be faint)
        line_pixels = 0
        for contour in contours:
            area = cv2.contourArea(contour)

            # Lower threshold to catch faint lines: 10 pixels instead of 30
            if area < 10:
                continue

            x, y, w, h = cv2.boundingRect(contour)

            # More permissive aspect ratio: 1.2 instead of 1.5 (catches shorter/faint lines)
            aspect_ratio = max(w, h) / (min(w, h) + 1e-6)
            if aspect_ratio > 1.2:
                line_pixels += area

        return line_pixels

    def _find_cassette_region(self, image: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        """
        Find the bounding box of the white test cassette.
        Uses adaptive thresholding to handle varied lighting in real photos.

        Returns:
            (x, y, width, height) of cassette, or None if not found
        """
        img_h, img_w = image.shape[:2]

        # Convert to grayscale
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        else:
            gray = image

        # Use adaptive thresholding for better results with varied backgrounds
        # This handles shadows and lighting variations better than fixed threshold
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 5
        )

        # Apply morphological operations to connect nearby white regions
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)

        # Find contours
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if not contours:
            logger.debug("No white regions found in image")
            return None

        logger.debug(f"Found {len(contours)} potential contours")

        # Find contours that resemble a cassette (rectangular, reasonable size)
        valid_contours = []

        for contour in contours:
            area = cv2.contourArea(contour)

            # Cassette should be at least 5% of image and at most 80%
            area_ratio = area / (img_w * img_h)
            if area_ratio < 0.05 or area_ratio > 0.80:
                continue

            # Get bounding box
            x, y, w, h = cv2.boundingRect(contour)

            # Cassette is elongated (aspect ratio between 1.2:1 and 6:1)
            aspect_ratio = max(w, h) / (min(w, h) + 1e-6)
            if aspect_ratio < 1.2 or aspect_ratio > 6.0:
                logger.debug(f"Rejected: aspect ratio {aspect_ratio:.2f}")
                continue

            # Minimum size check
            if w < 50 or h < 50:
                continue

            # Check if contour is roughly rectangular (not too many corners)
            epsilon = 0.02 * cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, epsilon, True)

            # Rectangles should have ~4 corners (allow 3-6 for robustness)
            if len(approx) < 3 or len(approx) > 8:
                continue

            logger.debug(f"Valid: {w}x{h}, ratio={area_ratio:.1%}, aspect={aspect_ratio:.2f}")
            valid_contours.append((x, y, w, h, area))

        if not valid_contours:
            logger.debug(f"No valid cassette contours found")
            return None

        # Return the largest valid contour
        cassette_region = max(valid_contours, key=lambda x: x[4])
        x, y, w, h, area = cassette_region

        logger.info(f"Cassette: {w}x{h} @ ({x},{y}), {(area/(img_w*img_h)):.1%}")
        return (x, y, w, h)

    def _find_cassette_components(
        self, image: np.ndarray, cassette_region: Tuple[int, int, int, int]
    ) -> Tuple[bool, bool]:
        """
        Find sample well (circle) and result window (rectangle) within cassette.

        Returns:
            (sample_well_found, result_window_found)
        """
        x, y, w, h = cassette_region

        # Extract cassette region
        cassette_img = image[y:y+h, x:x+w]

        # Convert to grayscale for circle/shape detection
        if len(cassette_img.shape) == 3:
            gray = cv2.cvtColor(cassette_img, cv2.COLOR_RGB2GRAY)
        else:
            gray = cassette_img

        # Look for circular region (sample well) using Hough Circle Detection
        sample_well_found = self._detect_sample_well(gray)

        # Look for rectangular region with markings (result window)
        result_window_found = self._detect_result_window(gray, cassette_img)

        logger.info(
            f"Components found - Sample Well: {sample_well_found}, "
            f"Result Window: {result_window_found}"
        )

        return sample_well_found, result_window_found

    def _detect_sample_well(self, gray: np.ndarray) -> bool:
        """
        Detect the circular sample well using circle detection.

        Returns:
            True if circle detected
        """
        # Hough Circle Detection for the sample well (circular indent)
        circles = cv2.HoughCircles(
            gray,
            cv2.HOUGH_GRADIENT,
            dp=1,
            minDist=30,
            param1=50,
            param2=30,
            minRadius=5,
            maxRadius=40
        )

        if circles is not None:
            logger.debug(f"Sample well (circles) detected: {circles.shape[1]} circles")
            return True

        logger.debug("Sample well (circle) not detected via Hough")

        # Fallback: Look for any circular or oval contour in the left portion
        # Sample well is typically on the left side of the cassette
        h, w = gray.shape[:2]
        left_region = gray[:, :w//2]

        contours, _ = cv2.findContours(left_region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 50:  # Too small
                continue

            # Check if contour is roughly circular (using circularity metric)
            perimeter = cv2.arcLength(contour, True)
            if perimeter < 5:
                continue

            circularity = 4 * np.pi * area / (perimeter ** 2)

            # Circles have circularity close to 1.0
            if circularity > 0.7:
                logger.debug(f"Sample well detected via contour: area={area:.0f}, circularity={circularity:.2f}")
                return True

        return False

    def _detect_result_window(self, gray: np.ndarray, color_img: np.ndarray) -> bool:
        """
        Detect the result window (rectangular area with C/T markings).

        Returns:
            True if result window detected
        """
        h, w = gray.shape[:2]

        # Try multiple approaches to detect result window

        # Approach 1: Look for edges/lines (result window is bordered)
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        if contours:
            for contour in contours:
                area = cv2.contourArea(contour)

                # Result window should have reasonable area (not too small, not huge)
                if area < 50 or area > (w * h * 0.5):
                    continue

                x_rect, y_rect, w_rect, h_rect = cv2.boundingRect(contour)

                # Result window should be elongated
                aspect = max(w_rect, h_rect) / (min(w_rect, h_rect) + 1e-6)
                if aspect < 1.1:  # More lenient
                    continue

                # Result window should be in center/right portion of cassette
                if x_rect < w * 0.15:
                    continue

                # Check if shape is roughly rectangular
                epsilon = 0.02 * cv2.arcLength(contour, True)
                approx = cv2.approxPolyDP(contour, epsilon, True)

                # Rectangles should have 4 corners
                if len(approx) >= 4:
                    logger.debug(
                        f"Result window detected (edges): {w_rect}x{h_rect} at ({x_rect},{y_rect}), "
                        f"aspect={aspect:.2f}"
                    )
                    return True

        # Approach 2: Look for lighter rectangular regions (inside the white cassette)
        # The result window area is typically slightly darker than the cassette edges
        binary_inv = cv2.bitwise_not(gray)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        binary_inv = cv2.morphologyEx(binary_inv, cv2.MORPH_OPEN, kernel)

        contours, _ = cv2.findContours(binary_inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)

            if area < 50 or area > (w * h * 0.5):
                continue

            x_rect, y_rect, w_rect, h_rect = cv2.boundingRect(contour)
            aspect = max(w_rect, h_rect) / (min(w_rect, h_rect) + 1e-6)

            if aspect < 1.1 or x_rect < w * 0.15:
                continue

            logger.debug(
                f"Result window detected (inversion): {w_rect}x{h_rect} at ({x_rect},{y_rect}), "
                f"aspect={aspect:.2f}"
            )
            return True

        # Approach 3: Check if there's any rectangular region in the center
        # that's different from the cassette edges
        center_region = gray[int(h*0.25):int(h*0.75), int(w*0.2):int(w*0.9)]

        if center_region.size > 100:
            # If there's some variation in the center (not all uniform),
            # assume result window is there
            if center_region.std() > 10:
                logger.debug("Result window detected (center variation)")
                return True

        logger.debug("Result window not detected")
        return False
