"""E2E reference-strip runner for the CURRENT CycleIQ ml-service.

Runs ColorDetector over every lab reference strip in the original project's
"Test Strips/" folder and writes one JSON object per line to the given output.

For FSH strips it additionally records a wrong-type probe (same image submitted
with hormone_type="LH") so backend type protection can be evidenced.

Usage:
    python scripts/e2e_reference_run.py --out tests/test_reports/ref_current_INITIAL.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ORIG_ROOT = Path(r"C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser")
STRIPS = ORIG_ROOT / "Test Strips"

sys.path.insert(0, str(REPO))
from app.models.color_detector import ColorDetector  # noqa: E402


def requested_type(name: str) -> str:
    return "FSH" if name.upper().startswith("FSH") else "LH"


def summarize(result: dict) -> dict:
    debug = result.get("debug") or {}
    raw = (debug.get("raw_peaks") if isinstance(debug, dict) else None) or {}
    pos = (debug.get("line_positions") if isinstance(debug, dict) else None) or {}
    failures = result.get("all_failures") or []
    gate_dbg = (debug.get("strict_gate") if isinstance(debug, dict) else None) or {}
    return {
        "test_result": result.get("test_result"),
        "status": result.get("status"),
        "failure_stage": result.get("failure_stage"),
        "hormone_level": result.get("hormone_level"),
        "hormone_range": result.get("hormone_range"),
        "error_type": result.get("error_type"),
        "failure_codes": [f.get("code") for f in failures if isinstance(f, dict)],
        "failure_details": [f.get("detail") for f in failures if isinstance(f, dict)],
        "gate_mean_lum": gate_dbg.get("mean_lum"),
        "gate_blur_whole": gate_dbg.get("blur_whole"),
        "gate_blur_label": gate_dbg.get("blur_label"),
        "gate_blur_window": gate_dbg.get("blur_window"),
        "gate_window_lum": gate_dbg.get("window_lum"),
        "gate_label_ink": gate_dbg.get("label_ink"),
        "gate_right_label_extent": gate_dbg.get("right_label_extent"),
        "gate_label_type_detected": gate_dbg.get("label_type_detected"),
        "gate_geometry": gate_dbg.get("geometry"),
        "gate_blur_skip": gate_dbg.get("blur"),
        "gate_aspect": gate_dbg.get("aspect"),
        "gate_tilt_deg": gate_dbg.get("tilt_deg"),
        "relative_darkness": (debug or {}).get("relative_darkness") if isinstance(debug, dict) else None,
        "raw_r": raw.get("reference"),
        "raw_t": raw.get("test"),
        "c_row": pos.get("control_y"),
        "r_row": pos.get("reference_y"),
        "t_row": pos.get("test_y"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    detector = ColorDetector()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    strips = sorted(
        p for p in STRIPS.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    with out_path.open("w", encoding="utf-8") as fh:
        for p in strips:
            hormone = requested_type(p.name)
            data = p.read_bytes()
            res = detector.analyze_image(data, hormone_type=hormone)
            row = {"file": p.name, "requested_type": hormone, "wrong_type_probe": False}
            row.update(summarize(res))
            fh.write(json.dumps(row) + "\n")
            if hormone == "FSH":
                probe = detector.analyze_image(data, hormone_type="LH")
                rowp = {"file": p.name, "requested_type": "LH", "wrong_type_probe": True}
                rowp.update(summarize(probe))
                fh.write(json.dumps(rowp) + "\n")
            print(f"{p.name:28s} {hormone:3s} {row['test_result']} level={row['hormone_level']} err={row['error_type']}")
    print(f"[done] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
