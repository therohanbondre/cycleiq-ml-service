"""Diagnostics artifact: blur values + left-column letter-band stats."""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.strict_gate import StrictGate  # noqa: E402

G = (ROOT.parents[1] / "Project Test Strip Analyser"
     / "Project Test Strip Analyser" / "Test Strips")
T = ROOT / "app" / "assets"


class E:
    status = "extracted"
    aspect = 3.4
    angle = 1.0
    flipped = False


g = StrictGate()
lines = []
for tag, p, ht in [
    ("FSH1875", G / "FSH1875level.jpeg", "FSH"),
    ("FSH375", G / "FSH375level.jpeg", "FSH"),
    ("FSH30", G / "FSH30lvl.jpeg", "FSH"),
    ("LHNeg", G / "LHNegativeLvl.jpeg", "LH"),
    ("tplLH", T / "cassette_lh.png", "LH"),
]:
    rgb = np.asarray(Image.open(p).convert("RGB"))
    norm, _ = g._normalize_cassette(rgb)
    ng = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
    r = g.validate(rgb, E(), ht)
    info = {k: r.info.get(k) for k in ("blur_whole", "blur_label",
                                       "blur_window", "right_label_ink")}
    lines.append(f"{tag} info={info} codes={[f['code'] for f in r.failures]}")
    x1 = int(g.NORM_W * g.LEFT_COLS[0])
    x2 = int(g.NORM_W * g.LEFT_COLS[1])
    col = ng[:, x1:x2]
    paper = float(np.median(col))
    dens = (col < paper * 0.86).mean(axis=1)
    lo = int(g.NORM_H * 0.34)
    hi = int(g.NORM_H * 0.62)
    seg = dens[lo:hi]
    lines.append(f"   seg max={seg.max():.3f} mean={seg.mean():.3f} "
                 f"rows>0.03={(seg > 0.03).sum()} paper={paper:.0f}")
    ink = col < paper * 0.86
    xs = ink.mean(axis=0)
    slabs = [round(float(xs[i:i + 8].mean()), 3)
             for i in range(0, xs.size, 8)]
    lines.append(f"   x-slab ink means={slabs}")
    # per-row best x-slab density (does any slab carry clean letters?)
    best_rows = ink[:, :]  # full
    per_row_any = ink.mean(axis=1)
    # slab-wise row densities in the letter band
    for s0 in range(0, xs.size - 7, 8):
        d = ink[:, s0:s0 + 8].mean(axis=1)[lo:hi]
        if d.max() > 0.15:
            lines.append(f"   slab[{s0}:{s0+8}] band max={d.max():.3f} "
                         f"rows>0.06={(d > 0.06).sum()}")

out = ROOT / "tests" / "test_reports" / "leftcol_debug.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print(f"written: {out}")
