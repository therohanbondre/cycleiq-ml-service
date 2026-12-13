"""
Cassette extraction - STEP 0 of ColorDetector.analyze_image().
Developed and validated in "Strip Testbench" (see Strip Testbench/NOTES.md).

Goal: turn any photo of a CycleIQ cassette into the same picture a user
would get if they had aligned the cassette perfectly inside the yellow
camera rectangle: cassette upright, filling the frame, background removed.
The unchanged production model is then run on that picture.

Design rules (see NOTES.md for the full rationale):
  1. Never make an already well-aligned photo worse -> "passthrough" when the
     cassette already fills the frame (result is byte-identical to today).
  2. Only accept an extraction that looks like our cassette (shape checks).
     Anything doubtful -> fall back to the original photo (today's behaviour).
  3. No machine-learning model, only deterministic image processing, so every
     decision can be explained and reproduced.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

# Physical cassette is ~3.4-3.6x taller than wide (measured on clean extractions).
ASPECT_MIN, ASPECT_MAX = 2.9, 4.2
# Contour must fill its rotated bounding box (rounded corners cost ~3-5%).
MIN_RECTANGULARITY = 0.85
# Cassette must be a meaningful part of the photo.
MIN_AREA_FRACTION = 0.03
# If the detected cassette already covers this much of the frame, the photo is
# already aligned: leave it untouched.
PASSTHROUGH_AREA_FRACTION = 0.80
# Work resolution for detection (full-res pixels are used for the final crop).
WORK_MAX_DIM = 800


@dataclass
class ExtractionResult:
    image_rgb: np.ndarray          # image to hand to the production model
    status: str                    # "extracted" | "passthrough" | "fallback"
    reason: str
    box_points: np.ndarray | None = None   # 4 corner points in original pixels
    angle: float = 0.0
    flipped: bool = False
    aspect: float | None = None
    rectangularity: float | None = None
    area_fraction: float | None = None
    debug: dict = field(default_factory=dict)


def _whiteness(rgb: np.ndarray) -> np.ndarray:
    """High for bright, colourless pixels (white plastic); low for coloured or dark background."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    L = lab[..., 0]
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    return L - 2.0 * chroma


def _candidates(white: np.ndarray):
    """Yield (score, contour, rect, stats) for cassette-like blobs over a sweep of thresholds.

    A single threshold fails on light backgrounds (marble, beige stone), where the
    background merges with the cassette. Sweeping from permissive to strict lets the
    cassette separate from the background at some level; the shape checks pick it.
    """
    h, w = white.shape
    img_area = float(h * w)
    k = max(3, int(round(min(h, w) * 0.01)) | 1)
    kernel = np.ones((k, k), np.uint8)
    # v2: a second, larger opening breaks thin bridges (glare specks, speckled stone)
    # that glue the cassette to the background (testbench #04). Both variants are
    # tried; the shape checks below decide which blob is the cassette.
    big_kernel = np.ones((3 * k, 3 * k), np.uint8)
    for pct in range(40, 96, 5):
        t = np.percentile(white, pct)
        base = (white > t).astype(np.uint8) * 255
        base = cv2.morphologyEx(base, cv2.MORPH_CLOSE, kernel)
        masks = [cv2.morphologyEx(base, cv2.MORPH_OPEN, kernel),
                 cv2.morphologyEx(base, cv2.MORPH_OPEN, big_kernel)]
        contours = []
        for mask in masks:
            contours += cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        for c in contours:
            area = cv2.contourArea(c)
            if area < MIN_AREA_FRACTION * img_area:
                continue
            rect = cv2.minAreaRect(c)
            rw, rh = rect[1]
            if rw < 1 or rh < 1:
                continue
            aspect = max(rw, rh) / min(rw, rh)
            rectangularity = area / (rw * rh)
            if not (ASPECT_MIN <= aspect <= ASPECT_MAX) or rectangularity < MIN_RECTANGULARITY:
                continue
            area_frac = (rw * rh) / img_area
            # v3: prefer the LARGEST cassette-shaped region. The result window inside the
            # cassette is also a long white rectangle; ranking by rectangularity could pick
            # it instead of the whole cassette. The cassette always contains the window, so
            # "largest valid shape" can never choose the window over the cassette.
            score = area_frac
            yield score, c, rect, dict(pct=pct, aspect=aspect, rectangularity=rectangularity, area_fraction=area_frac)


