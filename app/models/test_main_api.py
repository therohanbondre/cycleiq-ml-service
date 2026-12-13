"""Focused handler tests; these call FastAPI handlers directly without an HTTP client."""

import asyncio
from io import BytesIO
from pathlib import Path
import unittest

from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app import main
from app.models.color_detector import ColorDetector


class AnalysisApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_detector = main.color_detector
        main.color_detector = ColorDetector()
        cls.fixtures = Path(__file__).resolve().parents[4] / "Test Strips"

    @classmethod
    def tearDownClass(cls):
        main.color_detector = cls.original_detector

    def _upload(self, filename, data, content_type="image/jpeg"):
        return UploadFile(
            filename=filename,
            file=BytesIO(data),
            headers=Headers({"content-type": content_type}),
        )

    def test_analyze_uses_selected_hormone_and_current_response_schema(self):
        image = (self.fixtures / "LH30lvl.jpeg").read_bytes()
        result = asyncio.run(
            main.analyze_test_strip(self._upload("lh.jpg", image), " lh ")
        )

        self.assertEqual(result.test_result, "VALID")
        self.assertAlmostEqual(result.hormone_level, 26.2, places=1)
        self.assertEqual(result.image_quality_flag, "GOOD")

    def test_batch_analyze_uses_fsh_mode_and_current_result_keys(self):
        image = (self.fixtures / "FSH1875level.jpeg").read_bytes()
        result = asyncio.run(
            main.batch_analyze([self._upload("fsh.jpg", image)], "FSH")
        )

        item = result["results"][0]
        self.assertEqual(item["status"], "COMPLETED")
        self.assertAlmostEqual(item["data"]["hormone_level"], 25.7, places=1)
        self.assertNotIn("lh_level", item["data"])

    def test_invalid_upload_and_hormone_values_are_rejected(self):
        with self.assertRaises(HTTPException) as bad_media:
            asyncio.run(
                main.analyze_test_strip(
                    self._upload("not-image.txt", b"bad", "text/plain"), "LH"
                )
            )
        self.assertEqual(bad_media.exception.status_code, 400)

        with self.assertRaises(HTTPException) as empty_upload:
            asyncio.run(
                main.analyze_test_strip(self._upload("empty.jpg", b""), "LH")
            )
        self.assertEqual(empty_upload.exception.status_code, 400)

        with self.assertRaises(HTTPException) as bad_hormone:
            image = (self.fixtures / "LH30lvl.jpeg").read_bytes()
            asyncio.run(main.analyze_test_strip(self._upload("lh.jpg", image), "other"))
        self.assertEqual(bad_hormone.exception.status_code, 400)

    def test_upload_size_limit_is_enforced(self):
        oversized = b"x" * (main.MAX_UPLOAD_BYTES + 1)
        with self.assertRaises(HTTPException) as error:
            asyncio.run(
                main.analyze_test_strip(self._upload("large.jpg", oversized), "LH")
            )
        self.assertEqual(error.exception.status_code, 413)


if __name__ == "__main__":
    unittest.main()
