
import sys, os, json, math, time
sys.path.insert(0, r'C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\apps\ml-service')
from pathlib import Path
from app.models.color_detector import ColorDetector
det = ColorDetector()
STRIPS = Path(r'C:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\Test Strips')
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
rows = []
print(f"{'File':<28} {'Type':<4} {'Nominal':>8} {'Measured':>9} {'Delta':>8} {'TestResult':<10} {'ErrorType'}")
print("-" * 85)
for name, (htype, nominal) in KNOWN.items():
    p = STRIPS / name
    if not p.exists():
        print(f"{name:<28} FILE_NOT_FOUND"); rows.append({"name":name,"found":False}); continue
    t0 = time.perf_counter()
    r = det.analyze_image(p.read_bytes(), hormone_type=htype)
    ms = round((time.perf_counter()-t0)*1000)
    measured = r.get("hormone_level")
    test_result = r.get("test_result","?")
    error_type = r.get("error_type") or ""
    debug = r.get("debug") or {}
    rd = debug.get("relative_darkness")
    if nominal is not None and measured is not None:
        delta = measured - nominal
        print(f"{name:<28} {htype:<4} {nominal:>8.2f} {measured:>9.2f} {delta:>+8.2f}  {test_result:<10} {error_type}  ({ms}ms)")
    else:
        print(f"{name:<28} {htype:<4} {str(nominal):>8} {str(measured):>9}   {'n/a':>7}  {test_result:<10} {error_type}  ({ms}ms)")
    rows.append({"name":name,"type":htype,"nominal":nominal,"measured":measured,
                 "result":test_result,"error_type":error_type,"ms":ms,"rd":rd})

# stats
def stats(pairs, label):
    if not pairs: print(f"{label}: no pairs"); return
    errors = [m-n for n,m in pairs]
    abs_e = [abs(e) for e in errors]
    mae = sum(abs_e)/len(abs_e)
    rmse = math.sqrt(sum(e**2 for e in errors)/len(errors))
    bias = sum(errors)/len(errors)
    max_e = max(abs_e)
    min_e = min(abs_e)
    std = math.sqrt(sum((e-bias)**2 for e in errors)/len(errors))
    print(f"\n{label} (n={len(pairs)}): MAE={mae:.2f}  RMSE={rmse:.2f}  Bias={bias:+.2f}  MaxAE={max_e:.2f}  MinAE={min_e:.2f}  StdErr={std:.2f}")

lh_pairs = [(r["nominal"],r["measured"]) for r in rows if r.get("type")=="LH" and r.get("nominal") is not None and r.get("measured") is not None]
fsh_pairs = [(r["nominal"],r["measured"]) for r in rows if r.get("type")=="FSH" and r.get("nominal") is not None and r.get("measured") is not None]
stats(lh_pairs, "LH")
stats(fsh_pairs, "FSH")

# Signal details for LH30 and FSH1875
for name in ["LH30lvl.jpeg", "FSH1875level.jpeg", "LH375Level.png", "LH_sheet_150.png"]:
    p = STRIPS / name
    if not p.exists(): continue
    htype = KNOWN[name][0]
    r = det.analyze_image(p.read_bytes(), hormone_type=htype)
    d = r.get("debug") or {}
    print(f"\nSignal detail [{name}]:")
    for k in ["relative_darkness","test_line_peak_height","reference_line_peak_height",
              "control_line_peak_height","test_line_darkness","reference_line_darkness","control_line_darkness"]:
        if k in d: print(f"  {k}: {d[k]}")

# Repeatability on LH30
p30 = STRIPS / "LH30lvl.jpeg"
if p30.exists():
    reps = [det.analyze_image(p30.read_bytes(), hormone_type="LH").get("hormone_level") for _ in range(5)]
    print(f"\nRepeatability LH30 (n=5): {reps}")
    if all(v is not None for v in reps):
        mean_r = sum(reps)/5
        sd = math.sqrt(sum((v-mean_r)**2 for v in reps)/5)
        cv = sd/mean_r*100 if mean_r else 0
        print(f"  Mean={mean_r:.2f}  SD={sd:.4f}  CV={cv:.2f}%")

print("\nDONE")
