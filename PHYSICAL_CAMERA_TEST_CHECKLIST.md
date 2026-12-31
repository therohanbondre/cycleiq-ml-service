# CycleIQ — Physical Camera Test Checklist

**Status: NOT_EXECUTED** — All items require an actual mobile device with camera access.  
No physical camera tests can be marked PASS unless executed on a real device.

## Device Requirements
- Android or iOS smartphone with rear camera
- Browser: Chrome (Android) or Safari (iOS)
- Camera permission must be granted
- Backend URL: https://cycleiq-ml-service-1.onrender.com (may be asleep on Render free tier — first request may take 30–60s)

## Setup
1. Open `index.html` served from a local server or deployed URL (must be HTTPS for camera on mobile)
2. Allow camera permission when prompted
3. Have LH and FSH test strips from PathyaHealth kit available
4. Use natural daylight or consistent indoor lighting

---

## Section 1: Application Startup (5 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-001 | Open app — camera starts automatically | Camera preview visible within 2 seconds | | NOT_EXECUTED |
| PHY-002 | Rear camera used on mobile | Rear-facing view shown (not selfie) | | NOT_EXECUTED |
| PHY-003 | Capture button is visibly disabled | Button appears greyed/disabled | | NOT_EXECUTED |
| PHY-004 | Status bar shows "Starting camera..." | Correct initializing text | | NOT_EXECUTED |
| PHY-005 | No backend error on startup | App loads without error toast | | NOT_EXECUTED |

## Section 2: No Cassette Scanning (3 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-006 | Point camera at empty surface | "Place your LH strip inside the guide" message | | NOT_EXECUTED |
| PHY-007 | Capture button remains disabled | Button not tappable | | NOT_EXECUTED |
| PHY-008 | Guide outline colour is grey/neutral | No green guide | | NOT_EXECUTED |

## Section 3: Cassette Alignment (5 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-009 | LH strip partially inside guide | Orange guide + position instruction | | NOT_EXECUTED |
| PHY-010 | LH strip fully inside guide (10 frames) | Green guide + "Perfect Alignment!" | | NOT_EXECUTED |
| PHY-011 | Capture button enables after 10 valid frames | Button becomes tappable | | NOT_EXECUTED |
| PHY-012 | Move strip out of guide — capture immediately disabled | Button re-disables | | NOT_EXECUTED |
| PHY-013 | Strip back in guide — recounts stability | Must reach 10 frames again | | NOT_EXECUTED |

## Section 4: Brightness Rejection (4 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-014 | Cover camera with hand | "Move to a well-lit area" or too dark message | | NOT_EXECUTED |
| PHY-015 | Shine bright torch on strip | "Reduce the lighting or turn off the flash" | | NOT_EXECUTED |
| PHY-016 | Enable flash (flash button) | Brightness guidance if overexposed | | NOT_EXECUTED |
| PHY-017 | Normal room lighting | Passes brightness check | | NOT_EXECUTED |

## Section 5: Blur Rejection (3 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-018 | Move camera quickly while strip in guide | "Hold your phone steady and allow the camera to focus" | | NOT_EXECUTED |
| PHY-019 | Hold camera very close (macro, out of focus) | Blur rejection message | | NOT_EXECUTED |
| PHY-020 | Hold camera steady — autofocus acquires | Blur check passes | | NOT_EXECUTED |

## Section 6: C/R/T Visibility (3 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-021 | Cover C/R/T labels with finger | "Ensure C, R and T are clearly visible" | | NOT_EXECUTED |
| PHY-022 | Correct orientation C/R/T visible | CRT check passes | | NOT_EXECUTED |
| PHY-023 | Strip upside down | "Rotate the strip into the correct position" | | NOT_EXECUTED |

## Section 7: Orientation Rejection (2 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-024 | LH strip upside down (S well at top) | Orientation rejection message | | NOT_EXECUTED |
| PHY-025 | LH strip sideways | Orientation or containment rejection | | NOT_EXECUTED |

## Section 8: LH/FSH Type Rejection (3 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-026 | FSH strip in LH scanner mode | "FSH test strip detected. Please switch to the FSH scanner." | | NOT_EXECUTED |
| PHY-027 | LH strip in FSH scanner mode | "LH test strip detected. Please switch to the LH scanner." | | NOT_EXECUTED |
| PHY-028 | LH strip in LH scanner mode | No type rejection; proceeds to stability | | NOT_EXECUTED |

## Section 9: Full Capture and Analysis (5 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-029 | Tap capture on valid LH strip | Scan line sweeps; image captured | | NOT_EXECUTED |
| PHY-030 | Analysis overlay appears | "Analysing your LH test" shown | | NOT_EXECUTED |
| PHY-031 | LH result returned (LH30lvl level) | Numerical mIU/mL value shown | | NOT_EXECUTED |
| PHY-032 | Invalid image rejected (captured blurry frame) | "Unable to analyse the image. Please retry." | | NOT_EXECUTED |
| PHY-033 | Retake button returns to scanner | Scanner restarts correctly | | NOT_EXECUTED |

## Section 10: LH/FSH Switch (2 tests)

| ID | Test | Expected | Actual | PASS/FAIL |
|---|---|---|---|---|
| PHY-034 | Tap LH⇄FSH button | Scanner switches to FSH mode | | NOT_EXECUTED |
| PHY-035 | FSH strip in FSH mode gives result | FSH analysis result returned | | NOT_EXECUTED |

---

## Instructions for Executing Tests

1. Trust the workspace folder in Kiro IDE (or reopen the workspace root correctly) to unblock the terminal
2. Start the backend: `cd ml-service && uvicorn app.main:app --host 0.0.0.0 --port 8000`
3. Serve frontend: `cd cycleiq-web && python -m http.server 3000` or use VS Code Live Server
4. Open `http://localhost:3000` on mobile via local network, or deploy to Vercel and use HTTPS
5. For each test: perform the physical action, observe the app, record actual vs expected
6. Record pass/fail and any console logs (open DevTools remote inspector)

## Known Limitations for Physical Testing
- Backend cold start on Render free tier may take 30-60 seconds (use retry function)
- NCC type identification requires loaded reference templates; first scan may misclassify
- Corner-patch movement detection may not catch very rapid subtle shifts
- Results accuracy cannot be verified without an approved tolerance document
