# CycleIQ Camera — Manual Test Checklist (to execute on real devices)

Baseline: cycleiq-web HEAD `c63ec91` (frontend), cycleiq-ml-service HEAD `835308a` (backend).
No physical-camera test in this checklist has been executed. Record actual results, device,
browser and build URL next to each line; leave unchecked items as NOT EXECUTED.

Environment note observed during the static audit: the Render backend answered
`/health` with HTTP 503, so camera behaviour must be judged independently of analysis
availability, as designed.

## A. Camera lifecycle
- [ ] A1 Open the deployed page (HTTPS) — camera permission prompt appears after page load.
- [ ] A2 Grant permission — live preview visible within ~2 s; rear camera selected on Android.
- [ ] A3 Deny permission — message "Camera access required…" with actionable guidance; retry path works after granting in browser settings.
- [ ] A4 No camera device — "Camera unavailable" message; Gallery path still usable.
- [ ] A5 Camera busy in another app — NotReadableError message shown; retry after closing the app works.
- [ ] A6 Open page over plain HTTP (if testable) — secure-context failure surfaces a clear message (currently expected to fall into the generic branch: record actual text; defect D8).
- [ ] A7 Camera preview appears with NO cassette in view and stays open (capture disabled, "Position your test strip" shown).
- [ ] A8 Camera preview stays open for every rejection case in section C.
- [ ] A9 Close/reopen scanner flow (result card → Retake) — camera continues without re-permission.

## B. Switching and resilience
- [ ] B1 Switch LH→FSH and FSH→LH (desktop keyboard T; record that no visible mobile control exists — defect D5) — preview persists, state resets, pill/banner update.
- [ ] B2 Rapid multi-tap of the shutter once enabled — exactly one analysis request per capture (watch the request log or scanId).
- [ ] B3 Rotate portrait↔landscape — guide and rejection behaviour remain correct (mapping recomputed per frame).
- [ ] B4 Background the tab and return — preview resumes; if not, record actual behaviour.

## C. Rejection behaviour on live preview (capture icon must be disabled each time, camera stays open)
- [ ] C1 Partial cassette (any corner outside the guide).
- [ ] C2 Cassette fully outside the guide.
- [ ] C3 Upside-down cassette (also confirm backend WRONG_ORIENTATION after forced capture via Gallery, since preview heuristic may pass).
- [ ] C4 Sideways cassette — record whether preview warns (frontend rule is dead code; backend tilt may reject only after submission).
- [ ] C5 C/R/T labels hidden or on the right side.
- [ ] C6 Reading window covered by glare, then by shadow.
- [ ] C7 Deliberate blur (move phone) and over/underexposure.
- [ ] C8 FSH cassette in LH scanner — record whether WRONG_TEST_TYPE_FSH appears (depends on NCC margin; defect D3/D12 evidence).
- [ ] C9 Two cassettes in frame — record that no MULTIPLE_CASSETTES rejection occurs (known NOT_COVERED).

## D. Capture and analysis (requires backend awake)
- [ ] D1 Valid LH cassette — READY_TO_CAPTURE appears; record whether capture fires automatically without tapping (defect D2 evidence) and whether the icon was enabled at that moment.
- [ ] D2 Tap capture during a fresh valid window — exactly one upload; analysing overlay with elapsed seconds; cancel button aborts; retry resubmits the validated blob.
- [ ] D3 Backend cold start — record wake-up latency and the 5/15/30 s waiting messages; no indefinite spinner.
- [ ] D4 Valid result — LH value with unit and band; invalid uploads render "Invalid — please retake" with the true error cause, never a number.
- [ ] D5 Status title visibility after an error event — confirm whether the title line disappears after Retry/Help buttons appear (defect D1 evidence) and stays missing for later instructions.
- [ ] D6 Gallery upload of a guide-aligned strip photo and of an arbitrary-angle photo — record accept/reject outcomes (defect D4 evidence).
- [ ] D7 Physical repeatability — scan one LH strip 5 times; record the five reported values to feed the accuracy report.

## E. Device matrix (fill per device/browser)
| Device | Browser | A1–A9 | B1–B4 | C1–C9 | D1–D7 |
|---|---|---|---|---|---|
| Android phone | Chrome | | | | |
| iPhone | Safari | | | | |
| Desktop | Chrome | | | | |
| Desktop | Edge | | | | |
