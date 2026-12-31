"""Artifact: strict-gate internals for the label-erased template."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.strict_gate import StrictGate  # noqa: E402


class E:
    status = "extracted"
    aspect = 3.0
    angle = 0.0
    flipped = False


rgb = np.asarray(Image.open(ROOT / "app" / "assets" / "cassette_lh.png")
                 .convert("RGB")).copy()
rgb[:, int(rgb.shape[1] * 0.05):int(rgb.shape[1] * 0.30)] = 235
r = StrictGate().validate(rgb, E(), "LH")
lines = [f"codes={[f['code'] for f in r.failures]}"]
for k in ("boundary", "letter_runs", "right_label_ink", "label_ink",
          "label_centres", "label_type_detected", "type_verified"):
    lines.append(f"{k}={r.info.get(k)}")
out = ROOT / "tests" / "test_reports" / "erased_debug.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
