# CycleIQ — Scanner State & Event Transitions

## Live alignment loop (per animation frame)
`scanner-state.js::strictValidateFrame` runs the mandatory chain in order and
emits exactly one event code on the first failing condition:

```
CAMERA_INITIALIZING            (video not ready)
 → IMAGE_TOO_DARK / IMAGE_TOO_BRIGHT / IMAGE_BLURRY   (brightness + blur gate)
 → NO_CASSETTE / EXCESSIVE_BACKGROUND                 (presence gate)
 → OUTSIDE_GUIDE                                      (4 edges)
 → INCOMPLETE_CASSETTE                                 (4 corners)
 → INVALID_ORIENTATION                                (inverted / sideways)
 → CRT_NOT_VISIBLE                                    (left labels + right LH label ink)
 → GLARE_DETECTED / SHADOW_DETECTED / READING_WINDOW_NOT_VISIBLE  (window light)
 → WRONG_TEST_TYPE_FSH / WRONG_TEST_TYPE_LH / UNKNOWN_TEST_TYPE /
   CLASSIFICATION_CONFLICT / TEST_LABEL_UNREADABLE     (strict type gate)
 → MOTION_BLUR                                        (stability reset)
 → STABILIZING  (10 consecutive frames AND 750 ms)
 → READY_TO_CAPTURE  (capture permission granted; guide turns green)
```

Any failure revokes `window.__cycleIQCaptureAllowed` immediately (UI debounce
never delays this), disables the capture button, and routes its event code to
`updateScannerStatus()`, which renders title/message/icon/colour/action.

## Capture → result pipeline (`app.js::executeCaptureAndAnalyse`)
```
CAPTURING
 → IMAGE_CAPTURED            (frame frozen to canvas)
 → CAPTURE_VALIDATING        (frontend validateCapturedImage gate)
     ├─ CAPTURE_VALIDATION_FAILED → terminal (Retake)
     └─ IMAGE_PREPROCESSING (resize + JPEG encode)
 → UPLOADING                (fetch dispatch)
 → BACKEND_PROCESSING       (honest single-response stage; no fabricated
                            SIGNAL_MEASUREMENT / CALCULATING_RESULT events)
 → [ANALYSIS_WAIT_5S → 15S → 30S]  (elapsed-time UX thresholds)
 → RESULT_READY             (VALID backend result auto-displayed)
   or terminal failure event:
     NETWORK_OFFLINE | API_TIMEOUT | BACKEND_UNAVAILABLE |
     CAPTURE_FAILED | SIGNAL_MEASUREMENT_FAILED |
     CALIBRATION_UNAVAILABLE | INVALID_API_RESPONSE
```

Terminal failure events map `error_type` through
`CYCLEIQ_BACKEND_ERROR_TO_EVENT` so an invalid analysis can never render as a
hormone reading. Cancel emits `ANALYSIS_CANCELLED`, aborts the controller and
invalidates the scan ID; late responses are discarded via the `__stale` guard.

## Priority algorithm
`EVENT_PRIORITY` is an ordered array; `eventPriority(code)` returns its index
(unknown codes rank last). When several conditions fail in one frame the
scanner-state chain already stops at the first mandatory failure in pipeline
order, and `resolvePrimaryEvent(codes)` additionally resolves any list of
simultaneous codes by ascending index. Confirmed wrong test type therefore
outranks correctable quality warnings. All simultaneous failures are retained
in the manager (`mgr.failures`) for debugging while exactly one primary
instruction is shown.

## Colour semantics
grey = camera inactive/initializing/cancelled; orange = correctable alignment
or lighting/blur guidance; red = mandatory validation failure, wrong type,
invalid assay, analysis failure; green = all-pass ready state and validated
result; purple = capture/upload/analyse processing. Colour is always paired
with an icon and explicit text.
