
import sys, os, json, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from app.models.color_detector import ColorDetector

det = ColorDetector()

strips = Path(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\Test Strips")
if not strips.exists():
    strips = Path(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service").parents[1] / "Test Strips"

# Nominal concentrations where available (mIU/mL) and assay type
KNOWN = {
    "LH30lvl.jpeg":       ("LH", 26.2),
    "LH60lvl.jpeg":       ("LH", 60.0),
    "LH80lvl.jpeg":       ("LH", 80.0),
    "LHNegativeLvl.jpeg": ("LH", None),
    "LH375Level.png":     ("LH", 37.5),
    "LH_sheet_150.png":   ("LH", 150.0),
    "LH_sheet_18.75.png": ("LH", 18.75),
    "LH_sheet_37.5.png":  ("LH", 37.5),
    "LH_sheet_4.68.png":  ("LH", 4.68),
    "LH_sheet_75.png":    ("LH", 75.0),
    "LH_sheet_9.375.png": ("LH", 9.375),
    "FSH1875level.jpeg":  ("FSH", 25.7),
    "FSH30lvl.jpeg":      ("FSH", 30.0),
    "FSH375level.jpeg":   ("FSH", 37.5),
    "FSH60lvl.jpeg":      ("FSH", 60.0),
    "FSH75level.jpeg":    ("FSH", 75.0),
}

results = []
print(f"{'File':<28} {'Type':<4} {'Nominal':>8} {'Measured':>9} {'Delta':>8} {'TestResult':<10} {'ErrorType'}")
print("-" * 90)

for name, (htype, nominal) in KNOWN.items():
    p = strips / name
    if not p.exists():
        print(f"{name:<28} {htype:<4} {'--':>8} {'FILE_NOT_FOUND':>9}")
        results.append({"name": name, "type": htype, "nominal": nominal, "measured": None,
                        "result": "FILE_NOT_FOUND", "error_type": None})
        continue
    r = det.analyze_image(p.read_bytes(), hormone_type=htype)
    measured = r.get("hormone_level")
    test_result = r.get("test_result", "?")
    error_type = r.get("error_type") or ""
    if nominal is not None and measured is not None:
        delta = measured - nominal
        print(f"{name:<28} {htype:<4} {nominal:>8.2f} {measured:>9.2f} {delta:>+8.2f}  {test_result:<10} {error_type}")
    else:
        print(f"{name:<28} {htype:<4} {str(nominal):>8} {str(measured):>9}   {'n/a':>7}  {test_result:<10} {error_type}")
    results.append({"name": name, "type": htype, "nominal": nominal,
                    "measured": measured, "result": test_result, "error_type": error_type})

# Statistics for cases with numeric nominal AND measured values
pairs_lh  = [(r["nominal"], r["measured"]) for r in results
             if r["type"]=="LH" and r["nominal"] is not None and r["measured"] is not None]
pairs_fsh = [(r["nominal"], r["measured"]) for r in results
             if r["type"]=="FSH" and r["nominal"] is not None and r["measured"] is not None]

def stats(pairs, label):
    if not pairs:
        print(f"\n{label}: no pairs"); return
    errors = [m - n for n, m in pairs]
    abs_e  = [abs(e) for e in errors]
    mae    = sum(abs_e) / len(abs_e)
    rmse   = math.sqrt(sum(e**2 for e in errors) / len(errors))
    bias   = sum(errors) / len(errors)
    max_e  = max(abs_e)
    print(f"\n{label} statistics (n={len(pairs)}):")
    print(f"  MAE   = {mae:.2f} mIU/mL")
    print(f"  RMSE  = {rmse:.2f} mIU/mL")
    print(f"  Bias  = {bias:+.2f} mIU/mL")
    print(f"  MaxAE = {max_e:.2f} mIU/mL")
    # Repeatability: re-run reference image 3 times
    print(f"  Tolerance note: ±2.0 mIU/mL is an EXPLORATORY engineering threshold.")
    print(f"  No PathyaHealth-approved clinical tolerance has been sighted.")

stats(pairs_lh,  "LH")
stats(pairs_fsh, "FSH")

# Repeatability on LH30lvl.jpeg (3 runs)
ref = strips / "LH30lvl.jpeg"
if ref.exists():
    raw = ref.read_bytes()
    reps = [det.analyze_image(raw, hormone_type="LH").get("hormone_level") for _ in range(3)]
    print(f"\nRepeatability LH30lvl.jpeg (n=3): {reps}")
    if all(v is not None for v in reps):
        mean_r = sum(reps)/3
        cv = math.sqrt(sum((v-mean_r)**2 for v in reps)/3) / mean_r * 100 if mean_r else 0
        print(f"  Mean={mean_r:.2f}  SD={math.sqrt(sum((v-mean_r)**2 for v in reps)/3):.4f}  CV={cv:.2f}%")
