"""
CATEGORY K — Event-system backend contract tests.

Verifies that the backend failure taxonomy maps cleanly onto the frontend
event codes, and that the response payload carries the fields the event
system needs (failure_stage / rejection_reason / user_message) without ever
fabricating a hormone value.
"""
from pathlib import Path

import numpy as np
import pytest

from app.models.strict_gate import gate_failure_response, StrictGate, MSG
from app.models.color_detector import ColorDetector
from tests.conftest import encode_png

WEB = Path(__file__).resolve().parents[2] / "cycleiq-web"


# Frontend event code each backend error_type must surface.
EXPECTED_EVENT = {
    "IMAGE_QUALITY_FAILED":        "CAPTURE_VALIDATION_FAILED",
    "THREE_LINE_DETECTION_FAILED": "SIGNAL_MEASUREMENT_FAILED",
    "NO_CONTROL_LINE":             "REQUIRED_CONTROL_FAILED",
    "LINES_UNREADABLE":            "SIGNAL_MEASUREMENT_FAILED",
    "ANALYSIS_FAILED":             "INVALID_API_RESPONSE",
    "CALIBRATION_UNAVAILABLE":     "CALIBRATION_UNAVAILABLE",
}


class TestEventMapping:

    def test_K01_frontend_mapping_constant_matches_backend_taxonomy(self):
        events_js = (WEB / "events.js").read_text(encoding="utf-8")
        for error_type, event_code in EXPECTED_EVENT.items():
            assert f'"{error_type}"' in events_js, f"{error_type} missing from mapping"
            assert f'"{event_code}"' in events_js, f"{event_code} missing from defs"

    def test_K02_failure_payload_carries_event_fields(self):
        crop = np.full((400, 116, 3), 10, np.uint8)
        res = StrictGate().validate(crop, None)
        payload = gate_failure_response(res)
        for key in ("status", "valid", "hormone_level", "failure_stage",
                    "rejection_reason", "user_message", "all_failures"):
            assert key in payload

    def test_K03_failure_payload_never_carries_hormone(self):
        crop = np.full((400, 116, 3), 10, np.uint8)
        payload = gate_failure_response(StrictGate().validate(crop, None))
        assert payload["hormone_level"] is None
        assert payload["valid"] is False
        assert payload["status"] == "INVALID"

    def test_K04_failure_stage_values_are_pipeline_stages(self):
        crop = np.full((400, 116, 3), 10, np.uint8)
        payload = gate_failure_response(StrictGate().validate(crop, None))
        stages = {f["stage"] for f in payload["all_failures"]}
        pipeline = {"BACKEND_RECEIVED", "IMAGE_QUALITY_VALIDATED",
                    "TEST_TYPE_VALIDATED", "READING_WINDOW_EXTRACTED",
                    "SIGNAL_MEASURED", "ORIENTATION_VALIDATED",
                    "CASSETTE_DETECTED", "CALIBRATION_COMPLETED"}
        assert stages.issubset(pipeline)

    def test_K05_messages_are_user_actionable_nonempty(self):
        for code, msg in MSG.items():
            assert msg and msg.endswith(".")

    def test_K06_analyze_failure_keeps_schema_enums(self):
        det = ColorDetector()
        r = det.analyze_image(encode_png(np.full((400, 116, 3), 8, np.uint8)))
        assert r["test_result"] in ("VALID", "INVALID")
        assert r["analysis_status"] in ("COMPLETED", "FAILED", "PENDING")
        assert r["image_quality_flag"] in ("GOOD", "POOR", "UNCLEAR", "INVALID")

    def test_K07_analyze_success_emits_no_failure_fields(self):
        strips = Path(__file__).resolve().parents[3] / "Test Strips"
        p = strips / "LH30lvl.jpeg"
        if not p.exists():
            pytest.skip("LH reference image unavailable")
        r = ColorDetector().analyze_image(p.read_bytes(), "LH")
        if r["test_result"] == "VALID":
            assert r["error_type"] is None
            assert r["hormone_level"] is not None

    def test_K08_events_js_loaded_before_state_scripts(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        assert html.index("events.js") < html.index("scanner-state.js")
        assert html.index("events.js") < html.index("app.js")
