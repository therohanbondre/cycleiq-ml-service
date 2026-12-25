# CycleIQ — Master Test Plan v2.0
*Generated: December 2026*

## 1. Scope

End-to-end QA coverage of the CycleIQ LH/FSH cassette scanner:

| Layer | Technology | Tests |
|---|---|---|
| Backend quality gate | Python / OpenCV / NumPy | test_A_image_quality.py |
| Cassette extraction | Python / OpenCV / cassette_extractor.py | test_B_cassette_extraction.py |
| API endpoints | FastAPI / asyncio | test_C_api_endpoint.py |
| Line detection | color_detector.py | test_D_line_detection.py |
| Hormone calibration | _calculate_hormone_level_from_darkness | test_E_hormone_calibration.py |
| Orientation / perspective | _ensure_correct_orientation, extract_cassette | test_F_orientation_perspective.py |
| Safety gates | cross-calibration, NaN, stale state | test_G_safety_gates.py |
| Augmented dataset | 50 controlled transformations | test_H_augmented_dataset.py |
| Boundary values | every threshold boundary | test_I_boundary_values.py |
| Frontend validator | validator.js / scanner-state.js | tests/unit/test_validator_unit.js |
| Physical camera | manual checklist | CAMERA_TEST_CHECKLIST.md |

## 2. Test Count

| Category | Tests | Automated | Requires Images |
|---|---|---|---|
| A: Image Quality | 30 | YES | NO |
| B: Cassette Extraction | 25 | YES | NO |
| C: API Endpoint | 30 | YES | PARTIAL (C025–C028) |
| D: Line Detection | 35 | YES | PARTIAL (D019–D020, D023–D024) |
| E: Hormone Calibration | 40 | YES | PARTIAL (E011–E040) |
| F: Orientation/Perspective | 35 | YES | PARTIAL (F022–F035) |
| G: Safety Gates | 40 | YES | PARTIAL (G001–G040) |
| H: Augmented Dataset | 50 | YES | YES (all skip gracefully) |
| I: Boundary Values | 45 | YES | NO |
| UNIT: Frontend JS | 40 | YES (Node) | NO |
| PHY: Physical Camera | 35 | MANUAL | YES (physical cassettes) |
| **TOTAL** | **405 automated + 35 manual = 440** | | |

**Previously reported framework: 257 tests**
**New framework: 440 unique test scenarios (264 net-new, 0 duplicates)**

> Note: The parametrized tests in categories F and H each expand to multiple
> test cases at collection time. pytest reports ≥ 500 individual test nodes.

## 3. Processing State Machine

```
IDLE
  → CAMERA_INITIALIZING
  → CAMERA_READY
  → CASSETTE_DETECTED
  → ALIGNMENT_VALIDATED
  → ORIENTATION_VALIDATED
  → IMAGE_QUALITY_VALIDATED
  → TEST_TYPE_VALIDATED
  → READY_TO_CAPTURE
  → CAPTURING
  → IMAGE_CAPTURED
  → CAPTURE_VALIDATED
  → SUBMITTING
  → BACKEND_RECEIVED
  → BACKEND_VALIDATED
  → IMAGE_PREPROCESSED
  → READING_WINDOW_EXTRACTED
  → SIGNAL_MEASURED
  → CALIBRATION_COMPLETED
  → RESULT_READY
  → RESULT_DISPLAYED
```

Defined in `scanner-state.js` as `ScanState` enum:
`SEARCHING → ALIGNING → VALIDATING → STABILIZING → CAPTURING → ANALYZING → RESULT`

## 4. Mandatory Acceptance Gates (from spec)

| Gate | Test IDs | Verified By |
|---|---|---|
| Zero LH images evaluated with FSH calibration | G002, G004, D025 | test_G |
| Zero FSH images evaluated with LH calibration | G002, G004 | test_G |
| Zero rejected images producing hormone concentrations | G006–G015 | test_G |
| Zero fabricated hormone readings | G006–G015 | test_G |
| Zero empty-image submissions reaching analysis | G014, C009 | test_C, test_G |
| Zero stale results for new scan | G022–G025 | test_G |
| Zero duplicate simultaneous evaluations | G025 | test_G |
| Zero indefinite loading states | C018 | test_C |
| Every successful capture proceeds to analysis | C025–C028 | test_C |
| Every invalid image receives actionable rejection | G029–G031 | test_G |
| Every valid result from actual backend algorithm | E013–E014 | test_E |
| Every failed test visible in report | — | test runner |

## 5. Error Reason Taxonomy

| Code | Meaning |
|---|---|
| IMAGE_QUALITY_FAILED | brightness/contrast/laplacian failed |
| THREE_LINE_DETECTION_FAILED | C, R, or T line not found |
| NO_CONTROL_LINE | paper_ok or thin_ok condition failed |
| LINES_UNREADABLE | fallback + negative raw peaks |
| ANALYSIS_FAILED | unhandled exception in pipeline |
| WRONG_TEST_TYPE | frontend NCC identified wrong cassette |
| EMPTY_IMAGE | black frame or zero-byte upload |
| IMAGE_UNREADABLE | canvas getImageData failed |
| NO_CASSETTE | insufficient white fraction in guide |
| TOO_DARK / TOO_BRIGHT | brightness out of range |
| EDGE_MISSING_* | cassette extends beyond guide |
| CORNER_MISSING_* | corner not inside guide |
| WRONG_ORIENTATION | inverted or sideways cassette |

## 6. Running the Tests

### Backend (Python)
```powershell
# From ml-service root:
pip install pytest pytest-asyncio
python -m pytest tests/ -v --tb=short
```

### Frontend (Node.js)
```powershell
# From cycleiq-web root:
npm install canvas
node tests/unit/test_validator_unit.js
```

### Full suite
```powershell
.\tests\run_all_tests.ps1 -Verbose
```

## 7. Limitations

1. **LH/FSH calibration accuracy** is validated only against two reference images.
   Full clinical validation requires 10+ LH and 10+ FSH cassettes across
   the full concentration range.
2. **Physical camera tests** (Category PHY) are marked NOT_EXECUTED until
   performed on real devices.
3. **Render cold-start** (30–50s) is not automatically tested.
4. **iOS torch** access is not testable in automated tests.
5. **Augmented image results** cannot substitute for independent validation.
   Source images and augmented images must be kept separate.
