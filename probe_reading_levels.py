"""Post-hard-gate reading probe: levels, type_verified, calc-invocation counts."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.color_detector import ColorDetector  # noqa: E402

G = (ROOT.parents[1] / "Project Test Strip Analyser"
     / "Project Test Strip Analyser" / "Test Strips")
TPL = ROOT / "app" / "assets"

CASES = [
    ("LH30/LH", G / "LH30lvl.jpeg", "LH"),
    ("LH60/LH", G / "LH60lvl.jpeg", "LH"),
    ("LH80/LH", G / "LH80lvl.jpeg", "LH"),
    ("LHNeg/LH", G / "LHNegativeLvl.jpeg", "LH"),
    ("FSH30/FSH", G / "FSH30lvl.jpeg", "FSH"),
    ("FSH60/FSH", G / "FSH60lvl.jpeg", "FSH"),
    ("FSH1875/FSH", G / "FSH1875level.jpeg", "FSH"),
    ("FSH1875/LH-mode", G / "FSH1875level.jpeg", "LH"),
    ("LH30/FSH-mode", G / "LH30lvl.jpeg", "FSH"),
    ("tplLH/LH", TPL / "cassette_lh.png", "LH"),
    ("tplLH/FSH-mode", TPL / "cassette_lh.png", "FSH"),
]

det = ColorDetector()
orig = det._calculate_hormone_level_from_darkness
counts = {"n": 0}
det._calculate_hormone_level_from_darkness = (
    lambda *a, **k: (counts.__setitem__("n", counts["n"] + 1), orig(*a, **k))[1])

lines = []
for tag, p, ht in CASES:
    counts["n"] = 0
    r = det.analyze_image(p.read_bytes(), hormone_type=ht)
    lines.append(
        f"{tag:20} result={r['test_result']:7} level={r['hormone_level']} "
        f"type_verified={r.get('type_verified')} err={r.get('error_type')} "
        f"calc={counts['n']}")
out = ROOT / "tests" / "test_reports" / "reading_levels_probe.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print(f"written: {out}")
