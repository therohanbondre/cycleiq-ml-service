"""Probe: assay-line geometry signature per genuine cassette."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.models.color_detector import ColorDetector

G = (Path(__file__).resolve().parents[2]
     / "Project Test Strip Analyser" / "Project Test Strip Analyser" / "Test Strips")
SETS = {
    "LH": ["LH30lvl.jpeg", "LH60lvl.jpeg", "LH80lvl.jpeg", "LHNegativeLvl.jpeg"],
    "FSH": ["FSH1875level.jpeg", "FSH30lvl.jpeg", "FSH60lvl.jpeg", "FSH375level.jpeg"],
}
det = ColorDetector()
for ht, names in SETS.items():
    print("==", ht)
    for n in names:
        p = G / n
        if not p.exists():
            print(" ", n, "MISSING")
            continue
        r = det.analyze_image(p.read_bytes(), hormone_type=ht)
        d = r.get("debug") or {}
        lp = d.get("line_positions") or {}
        rd = d.get("relative_darkness")
        rd_s = "None" if rd is None else f"{rd:.3f}"
        print(f"  {n:20} result={r['test_result']:7} "
              f"lvl={r['hormone_level']} RD={rd_s} pos={json.dumps(lp)}")
