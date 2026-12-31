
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
