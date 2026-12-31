"""Generate committed printed-type reference patches.

Uses the SAME StrictGate normalization + label-patch pipeline that production
runs, so reference patches and live patches live in one coordinate space.
Sources per class combine multiple genuine PathyaHealth photographs (varied
concentration levels/lighting) with the artwork template.

Outputs 48x108 grayscale PNGs under app/assets/type_refs/ named
<LH|FSH>_<source>.png.

Run from ml-service root: python gen_type_refs.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from app.models.strict_gate import StrictGate  # noqa: E402

GEN = (ROOT.parents[1] / "Project Test Strip Analyser"
       / "Project Test Strip Analyser" / "Test Strips")
TPL = ROOT / "app" / "assets"
OUT = TPL / "type_refs"

SOURCES = {
    "LH": [
        ("LH30lvl.jpeg", GEN / "LH30lvl.jpeg"),
        ("LH60lvl.jpeg", GEN / "LH60lvl.jpeg"),
        ("template.png", TPL / "cassette_lh.png"),
    ],
    "FSH": [
        ("FSH1875level.jpeg", GEN / "FSH1875level.jpeg"),
        ("FSH30lvl.jpeg", GEN / "FSH30lvl.jpeg"),
        ("template.png", TPL / "cassette_fsh.png"),
    ],
}


def main() -> int:
    gate = StrictGate()
    OUT.mkdir(parents=True, exist_ok=True)
    wrote = []
    for cls, items in SOURCES.items():
        for stem, path in items:
            if not path.exists():
                print(f"skip missing: {path}")
                continue
            rgb = np.asarray(Image.open(path).convert("RGB"))
            norm, dbg = gate._normalize_cassette(rgb)
            patch = gate._label_patch_norm(norm)
            out = OUT / f"{cls}_{stem}.png"
            Image.fromarray(patch).save(out)
            wrote.append(out.name)
            print(f"wrote {out.name}  boundary={dbg}")
    print(f"\npatches: {len(wrote)} -> {OUT}")
    return 0 if wrote else 1


if __name__ == "__main__":
    raise SystemExit(main())
