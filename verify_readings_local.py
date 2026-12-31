"""Genuine-cassette reading verification and hard type-gate matrix (local).

Contract verified per case:
  * expected VALID cases produce the calibrated reading within tolerance and
    invoke the calibration exactly once, with type_verified=True;
  * every expected INVALID case yields hormone_level=None, type_verified as
    reported, and invokes the calibration ZERO times;
  * unsupported-brand cases carry the exact mandated user message.
Writes tests/test_reports/verify_readings_local.csv and prints the matrix.
Run from ml-service root: python verify_readings_local.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.models.color_detector import ColorDetector  # noqa: E402

GEN = (ROOT.parents[1] / "Project Test Strip Analyser"
       / "Project Test Strip Analyser" / "Test Strips")
CHARTS = GEN / "Color Chart Calibration"
TPL = ROOT / "app" / "assets"
OUT = ROOT / "tests" / "test_reports" / "verify_readings_local.csv"

MSG_BRAND = "Only CycleIQ LH and FSH cassettes are supported."

rows = []


class Guard:
    def __init__(self, det):
        self.calls = 0
        self._orig = det._calculate_hormone_level_from_darkness
        det._calculate_hormone_level_from_darkness = self._hook

    def _hook(self, *a, **k):
        self.calls += 1
        return self._orig(*a, **k)


def png_bytes(rgb: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", rgb[:, :, ::-1])
    assert ok
    return buf.tobytes()


def run(tag, data, htype, expect_valid, det, guard, expected=None,
        expect_code=None, expect_message=None):
    guard.calls = 0
    r = det.analyze_image(data, hormone_type=htype)
    valid = r["test_result"] == "VALID"
    level = r.get("hormone_level")
    row = {
        "case": tag,
        "hormone_type": htype,
        "expected": "VALID" if expect_valid else "INVALID",
        "test_result": r["test_result"],
        "hormone_level": "" if level is None else round(level, 1),
        "verified_reference": expected if expected is not None else "",
        "error_type": r.get("error_type") or "",
        "type_verified": r.get("type_verified"),
        "calc_calls": guard.calls,
        "verdict": "",
    }
    ok = valid == expect_valid
    if expect_valid:
        ok = ok and level is not None and abs(level - expected) <= 2.0
        ok = ok and row["type_verified"] is True and guard.calls == 1
    else:
        ok = ok and level is None and guard.calls == 0
        if expect_code:
            ok = ok and r.get("error_type") == expect_code
        if expect_message:
            ok = ok and r.get("user_message") == expect_message
    row["verdict"] = "PASS" if ok else "FAIL"
    rows.append(row)
    return r


def variants(path: Path):
    rgb = np.asarray(Image.open(path).convert("RGB"))
    yield "blurred", cv2.GaussianBlur(rgb, (0, 0), 9)
    bright = np.clip(rgb.astype(np.int16) + 70, 0, 255).astype(np.uint8)
    yield "overexposed", bright
    yield "upside_down", cv2.rotate(rgb, cv2.ROTATE_180)
    yield "partial_crop", rgb[: int(rgb.shape[0] * 0.55)]


def main() -> int:
    det = ColorDetector()
    guard = Guard(det)

    lh = (GEN / "LH30lvl.jpeg").read_bytes()
    lh60 = (GEN / "LH60lvl.jpeg").read_bytes()
    fsh = (GEN / "FSH30lvl.jpeg").read_bytes()
    fsh60 = (GEN / "FSH60lvl.jpeg").read_bytes()
    fsh_unreadable = (GEN / "FSH1875level.jpeg").read_bytes()
    lh_unknown = (GEN / "LH80lvl.jpeg").read_bytes()

    run("genuine LH30 (LH)", lh, "LH", True, det, guard, 26.2)
    run("genuine LH60 (LH)", lh60, "LH", True, det, guard, 46.6)
    run("genuine FSH30 (FSH)", fsh, "FSH", True, det, guard, 20.9)
    run("genuine FSH60 (FSH)", fsh60, "FSH", True, det, guard, 33.4)

    run("genuine FSH in LH mode", fsh_unreadable, "LH", False, det, guard,
        expect_code="WRONG_TEST_TYPE")
    run("genuine FSH30 in LH mode", fsh, "LH", False, det, guard,
        expect_code="WRONG_TEST_TYPE")
    run("genuine LH30 in FSH mode", lh, "FSH", False, det, guard,
        expect_code="WRONG_TEST_TYPE")
    run("unclassifiable genuine LH80", lh_unknown, "LH", False, det, guard,
        expect_code="UNKNOWN_TEST_TYPE")
    run("label-unreadable genuine FSH1875", fsh_unreadable, "FSH", False,
        det, guard, expect_code="LABELS_INVALID")

    for chart in ("LH Calibration Levels.jpeg", "FSH30and60.jpeg",
                  "FSH test simulation.jpeg"):
        p = CHARTS / chart
        if p.exists():
            run(f"unsupported brand chart ({chart})", p.read_bytes(), "LH",
                False, det, guard, expect_code="UNSUPPORTED_BRAND",
                expect_message=MSG_BRAND)

    for tag, img in variants(GEN / "LH30lvl.jpeg"):
        run(f"genuine LH30 {tag}", png_bytes(img), "LH", False, det, guard)

    tpl = np.asarray(Image.open(TPL / "cassette_lh.png").convert("RGB")).copy()
    tpl[:, int(tpl.shape[1] * 0.05):int(tpl.shape[1] * 0.30)] = 235
    run("template LH labels erased", png_bytes(tpl), "LH", False, det, guard,
        expect_code="LABELS_INVALID")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    fails = [r for r in rows if r["verdict"] == "FAIL"]
    for r in rows:
        print(f"{r['verdict']:4} {r['case']:42} type={r['hormone_type']:3} "
              f"result={r['test_result']:7} level={r['hormone_level']!s:>6} "
              f"ref={r['verified_reference']!s:>5} err={r['error_type']:22} "
              f"tv={r['type_verified']} calc={r['calc_calls']}")
    print(f"\ncases={len(rows)} pass={len(rows) - len(fails)} fail={len(fails)}")
    print(f"written: {OUT}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
