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
from typing import Dict, List, Optional

import cv2
import numpy as np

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
    "BLUR_WHOLE_MIN": 20,        # identical to existing quality-gate threshold
    "BLUR_LABEL_MIN": 6,         # label text is low-contrast; permissive floor
    "BLUR_WINDOW_MIN": 12,       # reading band must be sharper than labels
    # Orientation
    "MAX_TILT_DEG": 30.0,        # beyond this the cassette is effectively sideways
    "ASPECT_MIN": 2.9,           # cassette_extractor physical measurements
    "ASPECT_MAX": 4.2,
    # Left-side C/R/T label ink check (fractions of cassette height)
    "LABEL_BAND_TOL": 0.07,      # ±7% of height around expected label centre
    "LABEL_INK_MIN": 0.10,        # dark-pixel fraction inside the label band;
                                  # permissive floor — catches absent labels,
                                  # tolerantes print/pixelation variation
    "LABEL_DARK_RATIO": 0.82,   # pixel < 82% of local paper brightness = ink
}

# Expected label-centre fractions of cassette height (measured on the two
# reference cassettes; mirrors scanner-state.js linePos table).
LABEL_FRACS = {"C": 0.390, "R": 0.455, "T": 0.520}
# Label column occupies the left ~5-30% of cassette width; the LH/FSH printed
# label column occupies the right ~76-96% (mirrors validator.js LABEL_COL).
LEFT_COL = (0.05, 0.30)
RIGHT_COL = (0.76, 0.96)
# Reading-window band (rows) used for local brightness/blur/glare checks.
WINDOW_ROWS = (0.33, 0.60)

# Rejection messages (exact strings required by the spec).
MSG = {
    "PAYLOAD_INVALID": "Image could not be decoded. Please retake the photo.",
    "CASSETTE_INCOMPLETE": "Place the complete test strip inside the rectangular guide.",
    "WRONG_ORIENTATION": "Incorrect strip orientation. Rotate the strip into the correct position.",
    "LABELS_INVALID": "Keep C, R and T on the left side and LH Test on the right.",
    "READING_WINDOW_INVALID": "Remove glare or shadow from the test strip.",
    "IMAGE_BLURRY": "Image is blurry. Hold the camera steady and focus on the strip.",
    "TOO_BRIGHT": "Too much brightness. Reduce the light or disable the flash.",
    "TOO_DARK": "Insufficient lighting. Move to a brighter area.",
    "GLARE_SHADOW": "Remove glare or shadow from the test strip.",
    "NO_CONTROL_SIGNAL": "We couldn't read the lines on this strip clearly. Please retake the photo.",
    "CALIBRATION_UNAVAILABLE": "Calibration configuration is unavailable. Result withheld.",
}

