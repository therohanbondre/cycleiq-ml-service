"""Compares ORIGINAL PathyaHealth reader output with the CURRENT CycleIQ reader
on the lab reference strips and emits LH_OUTPUT_COMPARISON.csv plus summary stats.

Original outputs are produced by running the original project's own runner
(scripts/run_reference_strips.py) in a subprocess so the two 'app' packages never
share a process. Nominal levels are parsed from filenames for EVALUATION ONLY;
neither reader sees filenames.

Usage:
    python scripts/e2e_compare.py --current tests/test_reports/ref_current_INITIAL.jsonl \
        --csv tests/test_reports/LH_OUTPUT_COMPARISON_INITIAL.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ORIG_ROOT = Path(r"C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser")

NOMINAL_TABLE = {
    "FSH1875level.jpeg": 18.75, "FSH30lvl.jpeg": 30.0, "FSH375level.jpeg": 37.5,
    "FSH60lvl.jpeg": 60.0, "FSH75level.jpeg": 75.0,
    "LH30lvl.jpeg": 30.0, "LH375Level.png": 37.5, "LH60lvl.jpeg": 60.0,
    "LH80lvl.jpeg": 80.0, "LHNegativeLvl.jpeg": None,
    "LH_sheet_4.68.png": 4.68, "LH_sheet_9.375.png": 9.375,
    "LH_sheet_18.75.png": 18.75, "LH_sheet_37.5.png": 37.5,
    "LH_sheet_75.png": 75.0, "LH_sheet_150.png": 150.0,
}


def run_original() -> dict:
    proc = subprocess.run(
        [sys.executable, str(ORIG_ROOT / "scripts" / "run_reference_strips.py")],
        cwd=str(ORIG_ROOT), capture_output=True, text=True, timeout=1800,
    )
    if proc.returncode != 0:
        raise RuntimeError("original runner failed: " + proc.stderr[-2000:])
    out = {}
    for line in proc.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[1] in {"LH", "FSH"}:
            continue
        name = parts[0]
        payload = json.loads(parts[2].replace("'", '"'))
        out[name] = payload
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", required=True)
    ap.add_argument("--csv", required=True)
    args = ap.parse_args()

    original = run_original()
    current: dict = {}
    with Path(args.current).open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if not row.get("wrong_type_probe"):
                current[row["file"]] = row
    probes = {}
    with Path(args.current).open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            if row.get("wrong_type_probe"):
                probes[row["file"]] = row

    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    errs_lh, errs_fsh, rows = [], [], []
    for name in sorted(set(original) | set(current)):
        o, c = original.get(name), current.get(name)
        nominal = NOMINAL_TABLE.get(name, "")
        o_level = o.get("hormone_level") if o else None
        c_level = c.get("hormone_level") if c else None
        o_res = (o or {}).get("test_result")
        c_res = (c or {}).get("test_result")
        unit = "mIU/mL"
        abs_err = pct_err = ""
        if isinstance(c_level, (int, float)) and isinstance(o_level, (int, float)):
            abs_err = round(abs(c_level - o_level), 3)
        if isinstance(c_level, (int, float)) and nominal not in ("", None) and nominal:
            pct_err = round(abs(c_level - float(nominal)) / float(nominal) * 100.0, 1)
        if isinstance(c_level, (int, float)) and isinstance(nominal, (int, float)) and float(nominal) >= 4.0:
            errs = errs_lh if (c or {}).get("requested_type") == "LH" else errs_fsh
            errs.append(c_level - float(nominal))
        probe = probes.get(name)
        rows.append({
            "image_filename": name,
            "requested_type": (c or {}).get("requested_type", ""),
            "original_pathyahealth_result": o_res,
            "original_pathyahealth_level": o_level,
            "updated_cycleiq_result": c_res,
            "updated_cycleiq_level": c_level,
            "updated_relative_darkness": (c or {}).get("relative_darkness"),
            "updated_raw_r": (c or {}).get("raw_r"),
            "updated_raw_t": (c or {}).get("raw_t"),
            "nominal_reference_concentration": nominal,
            "measurement_unit": unit,
            "abs_error_vs_original": abs_err,
            "pct_error_vs_nominal": pct_err,
            "approved_tolerance": "NOT_DOCUMENTED",
            "wrong_type_probe_result": (probe or {}).get("test_result"),
            "wrong_type_probe_level": (probe or {}).get("hormone_level"),
            "wrong_type_probe_error": (probe or {}).get("error_type"),
        })

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    def stats(errs):
        if not errs:
            return "n=0"
        n = len(errs)
        mae = sum(abs(e) for e in errs) / n
        rmse = math.sqrt(sum(e * e for e in errs) / n)
        bias = sum(errs) / n
        mx = max(abs(e) for e in errs)
        return f"n={n} MAE={mae:.2f} RMSE={rmse:.2f} bias={bias:+.2f} max_abs={mx:.2f}"

    print("LH nominal-vs-updated:", stats(errs_lh))
    print("FSH nominal-vs-updated:", stats(errs_fsh))
    print("wrong-type probes (FSH submitted as LH):",
          {k: (v.get("test_result"), v.get("hormone_level")) for k, v in probes.items()})
    print(f"[done] wrote {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
