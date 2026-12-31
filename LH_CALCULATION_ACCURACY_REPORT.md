# CycleIQ LH Calculation Accuracy Report

Baseline: cycleiq-ml-service HEAD `835308a`; cycleiq-web HEAD `c63ec91`.
Status of this report: **quantitative accuracy UNVERIFIED** — see "Evidence available".

## Measurement chain (verified by code inspection)

1. Upload → decode (EXIF transpose, ≤25 MP) → `extract_cassette` (passthrough / extracted /
   fallback; extracted crops are control-line-anchored) → quality gate → resize to 100×400.
2. `_extract_three_lines` (Option A v4): reading window rows 120–240; C located as darkest row
   in rows 19–49 of the window; R = C+23 ±7, T = C+46 ±7; baseline = median gap paper rows
   C+30..C+36; measurement columns adaptively narrowed around the C-line column run; per-line
   darkness = baseline − mean(top-5 darkest rows).
3. Relative darkness: RD = raw T peak / raw R peak; T peak < 2.0 ⇒ RD = 0 (Not Detected).
4. LH level = RD × 10 (mIU/mL), rounded to 1 decimal; >80 capped at 80.0 with range ">80";
   RD < 1.0 ⇒ level null ("Not Detected"). Confidence = quality_score × 0.90.
5. FSH level = average of (RD × 5.3) and (T/C peak × 142), each capped at 80.
6. Gates preceding calculation: image quality, three-line detection, control-line presence,
   strict gate (brightness/saturation, blur bands, window glare/shadow, left C/R/T label ink
   and order, aspect/tilt/flip, calibration presence). Any failure returns hormone_level=null.

## Evidence available

- Reference strip images: **absent** from both repositories (only `assets/cassette_lh.png`,
  `assets/cassette_fsh.png` template graphics exist, frontend-side).
- Verified reference concentrations: **absent**. Two values are mentioned only inside code
  comments/docstrings: LH30lvl.jpeg ≈ 26.2 mIU/mL and FSH1875level.jpeg ≈ 25.7 mIU/mL,
  described as the two captures the gate thresholds were fitted on. The FSH T/C scale 142 is
  described as fitted on 10 strips that are not in the repositories.
- Approved PathyaHealth tolerance: **not documented** anywhere in either repository. The
  backend test deliverables reference a ±2.0 mIU/mL tolerance for two samples only (tests
  E013/E014), which is an engineering choice, not an approved clinical tolerance.
- Executed measurement runs: **none in this session** (terminal blocked); no committed logs.

## Consequences

- MAE, RMSE, max error, bias and repeatability for LH **cannot be computed** from available
  evidence. Any numeric claim of agreement with PathyaHealth reference outputs would be
  fabricated.
- The only defensible quantitative statements are structural: the mapping is a monotone,
  origin-anchored linear transform (RD × 10 for LH) between a line-darkness ratio and
  mIU/mL, validated (per in-code provenance notes) against at most two labelled captures,
  with the "Not Detected" boundary at RD < 1.0 and the display cap at 80 mIU/mL.
- Known accuracy risks visible in code, to be quantified once reference data exists:
  - Baseline and peak measurement are row-mean based; uneven illumination across the
    measurement columns shifts RD proportionally (no per-column normalization beyond the
    adaptive column run).
  - R-peak is unfloored; a faint R line (noted in code as typical on FSH cassettes)
    amplifies RD swings; LH relies on R being well printed.
  - C-anchored offsets (+23/+46 rows) assume the physical cassette layout; extractor
    anchoring clamps shifts to ±5% of height.
  - Frontend JPEG re-encode at q=0.88 and ≤800 px precedes backend measurement; the effect
    on RD is unmeasured.
  - Confidence is derived purely from the 3-check quality score (brightness/contrast/Laplacian),
    not from measurement repeatability; it must not be interpreted as clinical confidence.

## Required inputs to close this report

1. The Test Strips dataset with per-image verified LH concentrations and units.
2. A written approved tolerance (absolute and/or percentage) from PathyaHealth.
3. Executable environment (trusted workspace) to run original vs updated algorithm on the
   same images and emit per-image outputs, errors, MAE/RMSE/max/bias, and repeatability
   (repeat captures of the same strip).
