"""Measures the printed right-label ink extent on every lab reference strip.

Used once to calibrate StrictGate type-verification thresholds from real LH vs
FSH cassette crops. Prints per-strip extraction status and extent, then the
separated LH/FSH extent distributions.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from app.models.cassette_extractor import extract_cassette  # noqa: E402
from app.models.strict_gate import StrictGate  # noqa: E402

STRIPS = Path(r"C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser"
              r"\Project Test Strip Analyser\Test Strips")


def main() -> None:
    gate = StrictGate()
    lh, fsh = [], []
    for p in sorted(STRIPS.iterdir()):
        if p.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        img = np.asarray(ImageOps.exif_transpose(Image.open(io.BytesIO(p.read_bytes()))).convert("RGB"))
        ext = extract_cassette(img)
        crop = ext.image_rgb
        gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
        extent = gate._right_label_extent(gray, crop.shape[0], crop.shape[1])
        label = "FSH" if p.name.upper().startswith("FSH") else "LH"
        print(f"{p.name:26s} {label:3s} {ext.status:10s} extent={extent:.3f} "
              f"aspect={ext.aspect}")
        if ext.status == "extracted":
            (fsh if label == "FSH" else lh).append(extent)
    print("LH extracted extents: ", [round(v, 3) for v in lh])
    print("FSH extracted extents:", [round(v, 3) for v in fsh])


if __name__ == "__main__":
    main()
