# CycleIQ — Performance Report

## Measurement Methodology

Performance measurements are recorded in production logs using `perf_logger`
in `main.py`. Each request receives a unique `req_id` for correlation.

Log format:
```
[REQ_ID] READ  NNKBin TNms  type=LH
[REQ_ID] DONE  total=TNms  analyze=TNms  result=VALID  level=26.2
```

## Provisional Engineering Targets

| Metric | Target | Basis |
|---|---|---|
| Warm-server end-to-end | ≤ 5000 ms | Engineering spec |
| Cold-server (Render free tier) | ≤ 50 000 ms | Render documentation |
| Image read + decode | ≤ 500 ms | Expected for <1MB JPEG |
| Cassette extraction (Step 0) | ≤ 1000 ms | OpenCV contour detection |
| Quality assessment (Step 2) | ≤ 200 ms | Laplacian on 100×400 |
| Normalize to 100×400 (Step 4) | ≤ 50 ms | cv2.resize |
| Three-line extraction (Step 5) | ≤ 300 ms | scipy peak finding |
| Hormone calculation (Step 6) | ≤ 100 ms | Polynomial arithmetic |

## Pipeline Timing Breakdown

| Step | Description | Measured Location |
|---|---|---|
| t0→t1 | Frame capture to canvas draw (frontend) | JavaScript perf.now() |
| t1→t2 | Canvas validation gate (frontend) | JavaScript perf.now() |
| t2→t3 | JPEG encode + toBlob (frontend) | JavaScript perf.now() |
| t3→t4 | Network transit to backend | perf_logger READ |
| t4→t5 | Full analyze_image() | perf_logger DONE |
| t5→t6 | JSON parse + showResult (frontend) | JavaScript perf.now() |

## Performance Tests (Category O)

| Test | Scenario | Target | Status |
|---|---|---|---|
| O001 | Warm backend, fast network | ≤ 5000ms total | NOT_MEASURED (requires real server) |
| O002 | Cold backend | ≤ 50000ms | NOT_MEASURED |
| O003 | Slow network (3G simulation) | Graceful timeout | NOT_MEASURED |
| O004 | Large image (original res) | ≤ 8000ms | NOT_MEASURED |
| O005 | Optimised 800px image | ≤ 3000ms | NOT_MEASURED |
| O006 | 10 consecutive warm requests | ≤ 5000ms each | NOT_MEASURED |
| O007 | OCR execution time | N/A (no OCR on backend) | N/A |
| O008 | Perspective correction time | ≤ 500ms | NOT_MEASURED |
| O009 | Signal measurement time | ≤ 300ms | NOT_MEASURED |
| O010 | Calibration time | ≤ 100ms | NOT_MEASURED |

## How to Measure

```python
# Enable performance logging:
LOG_LEVEL=INFO uvicorn app.main:app --host 0.0.0.0 --port 8000

# Then filter logs:
# grep "\[PERF\]" server.log
```

## Notes

- All automated backend tests in this suite run synchronously (asyncio.run)
  without a network layer. They measure algorithm time only.
- Real end-to-end performance measurement requires a deployed instance with
  real network conditions.
- The Render free tier has a cold-start delay of 30–50 seconds after 15
  minutes of inactivity. This is not a defect.
- Do not weaken safety validation checks to meet latency targets.
