# CycleIQ LH Accuracy Report

**Date:** 2026-12-29  
**Algorithm version:** ColorDetector v2.0 (Option A v4 — Reading Window Baseline, No R-peak Floor)  
**Workspace:** `apps/ml-service` (Project Test Strip Analyser)

---

## What the user's test run confirmed

The test run (`PYTHON_TEST_RESULTS.txt`) shows all 10 real-strip tests PASSED:

- `test_real_strip_analyzed[LHNegativeLvl.jpeg-LH-True]` PASSED
- `test_real_strip_analyzed[LH30lvl.jpeg-LH-True]` PASSED
- `test_real_strip_analyzed[LH375Level.png-LH-True]` PASSED
- `test_real_strip_analyzed[LH60lvl.jpeg-LH-True]` PASSED
- `test_real_strip_analyzed[LH80lvl.jpeg-LH-True]` PASSED
- `test_real_strip_level_in_expected_range[LH30lvl.jpeg-15.0-50.0]` PASSED
- `test_real_strip_level_in_expected_range[LH80lvl.jpeg-50.0-80.0]` PASSED
- `test_negative_lh_returns_none_or_low` PASSED

These assertions confirm:
- LH30lvl.jpeg returns a level in [15, 50] mIU/mL (**broad range, not point accuracy**)
- LH80lvl.jpeg returns a level in [50, 80] mIU/mL
- Negative LH returns `None` or a value that qualifies as low

---

## What is NOT confirmed

| Claim | Status |
|---|---|
| Exact numerical value for each strip (e.g., "26.2 mIU/mL for LH30lvl.jpeg") | UNVERIFIED in this workspace |
| Agreement within ±2 mIU/mL of a PathyaHealth reference | UNVERIFIED — no approved tolerance document |
| Accuracy across the full dynamic range | UNVERIFIED — only 2 LH strips have range tests |
| Repeatability (same strip, multiple runs, identical result) | PARTIALLY VERIFIED — test_G20 passes |
| FSH accuracy | UNVERIFIED for exact values |

---

## Algorithm description

The LH measurement uses `Option A v4` (Reading Window Baseline, No R-peak Floor):

1. Image decoded and EXIF-transposed  
2. `extract_cassette()` extracts the cassette region (or falls back to original)  
3. Quality gate: brightness 30–230, contrast std > 15, Laplacian variance > 20  
4. Resize to 100×400 (direct stretch)  
5. Reading window extracted: rows 120–240 (25–60% of normalized height)  
6. C line located as darkest row in window rows 19–49 (ref_c=34, ±15px)  
7. Measurement positions: R = C_row + 23, T = C_row + 46  
8. Baseline from gap rows C+30 to C+36 (paper between R and T windows)  
9. Peak height = baseline − darkest_intensity (top-5-row average in ±7px window)  
10. T visibility: `raw_T_peak < 2.0` → `RD = 0` (Not Detected)  
11. `RD = raw_T_peak / raw_R_peak`  
12. `LH level = RD × 10.0` (mIU/mL); capped at 80  
13. `FSH level` = average of two estimates: `RD × 5.3` and `raw_T / C_peak × 142`

---

## To obtain actual numerical readings

Run from the `apps/ml-service` directory:

```powershell
python -m pytest tests/unit/test_color_detector.py::TestRealImages -v -s --capture=no
```

Add a temporary print to `color_detector.py` or use `--log-cli-level=INFO` to capture exact RD and hormone_level values.

Alternatively, use the reference comparison script if present:

```powershell
python scripts/e2e_reference_run.py 2>&1 | Tee-Object tests/test_reports/ref_readings.txt
```

---

## Known algorithm limitations

1. **No floor on R-peak**: if R is very faint, small noise causes large RD variance (documented in `_fsh_average_level` docstring)
2. **Fixed C-line search window**: if the cassette is rotated or the normalization step fails, C is found at the wrong position
3. **Fallback path**: if `extract_cassette` returns `fallback`, the original photo dimensions and proportions affect line positions
4. **No assay-specification validation**: the algorithm reads T/R ratios but does not verify which lines correspond to the printed C/R/T labels via text recognition

---

## Accuracy declaration

**This algorithm has NOT been validated against an approved PathyaHealth clinical reference.** Results shown are from engineering testing using broad concentration ranges. No MAE, RMSE, or clinical agreement claim is made.