def _upright_crop(rgb: np.ndarray, rect) -> tuple[np.ndarray, float]:
    """Rotate so the long side is vertical and cut out exactly the rectangle."""
    (cx, cy), (rw, rh), ang = rect
    if rw > rh:                      # make the long axis vertical
        rw, rh = rh, rw
        ang += 90.0
    m = cv2.getRotationMatrix2D((cx, cy), ang, 1.0)
    rotated = cv2.warpAffine(rgb, m, (rgb.shape[1], rgb.shape[0]),
                             flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    crop = cv2.getRectSubPix(rotated, (int(round(rw)), int(round(rh))), (cx, cy))
    return crop, ang


def _ink_profiles(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-row ink measures in the central column band (30%-70% of width).

    Returns
      share    - fraction of the row that is clearly redder than the cassette paper.
                 Used for "is there a line here?" (orientation + control-line gate).
      strength - redness x darkness summed over the row. Used to LOCATE the control line:
                 the line is both redder and darker than paper, while a pink-stained
                 window (e.g. LH80lvl) is red but not much darker.

    History (why this is not simpler):
      v1 "R - avg(G,B)"      counted warm brown shadows -> flipped #03/#06 upside down.
      v2 strict HSV hue/sat  missed the dull maroon C line on "FSH"-printed cassettes ->
                             safety gate rejected correct crops (robustness test).
      v5 (this) Lab a* measured RELATIVE to the paper's own tint (median of the band),
                             so a warm cast or shadow shifts the reference too.
    """
    h, w = rgb.shape[:2]
    band = rgb[:, int(w * 0.30):int(w * 0.70)]
    lab = cv2.cvtColor(band, cv2.COLOR_RGB2LAB).astype(np.float32)
    L, a = lab[..., 0], lab[..., 1] - 128.0
    a_ex = a - np.median(a)
    dark = np.clip(np.median(L) - L, 0, None)
    share = (a_ex > 6).mean(axis=1)
    strength = (np.clip(a_ex, 0, None) * dark).sum(axis=1)
    return share.astype(np.float64), strength.astype(np.float64)


def _needs_flip(crop: np.ndarray) -> tuple[bool, dict]:
    """Decide 0 vs 180 degrees.

    On an upright cassette the printed bars (~15-25% from top) and the
    control line (~36-45% from top) are both in the TOP half; the sample
    well "S" (no red ink) is at the bottom. So red ink concentrated in the
    bottom half means the cassette is upside down.
    """
    # v6: use redness x darkness ("strength"), not the share of reddish pixels.
    # On "FSH"-printed cassettes the printed bars are brown; the share-based cue was
    # too weak and left upside-down cassettes upside down (robustness test). Black
    # handwriting (e.g. "18.75 mIU/ml") is dark but not red, so it adds nothing here.
    prof = _ink_profiles(crop)[1]
    n = len(prof)
    top = prof[int(n * 0.08):int(n * 0.48)].sum()
    bottom = prof[int(n * 0.52):int(n * 0.92)].sum()
    return bool(bottom > 1.5 * top and bottom > 0), dict(red_top=float(top), red_bottom=float(bottom))


# Where the control (C) line sits, as a fraction of cassette height, on perfectly
# aligned photos (measured on testbench #01, #17-#20: 0.38-0.41) and on extracted
# cassettes (#03, #05-#13: 0.38-0.41). The band is widened for tolerance.
C_LINE_MIN, C_LINE_MAX = 0.33, 0.47
# A row counts as a line if at least this share of the centre band is redder than paper.
# Measured C-line share: 0.40-0.57 on all photos; paper rows ~0.0-0.05.
C_LINE_MIN_INK_SHARE = 0.20


def _control_line_ok(crop: np.ndarray) -> tuple[bool, dict]:
    """Safety gate: after extraction the control line must be where the production
    model expects it. The control line is present on every valid test, so if it is not
    found there, the crop is wrong (or the test is invalid) and we must not use it."""
    share, strength = _ink_profiles(crop)
    n = len(share)
    lo, hi = int(n * C_LINE_MIN), int(n * C_LINE_MAX)
    zone_share, zone_strength = share[lo:hi], strength[lo:hi]
    peak = float(zone_share.max()) if len(zone_share) else 0.0
    ok = peak >= C_LINE_MIN_INK_SHARE
    # locate with a small smoothing so a 2-3 px thick line gives one clear maximum
    k = max(3, n // 130)
    sm = np.convolve(zone_strength, np.ones(k) / k, mode="same") if len(zone_strength) else zone_strength
    y = int(np.argmax(sm)) + lo if len(sm) else -1
    return ok, dict(c_line_ink=round(peak, 3), c_line_needed=C_LINE_MIN_INK_SHARE,
                    c_line_pos=round(y / n, 3) if n else None)


# Target control-line position = mean over perfectly aligned photos
# (#01/#02/#18 0.400, #17 0.402, #20 0.407, #19 0.382).
C_LINE_TARGET = 0.40
# Never move the crop by more than this share of the cassette height; a larger
# correction would mean the outline itself is wrong.
MAX_ANCHOR_SHIFT = 0.05


def _anchor_on_control_line(rgb, rect_full, flipped, crop, c_pos):
    """Re-cut the cassette so the control line lands at C_LINE_TARGET.
    Returns (new_crop, applied_shift_as_fraction_of_height)."""
    shift = C_LINE_TARGET - c_pos                     # >0: line is too high, move content down
    if abs(shift) < 0.003:
        return crop, 0.0
    shift = float(np.clip(shift, -MAX_ANCHOR_SHIFT, MAX_ANCHOR_SHIFT))
    (cx, cy), (rw, rh), ang = rect_full
    if rw > rh:
        rw, rh = rh, rw
        ang += 90.0
    # Move the crop centre along the cassette's long axis (in original pixels).
    # In upright crop coordinates "content down" == centre moves up by shift*height.
    d = -shift * rh if not flipped else shift * rh
    theta = np.deg2rad(ang)
    # Unit vector of the crop's vertical axis expressed in original image coordinates.
    ux, uy = -np.sin(theta), np.cos(theta)
    new_rect = ((cx + d * ux, cy + d * uy), (rw, rh), ang)
    new_crop, _ = _upright_crop(rgb, new_rect)
    if flipped:
        new_crop = cv2.rotate(new_crop, cv2.ROTATE_180)
    return new_crop, round(shift, 4)


def extract_cassette(rgb: np.ndarray) -> ExtractionResult:
    h0, w0 = rgb.shape[:2]
    scale = min(1.0, WORK_MAX_DIM / max(h0, w0))
    work = cv2.resize(rgb, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    white = _whiteness(work)

    cands = list(_candidates(white))
    if not cands:
        return ExtractionResult(rgb, "fallback", "no cassette-shaped white region found")

    # v4: two-step choice.
    #  (a) WHICH object: the largest cassette-shaped region (never the inner window).
    #  (b) WHICH outline of that object: the same cassette appears at several thresholds,
    #      sometimes with a sliver of shadow/background attached (bigger, less rectangular).
    #      Take the most rectangular outline whose centre lies inside the chosen object and
    #      whose size is within 75-105% of it. Measured effect: #10/#13 C-line position
    #      0.429/0.406 -> see NOTES.md.
    largest = max(cands, key=lambda c: c[0])
    big_box = cv2.boxPoints(largest[2]).astype(np.float32)
    same_object = [c for c in cands
                   if cv2.pointPolygonTest(big_box, c[2][0], False) >= 0
                   and 0.75 <= c[3]["area_fraction"] / largest[3]["area_fraction"] <= 1.05]
    _, contour, rect, stats = max(same_object, key=lambda c: c[3]["rectangularity"])
    if stats["area_fraction"] >= PASSTHROUGH_AREA_FRACTION:
        return ExtractionResult(rgb, "passthrough", "cassette already fills the frame",
                                aspect=stats["aspect"], rectangularity=stats["rectangularity"],
                                area_fraction=stats["area_fraction"], debug=stats)

    # Map the rectangle back to full resolution and crop from the original pixels.
    (cx, cy), (rw, rh), ang = rect
    rect_full = ((cx / scale, cy / scale), (rw / scale, rh / scale), ang)
    crop, used_angle = _upright_crop(rgb, rect_full)
    flip, flip_dbg = _needs_flip(crop)
    if flip:
        crop = cv2.rotate(crop, cv2.ROTATE_180)
    box = cv2.boxPoints(rect_full)
    c_ok, c_dbg = _control_line_ok(crop)
    if not c_ok:
        return ExtractionResult(rgb, "fallback", "extracted crop failed control-line check",
                                box_points=box, aspect=stats["aspect"], rectangularity=stats["rectangularity"],
                                area_fraction=stats["area_fraction"], debug={**stats, **flip_dbg, **c_dbg})
    # v4: control-line anchoring. The production model reads R and T at fixed distances
    # below where it expects C. Moving the crop so the real C line sits at the position
    # seen on perfectly aligned photos removes the residual error of the outline fit.
    crop, shift = _anchor_on_control_line(rgb, rect_full, flip, crop, c_dbg["c_line_pos"])
    c_dbg["anchor_shift_frac"] = shift
    return ExtractionResult(crop, "extracted", "cassette found and straightened",
                            box_points=box, angle=used_angle, flipped=flip,
                            aspect=stats["aspect"], rectangularity=stats["rectangularity"],
                            area_fraction=stats["area_fraction"], debug={**stats, **flip_dbg, **c_dbg})
