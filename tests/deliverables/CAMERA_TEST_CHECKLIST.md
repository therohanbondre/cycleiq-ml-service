# CycleIQ — Physical Camera Test Checklist
*All tests below are NOT_EXECUTED until physically performed.*

## Equipment Required
- LH cassette(s) — at least 3 at different signal levels
- FSH cassette(s) — at least 3 at different signal levels
- Android phone with Chrome (latest)
- iPhone with Safari (latest)
- Desktop Chrome / Edge / Firefox
- Different backgrounds (white, dark, patterned, wooden)
- Light sources: natural sunlight, fluorescent, incandescent, torch

---

## PHY-01: Rear camera startup — Android Chrome
Steps: Open scanner → Grant camera permission → Verify camera feed visible
Expected: Camera initializes; "Place the cassette inside the outline" shown
Status: NOT_EXECUTED

## PHY-02: Camera permission denied — Android
Steps: Deny camera when prompted → Observe error
Expected: "Camera permission denied — tap the camera icon in your browser bar"
Status: NOT_EXECUTED

## PHY-03: Camera unavailable (another app using it) — Android
Steps: Open video call → switch to CycleIQ → attempt camera
Expected: "Camera is in use by another app — close it and try again"
Status: NOT_EXECUTED

## PHY-04: Camera startup — iOS Safari
Steps: Open scanner on iPhone → Approve camera → Verify feed
Expected: Camera visible; guide outline drawn correctly
Status: NOT_EXECUTED

## PHY-05: Landscape mode — Android
Steps: Rotate phone to landscape → Observe guide
Expected: Guide outline redraws; alignment detection continues
Status: NOT_EXECUTED

## PHY-06: Portrait mode scan — Android (baseline)
Steps: Hold phone upright → Scan LH cassette → Verify result
Expected: VALID result with correct LH level
Status: NOT_EXECUTED

## PHY-07: Browser refresh during scan — Android
Steps: Start scan → Refresh browser → Restart scan
Expected: Camera restarts; no previous result shown
Status: NOT_EXECUTED

## PHY-08: Browser backgrounded then foregrounded
Steps: Start scan → Home button → Return to browser → Observe
Expected: Camera resumes or shows reconnect message
Status: NOT_EXECUTED

---

## PHY-09: LH cassette — white background — normal lighting
Steps: LH cassette on white desk, indoor lighting, hold steady
Expected: 15 stable frames → scan line → VALID LH result
Status: NOT_EXECUTED

## PHY-10: LH cassette — dark background
Steps: LH cassette on black surface
Expected: Cassette detected; correct result
Status: NOT_EXECUTED

## PHY-11: FSH cassette — FSH scanner — white background
Steps: Open FSH scanner → Scan FSH cassette
Expected: VALID FSH result
Status: NOT_EXECUTED

## PHY-12: LH cassette in FSH scanner
Steps: Open FSH scanner → Hold LH cassette
Expected: "LH test detected. Please open the LH scanner." OR passes to backend which may still produce result
Status: NOT_EXECUTED

## PHY-13: FSH cassette in LH scanner
Steps: Open LH scanner → Hold FSH cassette
Expected: "FSH test detected. Please open the FSH scanner." OR passes to backend
Status: NOT_EXECUTED

## PHY-14: Upside-down cassette
Steps: Hold cassette with S well at top
Expected: "Incorrect strip orientation — the S well should be at the bottom"
Status: NOT_EXECUTED

## PHY-15: Sideways cassette (horizontal orientation)
Steps: Hold cassette horizontally
Expected: "Strip is horizontal — rotate it so it stands upright"
Status: NOT_EXECUTED

---

## PHY-16: Stability requirement — move cassette during hold
Steps: Slowly move cassette during STABILIZING phase
Expected: Stability resets to 0%; "Hold still"
Status: NOT_EXECUTED

## PHY-17: Stability requirement — hold perfectly still
Steps: Rest cassette on stable surface under guide
Expected: Progress reaches 100% → scan line triggers
Status: NOT_EXECUTED

## PHY-18: Capture in poor lighting (too dark)
Steps: Turn off all lights → attempt scan
Expected: "Too dark — improve lighting" before capture
Status: NOT_EXECUTED

## PHY-19: Capture in direct sunlight (too bright)
Steps: Hold cassette in bright direct sunlight
Expected: "Too bright — reduce direct lighting" before capture
Status: NOT_EXECUTED

## PHY-20: Flash reflection on reading window
Steps: Enable phone flash → scan at angle causing reflection
Expected: Either rejected (too bright) or handled gracefully
Status: NOT_EXECUTED

---

## PHY-21: LH cassette — high signal level
Expected: VALID; hormone_level in upper range
Status: NOT_EXECUTED

## PHY-22: LH cassette — low signal level (near surge baseline)
Expected: VALID; hormone_level in lower range
Status: NOT_EXECUTED

## PHY-23: LH cassette — post-surge (very high level)
Expected: VALID; hormone_level in ">60" range
Status: NOT_EXECUTED

## PHY-24: Cassette partially outside guide — right edge
Steps: Slide cassette so right 20% is outside guide
Expected: "Right edge missing — move strip left"
Status: NOT_EXECUTED

## PHY-25: Cassette too close (too large)
Steps: Hold cassette 5cm from phone
Expected: Alignment rejected — coverage too large
Status: NOT_EXECUTED

## PHY-26: Cassette too far (too small)
Steps: Hold cassette 50cm from phone
Expected: Alignment rejected — no cassette detected
Status: NOT_EXECUTED

---

## PHY-27: Finger partially covering cassette corner
Expected: Corner check fails → "Complete strip not visible"
Status: NOT_EXECUTED

## PHY-28: Finger covering reading window
Expected: Backend returns INVALID (line detection failure)
Status: NOT_EXECUTED

## PHY-29: Gallery upload — LH image
Steps: Tap gallery icon → Select LH photo → Tap capture
Expected: Validation runs → VALID result
Status: NOT_EXECUTED

## PHY-30: Gallery upload — blurry photo
Steps: Select known-blurry photo → Tap capture
Expected: "Image too blurry" rejection
Status: NOT_EXECUTED

## PHY-31: Retake after capture
Steps: Capture → See result → Tap Retake → Scan again
Expected: Previous result cleared; fresh scan initiated
Status: NOT_EXECUTED

## PHY-32: Alternating LH → FSH → LH scans
Expected: Each scan shows correct type and independent result
Status: NOT_EXECUTED

## PHY-33: Backend cold start
Steps: Wait 20+ minutes → scan LH cassette
Expected: Loading shown; result appears within 60s or timeout message
Status: NOT_EXECUTED

## PHY-34: Scan during network interruption
Steps: Turn off Wi-Fi mid-analysis
Expected: "Cannot reach evaluation server — check your connection"
Status: NOT_EXECUTED

## PHY-35: End-to-end time measurement
Steps: Time from "Perfect Alignment!" to result displayed
Expected: ≤ 5 seconds on warm server with good connection
Status: NOT_EXECUTED
