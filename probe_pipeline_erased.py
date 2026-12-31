"""Artifact: full-detector internals for the label-erased template."""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.color_detector import ColorDetector  # noqa: E402
from app.models.cassette_extractor import extract_cassette  # noqa: E402

rgb = np.asarray(Image.open(ROOT / "app" / "assets" / "cassette_lh.png")
                 .convert("RGB")).copy()
rgb[:, int(rgb.shape[1] * 0.05):int(rgb.shape[1] * 0.30)] = 235
ok, buf = cv2.imencode(".png", rgb[:, :, ::-1])
data = buf.tobytes()

ext = extract_cassette(rgb)
lines = [f"extractor status={ext.status}"]

det = ColorDetector()
r = det.analyze_image(data, hormone_type="LH")
lines.append(f"result={r['test_result']} err={r.get('error_type')} "
             f"level={r.get('hormone_level')} tv={r.get('type_verified')}")
d = r.get("debug") or {}
sg = d.get("strict_gate") or {}
for k in ("boundary", "letter_runs", "right_label_ink", "label_ink",
          "label_centres", "label_type_detected", "type_verified",
          "left_labels"):
    lines.append(f"gate.{k}={sg.get(k)}")

out = ROOT / "tests" / "test_reports" / "pipeline_erased.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
