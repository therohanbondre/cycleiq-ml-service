"""
Unit tests for CassetteValidator module
Tests with valid and invalid cassette images
"""

import numpy as np
import cv2
import unittest
from app.models.cassette_validator import CassetteValidator

def create_valid_cassette_vertical():
    """
    Create a valid test cassette image - VERTICAL orientation
    Contains: sample well (top), result window (middle), red control line
    """
    height, width = 600, 300
    img = np.ones((height, width, 3), dtype=np.uint8) * 180  # Gray/beige background (like fabric)

    # White cassette body
    cassette_y, cassette_x = 50, 40
    cassette_h, cassette_w = 500, 220
    img[cassette_y:cassette_y+cassette_h, cassette_x:cassette_x+cassette_w] = 250

    # Sample well (top - circular)
    well_y, well_x = cassette_y + 50, cassette_x + 60
    cv2.circle(img, (well_x, well_y), 20, (200, 200, 200), -1)
    cv2.circle(img, (well_x, well_y), 20, (220, 220, 220), 2)

    # Result window (rectangular - center area)
    window_y = cassette_y + 120
    window_x = cassette_x + 40
    window_h, window_w = 120, 140
    img[window_y:window_y+window_h, window_x:window_x+window_w] = 240
    cv2.rectangle(img, (window_x, window_y), (window_x+window_w, window_y+window_h), (200, 200, 200), 2)

    # Control line (red) - vertical line in result window
    cv2.line(img, (window_x + 40, window_y + 20), (window_x + 40, window_y + 100), (60, 0, 150), 5)

    # Labels
    cv2.putText(img, 'LH', (cassette_x + 160, cassette_y + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)

    return img


def create_valid_cassette_horizontal():
    """
    Create a valid test cassette image - HORIZONTAL orientation
    Contains: sample well (left), result window (center), red control line
    """
    height, width = 300, 600
    img = np.ones((height, width, 3), dtype=np.uint8) * 180  # Gray/beige background

    # White cassette body
    cassette_y, cassette_x = 40, 50
    cassette_h, cassette_w = 220, 500
    img[cassette_y:cassette_y+cassette_h, cassette_x:cassette_x+cassette_w] = 250

    # Sample well (left - circular)
    well_y, well_x = cassette_y + 110, cassette_x + 60
    cv2.circle(img, (well_x, well_y), 20, (200, 200, 200), -1)
    cv2.circle(img, (well_x, well_y), 20, (220, 220, 220), 2)

    # Result window (rectangular - center area)
    window_x, window_y = cassette_x + 120, cassette_y + 40
    window_w, window_h = 140, 120
    img[window_y:window_y+window_h, window_x:window_x+window_w] = 240
    cv2.rectangle(img, (window_x, window_y), (window_x+window_w, window_y+window_h), (200, 200, 200), 2)

    # Control line (red) - vertical line in result window
    cv2.line(img, (window_x + 40, window_y + 20), (window_x + 40, window_y + 100), (60, 0, 150), 5)

    # Labels
    cv2.putText(img, 'LH', (cassette_x + 400, cassette_y + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)

    return img


def create_invalid_cassette_sample_well_only_cropped():
    """
    Create INVALID test cassette image - CROPPED
    Only shows sample well, result window is cropped out
    This simulates a photo where only the top part is captured
    """
    height, width = 300, 300
    img = np.ones((height, width, 3), dtype=np.uint8) * 180

    # Cassette body (partial - only top half visible)
    cassette_y, cassette_x = 20, 40
    cassette_h, cassette_w = 200, 220
    img[cassette_y:cassette_y+cassette_h, cassette_x:cassette_x+cassette_w] = 250

    # Sample well (visible)
    well_y, well_x = cassette_y + 50, cassette_x + 60
    cv2.circle(img, (well_x, well_y), 20, (200, 200, 200), -1)

    # Result window - NOT VISIBLE (would be below the crop)
    # This is the key issue: result window is completely missing

    return img


def create_invalid_cassette_sample_well_only_no_window():
    """
    Create INVALID test cassette image - INCOMPLETE
    Only shows sample well area, result window not visible
    This simulates a closeup photo of just the well
    """
    height, width = 250, 250
    img = np.ones((height, width, 3), dtype=np.uint8) * 180

    # Cassette body (partial)
    cassette_y, cassette_x = 30, 40
    cassette_h, cassette_w = 180, 180
    img[cassette_y:cassette_y+cassette_h, cassette_x:cassette_x+cassette_w] = 250

    # Sample well only
    well_y, well_x = cassette_y + 40, cassette_x + 90
    cv2.circle(img, (well_x, well_y), 25, (200, 200, 200), -1)
    cv2.circle(img, (well_x, well_y), 25, (220, 220, 220), 2)

    # NO result window visible - that's why it's invalid

    return img


class CassetteValidatorTests(unittest.TestCase):
    """Synthetic validator tests; these do not represent real-world validation."""

    def setUp(self):
        self.validator = CassetteValidator()

    def test_valid_vertical_cassette_with_control_line(self):
        valid, _ = self.validator.validate_image(create_valid_cassette_vertical())
        self.assertTrue(valid)

    def test_valid_horizontal_cassette_with_control_line(self):
        valid, _ = self.validator.validate_image(create_valid_cassette_horizontal())
        self.assertTrue(valid)

    def test_cropped_sample_well_without_control_line_is_rejected(self):
        valid, _ = self.validator.validate_image(create_invalid_cassette_sample_well_only_cropped())
        self.assertFalse(valid)

    def test_sample_well_without_result_window_or_control_line_is_rejected(self):
        valid, _ = self.validator.validate_image(create_invalid_cassette_sample_well_only_no_window())
        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
