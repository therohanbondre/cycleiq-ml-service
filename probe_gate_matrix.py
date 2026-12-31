"""Direct StrictGate matrix probe: codes, type verdicts, marking independence.

Writes tests/test_reports/gate_matrix_probe.txt.
Run: python probe_gate_matrix.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.strict_gate import StrictGate, MSG  # noqa: E402

GEN = (ROOT.parents[1] / "Project Test Strip Analyser"
       / "Project Test Strip Analyser" / "Test Strips")
CH = GEN / "Color Chart Calibration"
TPL = ROOT / "app" / "assets"


class Ext:
    def __init__(self, status="extracted", aspect=3.4, angle=1.0, flipped=False):
        self.status, self.aspect = status, aspect
        self.angle, self.flipped = angle, flipped


CASES = [
    ("tplLH/LH", TPL / "cassette_lh.png", "LH"),
    ("tplFSH/FSH", TPL / "cassette_fsh.png", "FSH"),
    ("tplLH/FSH-mode", TPL / "cassette_lh.png", "FSH"),
    ("tplFSH/LH-mode", TPL / "cassette_fsh.png", "LH"),
    ("LH30/LH", GEN / "LH30lvl.jpeg", "LH"),
    ("LH60/LH", GEN / "LH60lvl.jpeg", "LH"),
    ("LH80/LH", GEN / "LH80lvl.jpeg", "LH"),
    ("LHNeg/LH", GEN / "LHNegativeLvl.jpeg", "LH"),
    ("FSH1875/FSH", GEN / "FSH1875level.jpeg", "FSH"),
    ("FSH30/FSH", GEN / "FSH30lvl.jpeg", "FSH"),
    ("FSH60/FSH", GEN / "FSH60lvl.jpeg", "FSH"),
    ("FSH375/FSH", GEN / "FSH375level.jpeg", "FSH"),
    ("FSH1875/LH-mode", GEN / "FSH1875level.jpeg", "LH"),
    ("LH30/FSH-mode", GEN / "LH30lvl.jpeg", "FSH"),
    ("brand-chart-lh", CH / "LH Calibration Levels.jpeg", "LH"),
    ("brand-chart-fsh", CH / "FSH30and60.jpeg", "FSH"),
    ("brand-sim", CH / "FSH test simulation.jpeg", "LH"),
]


def main() -> int:
    g = StrictGate()
    lines = []

    def emit(s):
        print(s)
        lines.append(s)

    for tag, path, htype in CASES:
        if not path.exists():
            emit(f"{tag:22} MISSING {path}")
            continue
        rgb = np.asarray(Image.open(path).convert("RGB"))
        r = g.validate(rgb, Ext(), htype)
        codes = [f["code"] for f in r.failures]
        det = r.info.get("label_type_detected")
        tv = r.info.get("type_verified")
        centres = r.info.get("label_centres")
        runs = r.info.get("letter_runs")
        emit(f"{tag:22} ok={r.ok} codes={codes} detected={det} "
             f"type_verified={tv} centres={centres} runs={len(runs or [])} "
             f"boundary={r.info.get('boundary')}")
    tpl = np.asarray(Image.open(TPL / "cassette_lh.png").convert("RGB"))
    r = g.validate(tpl, Ext(), "LH")
    c = r.info.get("label_centres") or {}
    vals = [c.get(k) for k in ("C", "R", "T")]
    emit(f"independence: centres={vals} "
         f"distinct={len(set(vals)) == 3} "
         f"separations={[round(vals[i+1]-vals[i], 3) for i in range(2)]}")
    emit(f"MSG_UNSUPPORTED={MSG['UNSUPPORTED_BRAND']}")
    emit(f"MSG_UNKNOWN={MSG['UNKNOWN_TEST_TYPE']}")
    out = ROOT / "tests" / "test_reports" / "gate_matrix_probe.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
