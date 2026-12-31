"""
Runtime test runner — executes the full CycleIQ test suite and writes results.
Run from ml-service root: python run_tests.py
"""
import subprocess
import sys
import os

ROOT = os.path.dirname(os.path.abspath(__file__))

def run(cmd, outfile):
    result = subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True, timeout=600
    )
    combined = result.stdout + result.stderr
    with open(outfile, "w", encoding="utf-8") as f:
        f.write(combined)
    print(f"Written: {outfile}  (exit={result.returncode})")
    return result.returncode, combined

# 1. Full pytest: tests/ + tests/unit/
rc1, out1 = run(
    [sys.executable, "-m", "pytest",
     "tests", "tests/unit",
     "-v", "--tb=long", "--no-header",
     "--junit-xml=PYTHON_FINAL_RUNTIME_RESULTS.xml"],
    "PYTHON_FINAL_RUNTIME_RESULTS.txt"
)

# 2. Diagnostic: RGB/BGR channel values + extraction on synthetic images
diag_script = r"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import cv2
from app.models.cassette_extractor import extract_cassette, _whiteness

out = []

def w(msg): out.append(msg)

w("=" * 70)
w("SECTION 1: RGB/BGR channel handling verification")
w("=" * 70)

# Test pixel: (160,60,80) RGB as used in fixed _bg_cassette_rgb
rgb_pixel = np.array([[[160, 60, 80]]], dtype=np.uint8)  # 1x1 RGB
bgr_pixel = cv2.cvtColor(rgb_pixel, cv2.COLOR_RGB2BGR)
w(f"RGB input (160,60,80): {rgb_pixel[0,0].tolist()}")
w(f"After RGB->BGR:        {bgr_pixel[0,0].tolist()}  (B={bgr_pixel[0,0,0]} G={bgr_pixel[0,0,1]} R={bgr_pixel[0,0,2]})")

# Whiteness of each pixel type
def pixel_whiteness(rgb_val):
    px = np.array([[rgb_val]], dtype=np.uint8)
    return float(_whiteness(px)[0,0])

old_line_rgb = (60, 60, 160)   # old: reversed (160,60,60) stored as BGR (60,60,160)
new_line_rgb = (160, 60, 80)   # new: reversed to BGR (80,60,160)
bg_rgb = (80, 80, 80)
cassette_rgb = (220, 220, 220)

w(f"\nWhiteness values (L - 2*chroma in Lab space):")
w(f"  Background (80,80,80) RGB:    whiteness = {pixel_whiteness(bg_rgb):.1f}")
w(f"  Cassette  (220,220,220) RGB:  whiteness = {pixel_whiteness(cassette_rgb):.1f}")
w(f"  Old line   BGR(60,60,160):    whiteness = {pixel_whiteness(old_line_rgb):.1f}  [BLUE - fragments blob]")
w(f"  New line   BGR(80,60,160):    whiteness = {pixel_whiteness(new_line_rgb):.1f}  [PINK - moderate chroma]")

# Verify line_color reversal in _bg_cassette_rgb
line_color_param = (160, 60, 80)  # the new default line_color (RGB)
bgr_stored = tuple(c for c in line_color_param[::-1])
w(f"\n_bg_cassette_rgb line_color=(160,60,80) -> reversed BGR: {bgr_stored}")
w(f"  This BGR value read as RGB is: ({bgr_stored[2]},{bgr_stored[1]},{bgr_stored[0]})")
w(f"  Whiteness of BGR({bgr_stored}): {pixel_whiteness((bgr_stored[2],bgr_stored[1],bgr_stored[0])):.1f}")

w("\n" + "=" * 70)
w("SECTION 2: Cassette extraction on synthetic images")
w("=" * 70)

rng = np.random.default_rng(42)

def make_cassette_image(size=(400,116), noise=0, line_rows=1, line_color_rgb=(160,60,80),
                        uniform_cassette=False):
    h, w = size
    bgr = np.full((h, w, 3), (80,80,80), dtype=np.uint8)
    y1, y2 = int(h*0.03), int(h*0.97)
    x1, x2 = int(w*0.03), int(w*0.97)
    if uniform_cassette or noise == 0:
        bgr[y1:y2, x1:x2] = (220,220,220)
    else:
        base = np.full((y2-y1,x2-x1,3), 220, dtype=np.int16)
        n = rng.integers(-noise, noise+1, base.shape, dtype=np.int16)
        bgr[y1:y2, x1:x2] = np.clip(base + n, 0, 255).astype(np.uint8)
    c_row = y1 + int(0.40*(y2-y1))
    bgr_line = tuple(c for c in line_color_rgb[::-1])
    bgr[c_row:c_row+line_rows, x1+10:x2-10] = bgr_line
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

