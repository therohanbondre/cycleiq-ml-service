"""
Strict multi-stage validation gate — backend side.

Design rules (mirrors the frontend gate):
  * Capture / calculation is allowed only when EVERY mandatory condition passes
    (logical AND). There is no weighted score, so no passing condition can
    compensate for a failing one.
  * The gate runs BEFORE _calculate_hormone_level_from_darkness(). If the gate
    fails, the hormone-calculation function is never called and the response
    carries hormone_level = None plus a structured failure description.
  * The gate is independent of frontend validation flags — it re-validates the
    decoded pixels itself.

Orientation policy (Task 4):
  The cassette extractor may auto-rotate an upside-down cassette to keep the
  legacy reading algorithm working on distance photos. The strict gate treats
  that auto-rotation as evidence of INCORRECT PHYSICAL ORIENTATION and rejects
  the scan, because the scanner requires the cassette to be presented upright.

Assay-signal policy (Task 5):
  The CycleIQ assay requires a visible control (C) line for every valid run;
  the reference (R) line is read as the baseline; the test (T) line may be
  faint or absent at low concentrations, so a weak/absent T line is NOT a
  rejection reason on its own. This matches the existing production behaviour
  (NO_CONTROL_LINE is the only hard signal gate) and avoids inventing medical
  validity rules. Full assay-spec validation remains a documented limitation.

Threshold justification:
  Values below were chosen so that the two verified reference captures
  (LH30lvl.jpeg -> ~26.2 mIU/mL, FSH1875level.jpeg -> ~25.7 mIU/mL) pass every
  check while clearly degraded synthetic variants fail. They are provisional
  engineering thresholds, not clinically derived constants.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np

from app.models.cassette_extractor import _whiteness

# ── Thresholds (single source of truth for the backend gate) ────────────────
TH = {
    # Brightness (0-255 luminance of the cassette crop)
    "BRIGHTNESS_MIN": 45,        # reading window darker than this = shadow risk
    "BRIGHTNESS_MAX": 245,       # washed-out paper
    "MEAN_LUM_MIN": 30,          # matches existing quality gate lower bound
    "MEAN_LUM_MAX": 235,         # slightly tighter than 230 to allow crop stats
    "SATURATED_PCT_MAX": 0.10,   # >10% pure-white pixels = overexposure/flash
    # Glare / shadow inside the reading-window band
    "GLARE_PCT_MAX": 0.18,       # pixels > 248 in window
    "SHADOW_PCT_MAX": 0.25,      # pixels <  60 in window
    # Blur — variance of Laplacian per region
    "BLUR_WHOLE_MIN": 12,        # identical to existing quality-gate threshold
    "BLUR_LABEL_MIN": 3,         # label text is low-contrast; permissive floor
    "BLUR_WINDOW_MIN": 4,       # reading band must be sharper than labels
    # Orientation
    "MAX_TILT_DEG": 30.0,        # beyond this the cassette is effectively sideways
    "ASPECT_MIN": 2.9,           # cassette_extractor physical measurements
    "ASPECT_MAX": 4.2,
    # ── Printed-type classification (2026-11-08 hard gate) ────────────────
    # Boundary/normalization/patch constants mirror probe_type_classifier.py
    # measurements on the genuine PathyaHealth set and the artwork templates.
    "CASSETTE_ASPECT_MIN": 2.6,   # glare blobs / charts fail shape filters
    "CASSETTE_ASPECT_MAX": 4.4,
    "CASSETTE_AREA_MIN": 0.80,    # cassette must dominate the frame
    "CASSETTE_RECT_MIN": 0.85,
    "TYPE_WIN_MIN": 0.45,         # best reference NCC for a typed verdict
    "TYPE_DIFF_MIN": 0.20,         # LH-vs-FSH best-NCC margin
    "LETTER_ROW_WINDOW": (0.34, 0.62),  # C/R/T letters live in this band
    "LETTER_MIN_SEP_FRAC": 0.02,  # independent markings: min centre distance
    "LETTER_INK_FLOOR": 0.15,     # per-run peak-window ink floor
    "LETTER_PRIOR_TOL": 0.10,     # run centre may deviate this far from priors
    "RIGHT_INK_FLOOR": 0.02,      # printed LH/FSH label must carry ink

    # Left-side C/R/T label ink check (fractions of cassette height)
    # LOCATE-THEN-MEASURE policy (v2, 2026-11-08 root-cause fix):
    #   Old algorithm averaged ink over a ±7% band around fractions that were
    #   wrong (C .390 / R .455 / T .520). Band dilution pushed even the
    #   verified LH reference cassette to C=0.058 against a 0.10 floor,
    #   rejecting every real scan with LABELS_INVALID.
    #   New algorithm (a) uses measured fractions (templates LH: C .411 /
    #   R .493 / T .574; FSH: C .413 / R .491 / T .567 — synchronized with
    #   scanner-state.js CRT_LINE_FRAC_LH/FSH), (b) locates the densest ink
    #   window inside a ±6% search band, and (c) measures ink only inside a
    #   ±2% peak window. Measured peak-window ink: templates 0.17–0.29;
    #   genuine cassette print 0.10–0.29; erased/mirrored labels 0.00.
    "LABEL_BAND_TOL": 0.075,     # ±7.5% of height: label search band; covers
                                  # artwork print (.411/.493/.574) and the
                                  # measured genuine print placement
                                  # (C,R ≈ .44–.46, T ≈ .51) simultaneously
    "LABEL_WIN_FRAC": 0.04,       # ±2% of height: measurement window
    "LABEL_INK_MIN": 0.06,        # peak-window dark-pixel fraction floor;
                                  # genuine printed labels measure >=0.10,
                                  # absent labels measure 0.00
    "LABEL_DARK_RATIO": 0.82,   # pixel < 82% of local paper brightness = ink
}

# Expected label-centre fractions of cassette height, measured on the LH/FSH
# reference cassettes (app/assets/cassette_*.png). Kept in lock-step with the
# frontend tables CRT_LINE_FRAC_LH / CRT_LINE_FRAC_FSH in scanner-state.js.
LABEL_FRACS = {
    "LH":  {"C": 0.411, "R": 0.493, "T": 0.574},
    "FSH": {"C": 0.413, "R": 0.491, "T": 0.567},
}
# Label column occupies the left ~5-30% of cassette width; the LH/FSH printed
# label column occupies the right ~76-96% (mirrors validator.js LABEL_COL).
LEFT_COL = (0.05, 0.30)
RIGHT_COL = (0.76, 0.96)
# Printed-type label verification uses NCC against the reference cassette
# templates (app/assets/cassette_lh.png / cassette_fsh.png), mirroring the
# frontend validator's proven method. A measured ink-extent heuristic was
# evaluated and rejected: on the lab reference set the LH and FSH extent
# distributions overlap (see tests/test_reports/label_extent_probe.txt), so
# extent alone cannot classify safely. NCC margins below
# TYPE_NCC_MARGIN leave the type unverified (recorded, not rejected).
TYPE_NCC_MARGIN = 0.04
TYPE_LABEL_ROWS = (0.33, 0.68)
TYPE_PATCH = (48, 108)

# Reading-window band (rows) used for local brightness/blur/glare checks.
WINDOW_ROWS = (0.33, 0.60)

# Rejection messages (exact strings required by the spec).
MSG = {
    "PAYLOAD_INVALID": "Image could not be decoded. Please retake the photo.",
    "CASSETTE_INCOMPLETE": "Place the complete test strip inside the rectangular guide.",
    "WRONG_ORIENTATION": "Incorrect strip orientation. Rotate the strip into the correct position.",
    "LABELS_INVALID": "Keep C, R and T on the left side and LH Test on the right.",
    "UNSUPPORTED_BRAND": "Only CycleIQ LH and FSH cassettes are supported.",
    "UNKNOWN_TEST_TYPE": "Strip type unclear. Reposition the cassette so the label is clearly visible.",
    "READING_WINDOW_INVALID": "Remove glare or shadow from the test strip.",
    "IMAGE_BLURRY": "Image is blurry. Hold the camera steady and focus on the strip.",
    "TOO_BRIGHT": "Too much brightness. Reduce the light or disable the flash.",
    "TOO_DARK": "Insufficient lighting. Move to a brighter area.",
    "GLARE_SHADOW": "Remove glare or shadow from the test strip.",
    "NO_CONTROL_SIGNAL": "We couldn't read the lines on this strip clearly. Please retake the photo.",
    "CALIBRATION_UNAVAILABLE": "Calibration configuration is unavailable. Result withheld.",
    "WRONG_TEST_TYPE": "Wrong test strip for the selected scanner. Please switch scanners or use the matching test strip.",
}

STAGE_OF = {
    "PAYLOAD_INVALID": "BACKEND_RECEIVED",
    "CASSETTE_INCOMPLETE": "CASSETTE_DETECTED",
    "WRONG_ORIENTATION": "ORIENTATION_VALIDATED",
    "LABELS_INVALID": "TEST_TYPE_VALIDATED",
    "UNSUPPORTED_BRAND": "CASSETTE_DETECTED",
    "UNKNOWN_TEST_TYPE": "TEST_TYPE_VALIDATED",
    "WRONG_TEST_TYPE": "TEST_TYPE_VALIDATED",
    "READING_WINDOW_INVALID": "READING_WINDOW_EXTRACTED",
    "IMAGE_BLURRY": "IMAGE_QUALITY_VALIDATED",
    "TOO_BRIGHT": "IMAGE_QUALITY_VALIDATED",
    "TOO_DARK": "IMAGE_QUALITY_VALIDATED",
    "GLARE_SHADOW": "IMAGE_QUALITY_VALIDATED",
    "NO_CONTROL_SIGNAL": "SIGNAL_MEASURED",
    "CALIBRATION_UNAVAILABLE": "CALIBRATION_COMPLETED",
}


@dataclass
class GateResult:
    ok: bool
    failures: List[Dict] = field(default_factory=list)
    info: Dict = field(default_factory=dict)

    def fail(self, code: str, detail: str = "") -> None:
        self.ok = False
        if any(f["code"] == code for f in self.failures):
            return
        self.failures.append({
            "code": code,
            "stage": STAGE_OF.get(code, "BACKEND_VALIDATED"),
            "reason": code,
            "detail": detail,
            "user_message": MSG.get(code, "The image could not be validated. Please retake it."),
        })


def _gray(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def _lap_var(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _crop_band(img: np.ndarray, rows: tuple, cols: tuple) -> np.ndarray:
    h, w = img.shape[:2]
    y1, y2 = int(h * rows[0]), max(int(h * rows[1]), int(h * rows[0]) + 1)
    x1, x2 = int(w * cols[0]), max(int(w * cols[1]), int(w * cols[0]) + 1)
    return img[y1:y2, x1:x2]


class StrictGate:
    """Stateless backend validation gate. All checks are AND-combined."""

    # ── public entry point ────────────────────────────────────────────────
    def validate(self, crop_rgb: np.ndarray, extraction=None, hormone_type: str = None) -> GateResult:
        """
        Args:
            crop_rgb: uint8 RGB image of the cassette region actually used for
                      analysis (extracted crop, or the decoded photo when the
                      extractor fell back).
            extraction: ExtractionResult from cassette_extractor (may be None).
            hormone_type: requested scanner mode ("LH"/"FSH") for the type gate.

        Structural checks (geometry, orientation, blur bands, window light,
        printed labels, printed test-type label) assume cassette-normalized
        coordinates and are therefore enforced ONLY on confidently extracted
        crops (extraction.status == "extracted"). On passthrough/fallback the
        decoded photo is not cassette-aligned, so those checks are recorded as
        unverified info instead of failing on background pixels; the C-line and
        quality gates remain the hard guards on that path.
        """
        res = GateResult(ok=True)

        if crop_rgb is None or crop_rgb.size == 0 or crop_rgb.ndim != 3:
            res.fail("PAYLOAD_INVALID", "empty or non-RGB crop")
            return res

        gray = _gray(crop_rgb)
        h, w = gray.shape[:2]
        extracted = (
            extraction is not None
            and getattr(extraction, "status", None) == "extracted"
        )
        # Cassette-normalized input: extracted crop, or a passthrough photo the
        # extractor confirmed already fills the frame with the cassette.
        # FIX (2026-11-08): structural checks (labels included) are enforced on
        # PASSTHROUGH inputs too — a phone capture that fills the guide with
        # the cassette is cassette-normalized, and skipping labels there let
        # mirrored/label-less uploads pass to hormone calculation.
        normalized = (
            extraction is not None
            and getattr(extraction, "status", None) in ("extracted", "passthrough")
        )
        extracted_for_structure = extracted or normalized

        # 0 ─ Glare-safe cassette boundary + perspective normalization ─
        norm, boundary_dbg = self._normalize_cassette(crop_rgb)
        res.info["boundary"] = boundary_dbg

        # 1 ─ Cassette completeness / geometry (uses extractor evidence) ──
        self._check_geometry(res, extraction, extracted)

        # 2 ─ Orientation (no auto-rotation approval) ──────────────────────
        self._check_orientation(res, extraction, extracted)

        # 3 ─ Global brightness / saturation ─────────────────────────────
        self._check_brightness(res, gray)

        # 4 ─ Regional blur: whole cassette, label, reading window ────────
        norm_gray = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
        self._check_blur(res, norm_gray, self.NORM_H, self.NORM_W, True)

        # 5 ─ Reading-window local light: glare, shadow, brightness ──────
        self._check_window_light(res, norm_gray, self.NORM_H, self.NORM_W, True)


        # 6 ─ Printed test type must match the scanner (hard gate) ─
        self._check_label_type(res, norm, hormone_type)

        # 6b ─ Independent C/R/T markings + boundary/brand gate ──
        self._check_left_labels(res, norm, hormone_type)

        # 7 ─ Assay signals (C line required; faint/absent T allowed) ────
        # The hard C-line gate already runs in ColorDetector.analyze_image
        # (_control_line_present). The gate records signal info only, so a
        # valid low-concentration strip with a faint T line is never rejected.
        res.info["assay_signal_policy"] = "C required; R baseline; T may be faint/absent"

        # 8 ─ Calibration configuration present ────────────────────────────
        self._check_calibration(res)

        return res

    # ── individual checks ─────────────────────────────────────────────────
    def _check_geometry(self, res: GateResult, extraction, extracted: bool) -> None:
        if extraction is None:
            # No extractor evidence: the legacy C-line gate remains the only
            # structural guard. Recorded, not fatal, to preserve the working
            # direct-upload workflow (documented limitation).
            res.info["geometry"] = "unverified (no extractor result)"
            return
        status = getattr(extraction, "status", None)
        aspect = getattr(extraction, "aspect", None)
        if status not in ("extracted", "passthrough"):
            res.info["geometry"] = f"extractor status={status}"
            return  # structural gate handled by C-line check
        if aspect is not None and extracted and not (TH["ASPECT_MIN"] <= aspect <= TH["ASPECT_MAX"]):
            res.fail("CASSETTE_INCOMPLETE",
                     f"aspect {aspect:.2f} outside cassette geometry")
        else:
            res.info["aspect"] = aspect

    def _check_orientation(self, res: GateResult, extraction, extracted: bool) -> None:
        if extraction is None:
            return
        if getattr(extraction, "flipped", False):
            res.fail("WRONG_ORIENTATION",
                     "cassette was upside down (extractor auto-rotation engaged)")
            return
        angle = abs(float(getattr(extraction, "angle", 0.0) or 0.0))
        res.info["tilt_deg"] = round(angle, 1)
        if extracted and angle > TH["MAX_TILT_DEG"]:
            res.fail("WRONG_ORIENTATION", f"tilt {angle:.1f} deg exceeds limit")

    def _check_brightness(self, res: GateResult, gray: np.ndarray) -> None:
        mean = float(gray.mean())
        saturated = float((gray >= 252).mean())
        res.info["mean_lum"] = round(mean, 1)
        res.info["saturated_pct"] = round(saturated, 4)
        if mean < TH["MEAN_LUM_MIN"]:
            res.fail("TOO_DARK", f"mean luminance {mean:.1f}")
        if mean > TH["MEAN_LUM_MAX"]:
            res.fail("TOO_BRIGHT", f"mean luminance {mean:.1f}")
        if saturated > TH["SATURATED_PCT_MAX"]:
            res.fail("TOO_BRIGHT", f"saturated pixels {saturated:.1%}")

    def _check_blur(self, res: GateResult, gray: np.ndarray, h: int, w: int, extracted: bool) -> None:
        if not extracted:
            res.info["blur"] = "unverified (non-extracted input)"
            return
        whole = _lap_var(gray)
        label_band = _crop_band(gray, (0.30, 0.70), RIGHT_COL)
        window_band = _crop_band(gray, WINDOW_ROWS, (0.30, 0.70))
        lv, wv, bv = _lap_var(label_band), _lap_var(window_band), whole
        res.info.update({
            "blur_whole": round(bv, 1), "blur_label": round(lv, 1),
            "blur_window": round(wv, 1),
        })
        if bv < TH["BLUR_WHOLE_MIN"]:
            res.fail("IMAGE_BLURRY", f"cassette Laplacian variance {bv:.1f}")
        if lv < TH["BLUR_LABEL_MIN"]:
            res.fail("IMAGE_BLURRY", f"label region Laplacian variance {lv:.1f}")
        if wv < TH["BLUR_WINDOW_MIN"]:
            res.fail("IMAGE_BLURRY", f"reading window Laplacian variance {wv:.1f}")

    def _check_window_light(self, res: GateResult, gray: np.ndarray, h: int, w: int, extracted: bool) -> None:
        if not extracted:
            res.info["window_light"] = "unverified (non-extracted input)"
            return
        win = _crop_band(gray, WINDOW_ROWS, (0.30, 0.70))
        mean = float(win.mean())
        glare = float((win >= 248).mean())
        shadow = float((win <= 60).mean())
        res.info.update({
            "window_lum": round(mean, 1), "window_glare_pct": round(glare, 4),
            "window_shadow_pct": round(shadow, 4),
        })
        if mean < TH["BRIGHTNESS_MIN"]:
            res.fail("GLARE_SHADOW", f"reading window luminance {mean:.1f} (shadow)")
        if mean > TH["BRIGHTNESS_MAX"]:
            res.fail("READING_WINDOW_INVALID", f"reading window luminance {mean:.1f}")
        if glare > TH["GLARE_PCT_MAX"]:
            res.fail("GLARE_SHADOW", f"glare coverage {glare:.1%}")
        if shadow > TH["SHADOW_PCT_MAX"]:
            res.fail("GLARE_SHADOW", f"shadow coverage {shadow:.1%}")

    # ── cassette normalization for printed-marking analysis ───────────
    NORM_W, NORM_H = 240, 720
    PATCH = (48, 108)
    RIGHT_ROWS = (0.32, 0.70)
    RIGHT_COLS = (0.74, 0.97)
    LEFT_COLS = (0.04, 0.30)

    @staticmethod
    def _u8(a):
        return np.ascontiguousarray(a, dtype=np.uint8)

    def _cassette_rect(self, rgb: np.ndarray):
        """Glare-safe cassette rectangle from whiteness candidates.

        Glare specks and brand charts fail the cassette shape filters
        (aspect band, area dominance, rectangularity), so a highlight blob can
        never be selected as the cassette.
        """
        h, w = rgb.shape[:2]
        W = _whiteness(rgb)
        frame_area = float(h * w)
        best = None
        for pct in range(20, 91, 5):
            t = np.percentile(W, pct)
            mask = (W > t).astype(np.uint8) * 255
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE,
                                    np.ones((7, 7), np.uint8))
            cs, _ = cv2.findContours(self._u8(mask), cv2.RETR_EXTERNAL,
                                     cv2.CHAIN_APPROX_SIMPLE)
            if not cs:
                continue
            c = max(cs, key=cv2.contourArea)
            r = cv2.minAreaRect(c)
            (cx, cy), (rw, rh), ang = r
            if rw < 1 or rh < 1:
                continue
            aspect = max(rw, rh) / min(rw, rh)
            area_frac = (rw * rh) / frame_area
            rectangularity = cv2.contourArea(c) / (rw * rh)
            if not (TH["CASSETTE_ASPECT_MIN"] <= aspect <= TH["CASSETTE_ASPECT_MAX"]):
                continue
            if area_frac < TH["CASSETTE_AREA_MIN"] or rectangularity < TH["CASSETTE_RECT_MIN"]:
                continue
            if best is None or area_frac > best[0]:
                best = (area_frac, r, aspect, rectangularity, pct)
        if best is None:
            return None, {"boundary": "no cassette-shaped dominant region"}
        _, r, aspect, rectangularity, pct = best
        return r, {"boundary": "cassette", "aspect": round(aspect, 2),
                   "rectangularity": round(rectangularity, 2),
                   "area_fraction": round(best[0], 3), "pct": pct}

    def _normalize_cassette(self, rgb: np.ndarray):
        """Full-cassette perspective normalization to a fixed canvas.

        Returns (normalized RGB canvas, boundary debug). On boundary failure the
        full frame is still warped so label checks can record measured evidence,
        but the UNSUPPORTED_BRAND failure has already been raised by the caller.
        """
        r, dbg = self._cassette_rect(rgb)
        if r is None:
            h, w = rgb.shape[:2]
            src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        else:
            box = cv2.boxPoints(r)
            ssum = box.sum(1)
            diff = np.diff(box, axis=1).ravel()
            tl, br = box[np.argmin(ssum)], box[np.argmax(ssum)]
            tr, bl = box[np.argmin(diff)], box[np.argmax(diff)]
            src = np.float32([tl, tr, br, bl])
        dst = np.float32([[0, 0], [self.NORM_W, 0],
                          [self.NORM_W, self.NORM_H], [0, self.NORM_H]])
        M = cv2.getPerspectiveTransform(src, dst)
        norm = cv2.warpPerspective(rgb, M, (self.NORM_W, self.NORM_H),
                                   flags=cv2.INTER_LINEAR,
                                   borderMode=cv2.BORDER_REPLICATE)
        return norm, dbg

    def _label_patch_norm(self, norm: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
        y1 = int(self.NORM_H * self.RIGHT_ROWS[0])
        y2 = int(self.NORM_H * self.RIGHT_ROWS[1])
        x1 = int(self.NORM_W * self.RIGHT_COLS[0])
        x2 = int(self.NORM_W * self.RIGHT_COLS[1])
        region = g[y1:y2, x1:x2]
        return cv2.resize(self._u8(region), self.PATCH,
                          interpolation=cv2.INTER_AREA)

    def _right_ink_norm(self, norm: np.ndarray) -> float:
        g = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
        x1 = int(self.NORM_W * self.RIGHT_COLS[0])
        x2 = int(self.NORM_W * self.RIGHT_COLS[1])
        col = g[:, x1:x2]
        paper = float(np.median(col))
        return float((col < paper * TH["LABEL_DARK_RATIO"]).mean())

    def _letter_runs(self, norm: np.ndarray):
        """Independent C/R/T evidence: contiguous letter runs in the band.

        Row score is the best 8px-wide x-slab ink density, because the
        printed markings occupy only part of the left column width and a
        whole-column mean dilutes genuine strokes into noise.
        Returns (centre_fraction, peak_score, window_mean_score) per run.
        """
        g = cv2.cvtColor(norm, cv2.COLOR_RGB2GRAY)
        x1 = int(self.NORM_W * self.LEFT_COLS[0])
        x2 = int(self.NORM_W * self.LEFT_COLS[1])
        col = g[:, x1:x2]
        paper = float(np.median(col))
        ink = col < paper * 0.86
        slab = 8
        row_score = np.zeros(self.NORM_H, dtype=np.float64)
        for s0 in range(0, ink.shape[1] - slab + 1, slab):
            d = ink[:, s0:s0 + slab].mean(axis=1)
            np.maximum(row_score, d, out=row_score)
        lo = int(self.NORM_H * TH["LETTER_ROW_WINDOW"][0])
        hi = int(self.NORM_H * TH["LETTER_ROW_WINDOW"][1])
        seg = row_score[lo:hi]
        if seg.size == 0:
            return []
        thr = max(0.25, float(seg.max()) * 0.30)
        on = seg >= thr
        runs, st = [], None
        for i, v in enumerate(on):
            if v and st is None:
                st = i
            if not v and st is not None:
                runs.append([st, i])
                st = None
        if st is not None:
            runs.append([st, len(on)])
        merged = []
        for r in runs:
            if merged and r[0] - merged[-1][1] < int(self.NORM_H * 0.012):
                merged[-1][1] = r[1]
            else:
                merged.append(list(r))
        # Letter runs are short (a printed glyph is a few percent of the
        # cassette height). Tall above-threshold spans are structural ink
        # (borders, printed bars) and are discarded as marking candidates
        # instead of being split into fake letters; moderate spans that may
        # contain two touching glyphs are split once at the interior minimum.
        artifact_cap = int(self.NORM_H * 0.06)
        split_cap = int(self.NORM_H * 0.045)
        kept = []
        for a, b in merged:
            if b - a > artifact_cap:
                continue
            if b - a <= split_cap:
                kept.append([a, b])
                continue
            sub = seg[a:b]
            peak = float(sub.max())
            inner = sub[2:-2]
            if inner.size == 0 or float(inner.min()) > 0.60 * peak:
                kept.append([a, b])
                continue
            k = a + 2 + int(np.argmin(inner))
            kept.append([a, k])
            kept.append([k + 1, b])
        merged = [r for r in kept if r[1] - r[0] >= 2]

        win = max(3, int(self.NORM_H * 0.03))
        out = []
        for a, b in merged:
            if b - a < 2:
                continue
            centre = (lo + (a + b) / 2) / self.NORM_H
            k = lo + int(np.argmax(seg[a:b])) + a
            w1, w2 = max(0, k - win // 2), min(len(row_score), k + win // 2 + 1)
            out.append((round(float(centre), 3),
                        round(float(seg[a:b].max()), 3),
                        round(float(row_score[w1:w2].mean()), 3)))
        return out

    def _check_left_labels(self, res: GateResult, norm: np.ndarray,
                           hormone_type: str = None) -> None:
        """C/R/T printed-marking validation on the normalized cassette.

        Requirements enforced:
          * the cassette boundary itself must be glare-safe and dominant
            (else UNSUPPORTED_BRAND — charts/glare never pass as cassettes);
          * three INDEPENDENT letter runs must appear in the letter band, each
            with adequate peak-window ink — a single letter can never serve as
            evidence for two markings (distinct centres, minimum separation);
          * run centres must stay near the measured priors and ascend C<R<T.
        """
        boundary = res.info.get("boundary") or {}
        if boundary.get("boundary") != "cassette":
            res.fail("UNSUPPORTED_BRAND",
                     f"cassette boundary not dominant: {boundary}")
            return

        runs = self._letter_runs(norm)
        res.info["letter_runs"] = runs
        right_ink = self._right_ink_norm(norm)
        res.info["right_label_ink"] = round(right_ink, 3)
        if right_ink < TH["RIGHT_INK_FLOOR"]:
            res.fail("LABELS_INVALID",
                     f"right printed label ink {right_ink:.3f} below floor")
            return
        if len(runs) < 3:
            res.fail("LABELS_INVALID",
                     f"independent C/R/T runs found {len(runs)} (<3)")
            return

        requested = str(hormone_type or "LH").strip().upper()
        art = LABEL_FRACS.get(requested, LABEL_FRACS["LH"])
        gen = {"C": 0.40, "R": 0.46, "T": 0.52}  # measured genuine print
        names = ("C", "R", "T")

        # Choose the ordered run triple that best matches the measured
        # priors (artwork + genuine), so an unrelated ink artifact is
        # never mistaken for one of the three markings.
        best = None
        for a in range(len(runs) - 2):
            for b in range(a + 1, len(runs) - 1):
                for c in range(b + 1, len(runs)):
                    centres = (runs[a][0], runs[b][0], runs[c][0])
                    if not (centres[0] < centres[1] < centres[2]):
                        continue
                    if any(centres[k + 1] - centres[k] < TH["LETTER_MIN_SEP_FRAC"]
                           for k in range(2)):
                        continue
                    dev = sum(min(abs(centres[k] - art[n]), abs(centres[k] - gen[n]))
                              for k, n in enumerate(names))
                    if best is None or dev < best[0]:
                        best = (dev, (a, b, c), centres)
        if best is None:
            res.fail("LABELS_INVALID",
                     f"no independently separated C/R/T triple in runs={runs}")
            return
        chosen_triplet = best[2]
        chosen, ink = {}, {}
        for k, name in enumerate(names):
            run = runs[(best[1])[k]]
            ink[name] = run[2]
            chosen[name] = run[0]
            if run[2] < TH["LETTER_INK_FLOOR"]:
                res.fail("LABELS_INVALID",
                         f"{name} marking ink {run[2]:.3f} below floor "
                         f"at normalized centre {run[0]:.3f}")
            nearest = min(abs(run[0] - art[name]), abs(run[0] - gen[name]))
            if nearest > TH["LETTER_PRIOR_TOL"]:
                res.fail("LABELS_INVALID",
                         f"{name} marking centre {run[0]:.3f} deviates from "
                         f"measured priors art={art[name]:.3f} gen={gen[name]:.3f}")
        res.info["label_centre_deviation"] = round(best[0], 3)
        res.info["label_ink"] = {k: round(v, 3) for k, v in ink.items()}
        res.info["label_centres"] = chosen
        vals = [chosen[n] for n in names]
        if not (vals[0] < vals[1] < vals[2]):
            res.fail("LABELS_INVALID",
                     f"marking order invalid: {chosen}")
        if any(vals[i + 1] - vals[i] < TH["LETTER_MIN_SEP_FRAC"]
               for i in range(2)):
            res.fail("LABELS_INVALID",
                     f"markings not independently separated: {chosen}")

    _type_ref_patches = None

    @classmethod
    def _load_type_ref_patches(cls):
        """Multi-reference label patches (genuine photos + artwork templates).

        Patch assets are generated by gen_type_refs.py from measured
        PathyaHealth captures and committed under app/assets/type_refs/.
        """
        if cls._type_ref_patches is not None:
            return cls._type_ref_patches
        import io
        from PIL import Image
        base = Path(__file__).resolve().parents[1] / "assets" / "type_refs"
        out = {"LH": [], "FSH": []}
        if base.exists():
            for path in sorted(base.glob("*.png")):
                key = path.name.split("_")[0].upper()
                if key not in out:
                    continue
                try:
                    arr = np.asarray(Image.open(path).convert("L"),
                                      dtype=np.float32)
                    out[key].append(arr)
                except Exception:
                    continue
        cls._type_ref_patches = out
        return out

    @staticmethod
    def _patch_ncc(a: np.ndarray, b: np.ndarray) -> float:
        if a is None or b is None or a.shape != b.shape:
            return 0.0
        av = a.astype(np.float64).ravel()
        bv = b.astype(np.float64).ravel()
        av -= av.mean()
        bv -= bv.mean()
        den = float(np.sqrt((av * av).sum() * (bv * bv).sum()))
        return float((av * bv).sum() / den) if den > 1e-6 else 0.0

    def _check_label_type(self, res: GateResult, norm: np.ndarray,
                          hormone_type: str = None) -> None:
        """Hard printed-type gate on the normalized cassette.

        Verdict rules (measured on the genuine set + templates):
          * boundary failure already raised UNSUPPORTED_BRAND upstream;
          * best reference NCC >= TYPE_WIN_MIN with LH-vs-FSH margin >=
            TYPE_DIFF_MIN types the cassette;
          * a typed mismatch rejects WRONG_TEST_TYPE;
          * an unclassified cassette rejects UNKNOWN_TEST_TYPE — no reading
            is produced and the calibration function is never invoked.
        """
        if hormone_type is None:
            return
        # Boundary already rejected charts/glare as UNSUPPORTED_BRAND; the
        # printed-type classifier is meaningless on a non-cassette region.
        if (res.info.get("boundary") or {}).get("boundary") != "cassette":
            res.info["label_type_detected"] = None
            res.info["type_verified"] = False
            return
        requested = str(hormone_type).strip().upper()
        if requested not in ("LH", "FSH"):
            return
        refs = self._load_type_ref_patches()
        if not any(refs.values()):
            res.fail("UNKNOWN_TEST_TYPE", "type reference patches unavailable")
            return
        if norm is None:
            res.fail("UNKNOWN_TEST_TYPE", "normalized cassette unavailable")
            return
        patch = self._label_patch_norm(norm)
        scores = {
            k: max((self._patch_ncc(patch, rp) for rp in v), default=0.0)
            for k, v in refs.items()
        }
        res.info["label_type_ncc"] = {k: round(v, 4) for k, v in scores.items()}
        diff = scores.get("LH", 0.0) - scores.get("FSH", 0.0)
        winner = max(scores, key=scores.get)
        detected = None
        if scores[winner] >= TH["TYPE_WIN_MIN"] and abs(diff) >= TH["TYPE_DIFF_MIN"]:
            detected = winner
        res.info["label_type_detected"] = detected
        res.info["type_verified"] = detected is not None
        if detected is None:
            res.fail("UNKNOWN_TEST_TYPE",
                     f"best NCC {scores[winner]:.3f}, diff {diff:+.3f} below "
                     f"typed-verdict thresholds")
            return
        if detected != requested:
            res.fail("WRONG_TEST_TYPE",
                     f"printed label indicates {detected}, scanner requested "
                     f"{requested}")

    def _check_calibration(self, res: GateResult) -> None:
        try:
            from app.models import color_detector as cd_mod
            calc = getattr(cd_mod.ColorDetector,
                           "_calculate_hormone_level_from_darkness", None)
            if calc is None:
                res.fail("CALIBRATION_UNAVAILABLE",
                         "hormone calibration method missing")
        except Exception as exc:  # pragma: no cover - defensive
            res.fail("CALIBRATION_UNAVAILABLE", f"calibration probe failed: {exc}")


# ── response shaping helper ────────────────────────────────────────────────
def gate_failure_response(res: GateResult) -> Dict:
    """Build the structured INVALID payload for a failed gate."""
    first = res.failures[0] if res.failures else {
        "code": "UNKNOWN", "stage": "BACKEND_VALIDATED",
        "user_message": "The image could not be validated. Please retake it.",
    }
    return {
        "test_result": "INVALID",
        "valid": False,
        "status": "INVALID",
        "type_verified": bool(res.info.get("type_verified", False)),
        "hormone_level": None,
        "hormone_range": None,
        "model_confidence": 0.0,
        "image_quality_flag": "POOR",
        "analysis_status": "FAILED",
        "analysis_error": first["code"],
        "error_type": first["code"],
        "failure_stage": first["stage"],
        "rejection_reason": first.get("detail") or first["code"],
        "error": first["user_message"],
        "user_message": first["user_message"],
        "all_failures": res.failures,
        "debug": {"strict_gate": res.info},
    }
