"""Numeric probe: measure C/R/T label ink under old vs corrected fractions.

Replicates StrictGate label math exactly (paper median over the LEFT column,
ink mask = pixel < paper * LABEL_DARK_RATIO) and reports:
  * band-mean ink fraction (the current diluting algorithm), and
  * locate-then-measure narrow-window ink fraction (peak-window algorithm).
Run from ml-service root: python probe_labels.py
"""
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image
import io

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.models.cassette_extractor import extract_cassette  # noqa: E402

ROOT = Path(__file__).resolve().parent
TPL = ROOT / "app" / "assets"
GENUINE = (Path(__file__).resolve().parents[2]
           / "Project Test Strip Analyser" / "Project Test Strip Analyser"
           / "Test Strips")

OLD = {"C": 0.390, "R": 0.455, "T": 0.520}
NEW = {"C": 0.411, "R": 0.493, "T": 0.574}
FSH_NEW = {"C": 0.413, "R": 0.491, "T": 0.567}

LEFT_COL = (0.05, 0.30)
DARK_RATIO = 0.82
BAND_TOL_OLD = 0.07          # current ±7% band
BAND_TOL_NEW = 0.045         # proposed ±4.5% search band
WIN_FRAC = 0.04              # proposed measurement window (±2%)


def crop_from(path: Path):
    img = np.asarray(Image.open(path).convert("RGB"))
    ext = extract_cassette(img)
    if ext.status == "extracted":
        return ext.image_rgb, ext.status
    return img, ext.status


def label_stats(rgb, fracs, band_tol):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape[:2]
    x1, x2 = int(w * LEFT_COL[0]), int(w * LEFT_COL[1])
    col = gray[:, x1:x2]
    paper = float(np.median(col))
    ink = (col < paper * DARK_RATIO)
    row_ink = ink.mean(axis=1)
    win = max(3, int(h * WIN_FRAC))
    kernel = np.ones(win) / win
    smooth = np.convolve(row_ink, kernel, mode="valid")  # len h-win+1
    out = {}
    for name, frac in fracs.items():
        centre = int(h * frac)
        tol = int(h * band_tol)
        y1, y2 = max(0, centre - tol), min(h, centre + tol)
        # band-mean (current algorithm)
        band = ink[y1:y2]
        band_mean = float(band.mean()) if band.size else 0.0
        # locate-then-measure (proposed)
        s1, s2 = max(0, y1 - win), min(smooth.shape[0], y2)
        seg = smooth[s1:s2]
        if seg.size:
            k = int(np.argmax(seg))
            best = float(seg[k])
            peak_row = s1 + k + win // 2
        else:
            best, peak_row = 0.0, centre
        out[name] = (round(band_mean, 4), round(best, 4), peak_row,
                     round(peak_row / h, 3))
    return paper, out


def report(tag, rgb, status, fracs, is_fsh=False):
    table = FSH_NEW if is_fsh else NEW
    paper_old, old = label_stats(rgb, OLD, BAND_TOL_OLD)
    paper_new, new = label_stats(rgb, table, BAND_TOL_NEW)
    print(f"\n== {tag}  (extractor={status}, crop {rgb.shape[1]}x{rgb.shape[0]}, paper={paper_new:.0f})")
    print("   label | OLD band-mean | NEW band-mean | NEW peak-window | peak_row (%h)")
    for n in ("C", "R", "T"):
        om, _, _, _ = old[n]
        bm, pw, pr, pf = new[n]
        print(f"   {n}     | {om:12.3f} | {bm:12.3f} | {pw:14.3f} | {pr} ({pf})")


def main():
    cases = [
        ("template LH", TPL / "cassette_lh.png", False),
        ("template FSH", TPL / "cassette_fsh.png", True),
        ("genuine LH30lvl", GENUINE / "LH30lvl.jpeg", False),
        ("genuine LH60lvl", GENUINE / "LH60lvl.jpeg", False),
        ("genuine LH80lvl", GENUINE / "LH80lvl.jpeg", False),
        ("genuine LHNegative", GENUINE / "LHNegativeLvl.jpeg", False),
        ("genuine FSH1875", GENUINE / "FSH1875level.jpeg", True),
        ("genuine FSH30", GENUINE / "FSH30lvl.jpeg", True),
        ("genuine FSH60", GENUINE / "FSH60lvl.jpeg", True),
        ("genuine FSH75", GENUINE / "FSH75level.jpeg", True),
        ("genuine FSH375", GENUINE / "FSH375level.jpeg", True),
    ]
    for tag, path, is_fsh in cases:
        if not path.exists():
            print(f"\n== {tag}: MISSING ({path})")
            continue
        rgb, status = crop_from(path)
        report(tag, rgb, status, NEW, is_fsh)

    # Negative control: blank the label column on the genuine LH crop.
    rgb, status = crop_from(GENUINE / "LH30lvl.jpeg")
    blank = rgb.copy()
    h, w = blank.shape[:2]
    x1, x2 = int(w * LEFT_COL[0]), int(w * LEFT_COL[1])
    blank[:, x1:x2] = 235  # erase printed labels, keep paper tone
    paper, new = label_stats(blank, NEW, BAND_TOL_NEW)
    print(f"\n== NEGATIVE label-erased LH30 (paper={paper:.0f})")
    for n in ("C", "R", "T"):
        bm, pw, pr, pf = new[n]
        print(f"   {n}: band-mean={bm:.3f} peak-window={pw:.3f}")


if __name__ == "__main__":
    main()