STAGE_OF = {
    "PAYLOAD_INVALID": "BACKEND_RECEIVED",
    "CASSETTE_INCOMPLETE": "CASSETTE_DETECTED",
    "WRONG_ORIENTATION": "ORIENTATION_VALIDATED",
    "LABELS_INVALID": "TEST_TYPE_VALIDATED",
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
    def validate(self, crop_rgb: np.ndarray, extraction=None) -> GateResult:
        """
        Args:
            crop_rgb: uint8 RGB image of the cassette region actually used for
                      analysis (extracted crop, or the decoded photo when the
                      extractor fell back).
            extraction: ExtractionResult from cassette_extractor (may be None).
        """
        res = GateResult(ok=True)

        if crop_rgb is None or crop_rgb.size == 0 or crop_rgb.ndim != 3:
            res.fail("PAYLOAD_INVALID", "empty or non-RGB crop")
            return res

        gray = _gray(crop_rgb)
        h, w = gray.shape[:2]

        # 1 ─ Cassette completeness / geometry (uses extractor evidence) ──
        self._check_geometry(res, extraction)

        # 2 ─ Orientation (no auto-rotation approval) ──────────────────────
        self._check_orientation(res, extraction)

        # 3 ─ Global brightness / saturation ─────────────────────────────
        self._check_brightness(res, gray)

        # 4 ─ Regional blur: whole cassette, label, reading window ────────
        self._check_blur(res, gray, h, w)

        # 5 ─ Reading-window local light: glare, shadow, brightness ──────
        self._check_window_light(res, gray, h, w)

        # 6 ─ Left-side C/R/T printed labels ─────────────────────────────
        self._check_left_labels(res, crop_rgb, gray, h, w)

        # 7 ─ Assay signals (C line required; faint/absent T allowed) ────
        # The hard C-line gate already runs in ColorDetector.analyze_image
        # (_control_line_present). The gate records signal info only, so a
        # valid low-concentration strip with a faint T line is never rejected.
        res.info["assay_signal_policy"] = "C required; R baseline; T may be faint/absent"

        # 8 ─ Calibration configuration present ────────────────────────────
        self._check_calibration(res)

        return res

    # ── individual checks ─────────────────────────────────────────────────
    def _check_geometry(self, res: GateResult, extraction) -> None:
        if extraction is None:
            # No extractor evidence: the legacy C-line gate remains the only
            # structural guard. Recorded, not fatal, to preserve the working
            # direct-upload workflow (documented limitation).
            res.info["geometry"] = "unverified (extractor fallback path)"
            return
        status = getattr(extraction, "status", None)
        aspect = getattr(extraction, "aspect", None)
        if status not in ("extracted", "passthrough"):
            res.info["geometry"] = f"extractor status={status}"
            return  # structural gate handled by C-line check
        if aspect is not None and not (TH["ASPECT_MIN"] <= aspect <= TH["ASPECT_MAX"]):
            res.fail("CASSETTE_INCOMPLETE",
                     f"aspect {aspect:.2f} outside cassette geometry")
        else:
            res.info["aspect"] = aspect

    def _check_orientation(self, res: GateResult, extraction) -> None:
        if extraction is None:
            return
        if getattr(extraction, "flipped", False):
            res.fail("WRONG_ORIENTATION",
                     "cassette was upside down (extractor auto-rotation engaged)")
            return
        angle = abs(float(getattr(extraction, "angle", 0.0) or 0.0))
        res.info["tilt_deg"] = round(angle, 1)
        if angle > TH["MAX_TILT_DEG"]:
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

    def _check_blur(self, res: GateResult, gray: np.ndarray, h: int, w: int) -> None:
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

    def _check_window_light(self, res: GateResult, gray: np.ndarray, h: int, w: int) -> None:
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

    def _check_left_labels(self, res: GateResult, rgb: np.ndarray,
                           gray: np.ndarray, h: int, w: int) -> None:
        """
        Verify printed C/R/T ink exists, on the LEFT column, in C→R→T order.
        The frontend overlay is never present in backend pixels, so overlay
        graphics can never satisfy this check by construction.
        """
        col_x1, col_x2 = int(w * LEFT_COL[0]), int(w * LEFT_COL[1])
        col = gray[:, col_x1:col_x2]
        if col.size == 0:
            res.fail("LABELS_INVALID", "label column empty")
            return
        paper = float(np.median(col))
        ink_mask = col < (paper * TH["LABEL_DARK_RATIO"])

        found = {}
        for name, frac in LABEL_FRACS.items():
            centre = int(h * frac)
            tol = int(h * TH["LABEL_BAND_TOL"])
            y1, y2 = max(0, centre - tol), min(h, centre + tol)
            band = ink_mask[y1:y2]
            frac_ink = float(band.mean()) if band.size else 0.0
            found[name] = round(frac_ink, 3)
            if frac_ink < TH["LABEL_INK_MIN"]:
                res.fail("LABELS_INVALID",
                         f"{name} label ink {frac_ink:.2f} below floor at "
                         f"left-column position {frac:.3f}")

        # Order check: ink row positions must be non-decreasing C ≤ R ≤ T.
        centres = []
        for name in ("C", "R", "T"):
            centre = int(h * LABEL_FRACS[name])
            tol = int(h * TH["LABEL_BAND_TOL"])
            y1, y2 = max(0, centre - tol), min(h, centre + tol)
            band = ink_mask[y1:y2]
            if band.size and band.any():
                rows = np.where(band.any(axis=1))[0]
                centres.append((name, y1 + int(rows.mean())))
            else:
                centres.append((name, None))
        res.info["label_ink"] = found
        res.info["label_centres"] = {n: c for n, c in centres}
        present = [c for _, c in centres if c is not None]
        if len(present) == 3:
            if not (centres[0][1] <= centres[1][1] <= centres[2][1]):
                res.fail("LABELS_INVALID",
                         f"label order invalid: {[(n, c) for n, c in centres]}")

        # Wrong-side check: mirrored cassette would show ink in the RIGHT
        # column at the same fractions while the LEFT column is blank.
        right_col = gray[:, int(w * RIGHT_COL[0]):int(w * RIGHT_COL[1])]
        if right_col.size:
            r_paper = float(np.median(right_col))
            r_ink = float((right_col < r_paper * TH["LABEL_DARK_RATIO"]).mean())
            l_ink = float(ink_mask.mean())
            res.info["ink_left_vs_right"] = {
                "left": round(l_ink, 4), "right": round(r_ink, 4)}
            if r_ink > 0.30 and l_ink < 0.02:
                res.fail("LABELS_INVALID",
                         "labels appear on the right side of the cassette")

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
