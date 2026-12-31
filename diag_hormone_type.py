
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