cases = [
    ("Uniform, no noise, 4-row blue line (original broken)", 0, 4, (60,60,160), True),
    ("Noisy (±6), 1-row pink line (new fix)",               6, 1, (160,60,80),  False),
    ("Noisy (±6), 4-row pink line",                        6, 4, (160,60,80),  False),
    ("Noisy (±6), 1-row blue line",                        6, 1, (60,60,160),  False),
    ("Uniform, no noise, 1-row pink line",                  0, 1, (160,60,80),  True),
    ("Uniform, no noise, no line at all",                   0, 0, (160,60,80),  True),
]

for desc, noise, lrows, lcol, unif in cases:
    rgb = make_cassette_image(noise=noise, line_rows=lrows, line_color_rgb=lcol, uniform_cassette=unif)
    res = extract_cassette(rgb)
    w(f"\n  [{desc}]")
    w(f"    status={res.status!r}  reason={res.reason!r}")
    w(f"    aspect={res.aspect}  area_frac={res.area_fraction}")

w("\n" + "=" * 70)
w("SECTION 3: Actual PathyaHealth reference strip extraction")
w("=" * 70)

from pathlib import Path
strips = Path(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Project Test Strip Analyser\Project Test Strip Analyser\Test Strips")
if not strips.exists():
    strips = Path(r"c:\Users\Lenovo\Documents\PathyaHealth 2\Sample code by Claude\ml-service").parents[1] / "Test Strips"

images = sorted(strips.glob("*.jpeg")) + sorted(strips.glob("*.png"))
w(f"Found {len(images)} images in: {strips}")
for img_path in images:
    import io
    from PIL import Image, ImageOps
    raw = img_path.read_bytes()
    with Image.open(io.BytesIO(raw)) as im:
        image = ImageOps.exif_transpose(im).convert("RGB")
        arr = np.array(image, dtype=np.uint8)
    res = extract_cassette(arr)
    w(f"  {img_path.name:30s}  status={res.status!r}  aspect={res.aspect}  area_frac={res.area_fraction}  reason={res.reason!r}")

print('\n'.join(out))
"""

with open(os.path.join(ROOT, "diag_extraction.py"), "w", encoding="utf-8") as f:
    f.write(diag_script)

rc2, out2 = run(
    [sys.executable, os.path.join(ROOT, "diag_extraction.py")],
    "CASSETTE_EXTRACTION_RUNTIME_DIAG.txt"
)

# 3. Full reference strip analysis
strip_script = r"""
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
"""

with open(os.path.join(ROOT, "diag_strips.py"), "w", encoding="utf-8") as f:
    f.write(strip_script)

rc3, out3 = run(
    [sys.executable, os.path.join(ROOT, "diag_strips.py")],
    "STRIP_ANALYSIS_RUNTIME.txt"
)

# 4. Hormone-type handling: test every edge case directly
ht_script = r"""
import sys, os, asyncio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from io import BytesIO
import numpy as np
import cv2
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile
from app import main
from app.models.color_detector import ColorDetector

main.color_detector = ColorDetector()

def upload(data, ct="image/png"):
    return UploadFile(filename="x", file=BytesIO(data),
                      headers=Headers({"content-type": ct}))

def encode_png(arr):
    _, buf = cv2.imencode(".png", arr)
    return buf.tobytes()

strip = encode_png(np.full((400, 100, 3), 180, np.uint8))

cases = [
    ("LH",           strip, 200),
    ("FSH",          strip, 200),
    ("lh",           strip, 200),
    ("fsh",          strip, 200),
    ("  LH  ",       strip, 200),
    ("  FSH  ",      strip, 200),
    ("UNKNOWN",      strip, 400),
    ("",             strip, 400),
    ("   ",          strip, 400),
    ("XYZ",          strip, 400),
    ("LHFSH",        strip, 400),
    ("PROGESTERONE", strip, 400),
    ("0",            strip, 400),
    ("LH\nFSH",      strip, 400),
]

print(f"{'hormone_type':<20} {'expected':>8} {'actual':>8} {'PASS/FAIL'}")
print("-" * 50)
all_pass = True
for ht, img, expected in cases:
    try:
        r = asyncio.run(main.analyze_test_strip(upload(img), ht))
        actual = 200
    except HTTPException as e:
        actual = e.status_code
    except Exception as e:
        actual = f"ERR:{type(e).__name__}"
    ok = "PASS" if actual == expected else "FAIL"
    if ok == "FAIL": all_pass = False
    print(f"{repr(ht):<20} {expected:>8} {str(actual):>8} {ok}")

print(f"\nOverall: {'ALL PASS' if all_pass else 'FAILURES PRESENT'}")
"""

with open(os.path.join(ROOT, "diag_hormone_type.py"), "w", encoding="utf-8") as f:
    f.write(ht_script)

rc4, out4 = run(
    [sys.executable, os.path.join(ROOT, "diag_hormone_type.py")],
    "HORMONE_TYPE_RUNTIME_DIAG.txt"
)

print(f"\nAll done. Exit codes: pytest={rc1} extraction={rc2} strips={rc3} ht={rc4}")
