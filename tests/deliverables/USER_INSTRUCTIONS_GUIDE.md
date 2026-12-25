# CycleIQ — User Instructions Guide

## What you will see
The bottom status panel always tells you the current state, why capture is
available or disabled, and the single most useful next action. The rectangle
around the scanning area changes colour with the state and every state also
shows an icon and text.

## During scanning
- **Starting camera...** — wait a moment while the camera prepares.
- **Camera access required** — allow camera access in your browser settings,
  then return to the scanner.
- **Camera unavailable** — make sure the camera is connected and not used by
  another application, then retry.
- **Position your test strip** — place the complete strip inside the rectangle.
- **Strip not fully visible / Incorrect alignment** — move the phone back (or
  re-centre) until all four corners sit inside the rectangle.
- **Incorrect strip orientation** — rotate the strip so C, R and T are on the
  left and the printed test label is on the right.
- **Image is blurry / Camera movement detected** — hold the phone still and
  let the camera focus.
- **Too much brightness / Insufficient lighting / Reflection detected /
  Shadow detected** — adjust lighting, angle or flash as instructed.
- **C/R/T markings not visible** — keep the printed C, R and T markings
  visible on the left side.
- **FSH test strip detected (or LH test strip detected)** — you are in the
  other scanner. Use the Switch scanner action shown on the panel.
- **Unrecognized test strip / Unable to verify test type** — use a supported
  CycleIQ strip and keep its printed label visible, then reposition and scan.
- **Almost ready!** — hold still while the strip is verified.
- **Perfect Alignment!** — every mandatory check has passed; tap the capture
  button.

## After you tap Capture
Capturing → Image captured → Verifying captured image → Preparing your image
→ Uploading → **Analysing your test strip...** — keep the screen open. Because
the analysis service returns a single result, the app shows this one honest
processing stage rather than pretending to know internal backend steps.

If analysis is slow you will see, in order:
- *Please wait — your test is being analysed.*
- *This is taking longer than usual — keep this screen open.*
- *Still processing your test — you may cancel if needed.*
- After the request deadline: *Analysis timed out* with **Retry** and
  **Retake** actions. Retry resubmits your already-validated image; Retake
  starts a fresh scanning session.

Failures explain themselves: no internet connection, service temporarily
unavailable, captured image not suitable, unable to read test signals, unable
to calculate result, or unable to retrieve a result. A failed analysis never
displays a hormone number — the result screen shows the actual failure and a
Retake action.

## Help screen
Ten steps: flat non-reflective surface → even lighting → complete strip
inside the guide → C, R, T on the left → LH/FSH Test label on the right →
avoid glare and shadows → hold the phone steady → wait for the green
indicator → tap Capture → wait for the analysis to complete. Kit-specific
reading-time instructions come from your PathyaHealth test kit packaging; the
app intentionally does not invent timing guidance.

## Accessibility
Status changes are announced politely through an aria-live status region;
colour is never the only signal (icon + text accompany every state); buttons
carry aria-labels; text contrast and sizes are tuned for small screens.
