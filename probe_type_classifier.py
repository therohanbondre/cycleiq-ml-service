"""Measured probe: glare-safe cassette normalization + printed-type classifier.

Pipeline under evaluation (requirements 1-4, 10):
  1. whiteness-based candidate rectangles; glare blobs fail the cassette
     aspect/area/rectangularity filters, so they can never be selected;
  2. full-cassette perspective normalization (ordered box -> warp) to a fixed
     240x720 canvas before any printed-marking analysis;
  3. right-side label patch (rows 32-70%, cols 74-97%) resized to 48x108;
  4. per-class reference set = multiple genuine photographs + artwork
     template, classified by best-NCC margin;
  5. independent left-column C/R/T evidence: contiguous ink row runs with
     per-run peak-window ink and centre fractions (no band sharing).

Writes tests/test_reports/type_classifier_probe.txt.
Run: python probe_type_classifier.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.cassette_extractor import _whiteness  # noqa: E402

GEN = (Path(__file__).resolve().parents[2]
       / "Project Test Strip Analyser" / "Project Test Strip Analyser"
       / "Test Strips")
CHARTS = GEN / "Color Chart Calibration"
TPL = ROOT / "app" / "assets"

NORM_W, NORM_H = 240, 720
PATCH = (48, 108)
RIGHT_ROWS = (0.32, 0.70)
RIGHT_COLS = (0.74, 0.97)
LEFT_COLS = (0.04, 0.30)


def u8(a):
    return np.ascontiguousarray(a, dtype=np.uint8)


def order_box(pts):
    pts = np.array(pts, dtype=np.float32)
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmax(s)],
                     pts[np.argmin(d)], pts[np.argmax(d)]],
                    dtype=np.float32)  # tl, br, tr?, not used directly


def rect_from_mask(mask):
    cs, _ = cv2.findContours(u8(mask), cv2.RETR_EXTERNAL,
                             cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return None
    return cv2.minAreaRect(max(cs, key=cv2.contourArea))


def cassette_rect(rgb):
    """Glare-safe cassette rectangle from whiteness candidates."""
    h, w = rgb.shape[:2]
    W = _whiteness(rgb)
    frame_area = float(h * w)
    best = None
    for pct in range(20, 91, 5):
        t = np.percentile(W, pct)
        mask = (W > t).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE,
                                np.ones((7, 7), np.uint8))
        r = rect_from_mask(mask)
        if r is None:
            continue
        (cx, cy), (rw, rh), ang = r
        if rw < 1 or rh < 1:
            continue
        aspect = max(rw, rh) / min(rw, rh)
        area_frac = (rw * rh) / frame_area
        cs, _ = cv2.findContours(u8(mask), cv2.RETR_EXTERNAL,
                                 cv2.CHAIN_APPROX_SIMPLE)
        cont_area = max((cv2.contourArea(c) for c in cs), default=0.0)
        rectangularity = cont_area / (rw * rh)
        if not (2.6 <= aspect <= 4.4) or area_frac < 0.25 \
                or rectangularity < 0.70:
            continue  # glare specks, backgrounds, partial slivers
        if best is None or area_frac > best[0]:
            best = (area_frac, r, aspect, rectangularity, pct)
    if best is None:
        return None, {"rect": "full-frame-fallback"}
    _, r, aspect, rectangularity, pct = best
    return r, {"aspect": round(aspect, 2),
               "rectangularity": round(rectangularity, 2),
               "area_fraction": round(best[0], 3), "pct": pct}


def normalize(rgb):
    r, dbg = cassette_rect(rgb)
    if r is None:
        h, w = rgb.shape[:2]
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    else:
        box = cv2.boxPoints(r)
        s = box.sum(1)
        diff = np.diff(box, axis=1).ravel()
        tl, br = box[np.argmin(s)], box[np.argmax(s)]
        tr, bl = box[np.argmin(diff)], box[np.argmax(diff)]
        src = np.float32([tl, tr, br, bl])
    dst = np.float32([[0, 0], [NORM_W, 0], [NORM_W, NORM_H], [0, NORM_H]])
    M = cv2.getPerspectiveTransform(src, dst)
    norm = cv2.warpPerspective(rgb, M, (NORM_W, NORM_H),
                               flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_REPLICATE)
    return norm, dbg


def label_patch(norm):
    g = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
    y1, y2 = int(NORM_H * RIGHT_ROWS[0]), int(NORM_H * RIGHT_ROWS[1])
    x1, x2 = int(NORM_W * RIGHT_COLS[0]), int(NORM_W * RIGHT_COLS[1])
    return cv2.resize(u8(g[y1:y2, x1:x2]), PATCH, interpolation=cv2.INTER_AREA)


def ncc(a, b):
    av = a.astype(np.float64).ravel()
    bv = b.astype(np.float64).ravel()
    av -= av.mean()
    bv -= bv.mean()
    den = float(np.sqrt((av * av).sum() * (bv * bv).sum()))
    return float((av * bv).sum() / den) if den > 1e-6 else 0.0


def crt_runs(norm):
    """Independent left-column ink runs: count, centres, peak-window ink."""
    g = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
    x1, x2 = int(NORM_W * LEFT_COLS[0]), int(NORM_W * LEFT_COLS[1])
    col = g[:, x1:x2]
    paper = float(np.median(col))
    ink = col < paper * 0.82
    dens = ink.mean(axis=1)
    thr = max(0.04, float(dens.max()) * 0.25)
    on = dens >= thr
    runs, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        if not v and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(on)))
    # merge runs separated by <1% height (letter stroke splits)
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < int(NORM_H * 0.01):
            merged[-1] = (merged[-1][0], r[1])
        else:
            merged.append(list(r))
    out = []
    win = max(3, int(NORM_H * 0.03))
    for a, b in merged:
        seg = dens[a:b]
        centre = (a + b) / 2 / NORM_H
        peak = float(seg.max()) if seg.size else 0.0
        # window mean around the densest row inside the run
        k = int(np.argmax(seg)) + a
        lo, hi = max(0, k - win // 2), min(len(dens), k + win // 2 + 1)
        out.append((round(centre, 3), round(peak, 3),
                    round(float(dens[lo:hi].mean()), 3)))
    right_col = g[:, int(NORM_W * RIGHT_COLS[0]):int(NORM_W * RIGHT_COLS[1])]
    rp = float(np.median(right_col))
    r_ink = float((right_col < rp * 0.82).mean())
    return out, round(r_ink, 3)


def load_rgb(p):
    return np.asarray(Image.open(p).convert("RGB"))


REFS = {
    "LH": [GEN / "LH30lvl.jpeg", GEN / "LH60lvl.jpeg", TPL / "cassette_lh.png"],
    "FSH": [GEN / "FSH1875level.jpeg", GEN / "FSH30lvl.jpeg",
            TPL / "cassette_fsh.png"],
}
HOLDOUT = {
    "LH": ["LH80lvl.jpeg", "LHNegativeLvl.jpeg", "LH375Level.png",
           "LH_sheet_150.png", "LH_sheet_75.png", "LH_sheet_37.5.png",
           "LH_sheet_18.75.png", "LH_sheet_9.375.png", "LH_sheet_4.68.png"],
    "FSH": ["FSH60lvl.jpeg", "FSH75lvl.jpeg", "FSH375level.jpeg"],
}
OTHERS = [
    ("brand-chart-lh", CHARTS / "LH Calibration Levels.jpeg"),
    ("brand-chart-fsh", CHARTS / "FSH30and60.jpeg"),
    ("brand-sim", CHARTS / "FSH test simulation.jpeg"),
    ("tplLH", TPL / "cassette_lh.png"),
    ("tplFSH", TPL / "cassette_fsh.png"),
    ("tplLH-labels-erased", None),  # built inline
]


def main():
    ref_patches = {k: [label_patch(normalize(load_rgb(p))[0])
                       for p in ps] for k, ps in REFS.items()}

    def classify(path=None, rgb=None):
        norm, dbg = normalize(rgb if rgb is not None else load_rgb(path))
        patch = label_patch(norm)
        scores = {k: max(ncc(patch, rp) for rp in rps)
                  for k, rps in ref_patches.items()}
        diff = scores["LH"] - scores["FSH"]
        runs, r_ink = crt_runs(norm)
        return dbg, scores, diff, runs, r_ink

    lines = []

    def emit(s):
        print(s)
        lines.append(s)

    emit("== references (self-classification sanity) ==")
    for k, ps in REFS.items():
        for p in ps:
            dbg, sc, d, runs, r_ink = classify(p)
            emit(f"REF  {k:3} {p.name:24} rect={dbg} scores={sc} "
                 f"diff={d:+.3f} runs={len(runs)} rink={r_ink}")

    for k, names in HOLDOUT.items():
        emit(f"== holdout {k} ==")
        for n in names:
            p = GEN / n
            if not p.exists():
                emit(f"HOLD {k:3} {n:24} MISSING")
                continue
            dbg, sc, d, runs, r_ink = classify(p)
            emit(f"HOLD {k:3} {n:24} rect={dbg} scores={sc} diff={d:+.3f} "
                 f"runs={len(runs)} detail={runs} rink={r_ink}")

    emit("== others / negatives ==")
    for tag, p in OTHERS:
        if tag == "tplLH-labels-erased":
            rgb = load_rgb(TPL / "cassette_lh.png").copy()
            rgb[:, int(rgb.shape[1] * 0.05):int(rgb.shape[1] * 0.30)] = 235
            dbg, sc, d, runs, r_ink = classify(rgb=rgb)
        else:
            if not p.exists():
                emit(f"OTH  {tag:24} MISSING")
                continue
            dbg, sc, d, runs, r_ink = classify(p)
        emit(f"OTH  {tag:24} rect={dbg} scores={sc} diff={d:+.3f} "
             f"runs={len(runs)} detail={runs} rink={r_ink}")

    out = ROOT / "tests" / "test_reports" / "type_classifier_probe.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nwritten: {out}")


if __name__ == "__main__":
    main()
