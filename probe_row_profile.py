"""Row-score profile dump for the two unresolved genuine FSH captures."""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.strict_gate import StrictGate, TH  # noqa: E402

G = (ROOT.parents[1] / "Project Test Strip Analyser"
     / "Project Test Strip Analyser" / "Test Strips")
g = StrictGate()
lines = []
for tag, name in (("FSH1875", "FSH1875level.jpeg"),
                  ("FSH375", "FSH375level.jpeg")):
    rgb = np.asarray(Image.open(G / name).convert("RGB"))
    norm, _ = g._normalize_cassette(rgb)
    ng = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
    x1 = int(g.NORM_W * g.LEFT_COLS[0])
    x2 = int(g.NORM_W * g.LEFT_COLS[1])
    col = ng[:, x1:x2]
    paper = float(np.median(col))
    ink = col < paper * 0.86
    row_score = np.zeros(g.NORM_H)
    for s0 in range(0, ink.shape[1] - 7, 8):
        np.maximum(row_score, ink[:, s0:s0 + 8].mean(axis=1), out=row_score)
    lo = int(g.NORM_H * TH["LETTER_ROW_WINDOW"][0])
    hi = int(g.NORM_H * TH["LETTER_ROW_WINDOW"][1])
    seg = row_score[lo:hi]
    thr = max(0.25, float(seg.max()) * 0.30)
    lines.append(f"== {tag} band {lo}-{hi} thr={thr:.3f} "
                 f"above_thr={(seg >= thr).sum()} max={seg.max():.3f}")
    above = seg >= thr
    runs = []
    st = None
    for i, v in enumerate(above):
        if v and st is None:
            st = i
        if not v and st is not None:
            runs.append((st, i))
            st = None
    if st is not None:
        runs.append((st, len(above)))
    lines.append(f"  above-thr runs (band-relative): {runs}")
    for i in range(0, len(seg), 2):
        if seg[i] > 0.10:
            lines.append(f"  row {lo+i} frac={(lo+i)/g.NORM_H:.3f} "
                          f"score={seg[i]:.3f}")
out = ROOT / "tests" / "test_reports" / "row_profile.txt"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines[:10]))
print(f"written: {out}")
