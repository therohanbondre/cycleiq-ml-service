"""
CycleIQ ML Service
FastAPI service for hormone level detection from test strip images
"""

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import logging
import os
import threading
import time
import uuid
from dotenv import load_dotenv

from app.models.color_detector import ColorDetector
from app.schemas.analysis import AnalysisResponse

# Load environment variables
load_dotenv()

# Configure logging — use WARNING in production to avoid ~100 INFO lines per request
LOG_LEVEL = os.getenv("LOG_LEVEL", "WARNING").upper()
logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.WARNING))
logger = logging.getLogger(__name__)

# Timing logger always at INFO so we can see performance without all the CV noise
perf_logger = logging.getLogger("cycleiq.perf")
perf_logger.setLevel(logging.INFO)
if not perf_logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s [PERF] %(message)s"))
    perf_logger.addHandler(_h)

# Create FastAPI app
app = FastAPI(
    title="CycleIQ ML Service",
    description="Hormone level detection from LH/FSH test strips",
    version="0.2.4",
)

# Add CORS middleware - allow all origins (must be first middleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global exception handler to ensure CORS headers on error responses
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(
        "Unhandled request error: %s",
        exc,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )

# Initialize color detector
color_detector = None
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

_detector_lock = threading.Lock()


def _get_detector():
    """Lazy, thread-safe model init.

    Startup-event initialization can fail (or never run in test contexts and
    cold workers), which previously surfaced as HTTP 503 for every request.
    The first request now initializes the detector on demand.

    BUG-001 FIX: The original code called _get_detector() recursively inside
    the lock, causing infinite recursion on every cold request.  The check
    must test the module-level ``color_detector`` variable directly.
    """
    global color_detector
    with _detector_lock:
        if color_detector is None:          # ← was: if _get_detector() is None
            try:
                color_detector = ColorDetector()
            except Exception as e:
                logger.error("Lazy model init failed: %s", e)
    return color_detector


async def _read_image_upload(file: UploadFile) -> bytes:
    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="Image file is empty")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image file exceeds the 10 MB limit")

    # Reject undecodable payloads as a client error before any CV stage runs.
    try:
        import io as _io
        from PIL import Image as _PILImage
        with _PILImage.open(_io.BytesIO(contents)) as _im:
            _im.verify()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid or unreadable image file")
    return contents


def _build_analysis_response(result: dict) -> AnalysisResponse:
    payload = {
        "test_result": result["test_result"],
        # Every response states whether cassette type was actually verified.
        "type_verified": bool(result.get("type_verified", False)),
        "hormone_level": result.get("hormone_level"),
        "hormone_range": result.get("hormone_range"),
        "model_confidence": result.get("model_confidence", 0.0),
        "image_quality_flag": result.get("image_quality_flag", "INVALID"),
        "analysis_status": result.get("analysis_status", "COMPLETED"),
        "analysis_error": result.get("analysis_error"),
        "error_type": result.get("error_type"),
        "error": result.get("error"),
        "debug": result.get("debug"),
    }
    # Structured strict-gate failure fields (schema allows extra keys).
    for key in ("valid", "status", "failure_stage", "rejection_reason",
                "user_message", "all_failures"):
        if key in result:
            payload[key] = result[key]
    return AnalysisResponse(**payload)


@app.on_event("startup")
async def startup_event():
    """Initialize ML model on startup"""
    global color_detector
    try:
        logger.info("Loading color detection model...")
        color_detector = ColorDetector()
        logger.info("Color detection model loaded successfully")
    except Exception as e:
        logger.error(f"Failed to load model: {e}")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    if _get_detector() is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    return {
        "status": "healthy",
        "service": "cycleiq-ml-prod",
        "version": "0.2.4",
        "model_loaded": True,
    }


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_test_strip(
    file: UploadFile = File(...),
<<<<<<< HEAD
    hormone_type: str = Form("LH"),
=======
    hormone_type: str | None = Form(default=None),
>>>>>>> e97a936 (Backend: hard printed-type gate — glare-safe boundary, perspective normalization, independent C/R/T, multi-reference typing)
):
    """
    Analyze a test strip image to extract hormone levels.
    Each request gets a unique request_id for log correlation.

    FIX (2026-11-08): a blank or missing hormone_type is an explicit client
    error (400). Multipart parsers drop empty form parts, which previously
    collapsed "" onto the Form default and silently analysed as LH.
    """
    # ── STEP 0: Validate inputs — client errors (4xx) before model check ──
    # File-size, content-type and image-decode checks are independent of
    # whether the model is loaded. Returning 503 for a 10 MB+ upload is
    # misleading; 413 is correct. Read the upload first.
    contents = await _read_image_upload(file)

    # Validate hormone_type (400 regardless of model state)
    requested_type = (hormone_type or "").strip().upper()
    if requested_type not in ("LH", "FSH"):
        raise HTTPException(
            status_code=400, detail="hormone_type must be 'LH' or 'FSH'")
    hormone_type = requested_type

    # ── STEP 1: Model readiness (503 only after input is validated) ────────
    if _get_detector() is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    # Unique request ID — echoed back in response debug field for log correlation
    req_id = uuid.uuid4().hex[:8].upper()
    t0 = time.perf_counter()

    try:
        # Stage 1: Timing reference (upload already read above)
        t1 = time.perf_counter()
        t2 = t1  # zero read time (already done)
        perf_logger.info(f"[{req_id}] READ  {len(contents)//1024}KB in {(t2-t1)*1000:.0f}ms  type={hormone_type}")

        # Stage 2: Analyze
        result = color_detector.analyze_image(contents, hormone_type=hormone_type, req_id=req_id)
        t3 = time.perf_counter()

        perf_logger.info(
            f"[{req_id}] DONE  total={int((t3-t0)*1000)}ms  "
            f"analyze={int((t3-t2)*1000)}ms  "
            f"result={result.get('test_result')}  "
            f"level={result.get('hormone_level')}"
        )

        # Inject request ID into debug field
        if isinstance(result.get("debug"), dict):
            result["debug"]["request_id"] = req_id
        elif result.get("debug") is None:
            result["debug"] = {"request_id": req_id}

        response = _build_analysis_response(result)
        return response

    except HTTPException:
        raise
    except Exception as e:
        perf_logger.error(f"[{req_id}] FAIL  {type(e).__name__}: {e}")
        logger.exception("[ANALYZE] Analysis failed")
        raise HTTPException(
            status_code=500,
            detail="Analysis failed. Please try again.",
        ) from e


@app.post("/batch-analyze")
async def batch_analyze(
    files: list[UploadFile] = File(...),
<<<<<<< HEAD
    hormone_type: str = Form("LH"),
=======
    hormone_type: str | None = Form(default=None),
>>>>>>> e97a936 (Backend: hard printed-type gate — glare-safe boundary, perspective normalization, independent C/R/T, multi-reference typing)
):
    """
    Analyze multiple test strip images

    Args:
        files: List of test strip image files

    Returns:
        List of analysis results
    """
    if _get_detector() is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    # Same blank-type rule as /analyze: empty/missing must be a 400, never a
    # silent LH default.
    requested_type = (hormone_type or "").strip().upper()
    if requested_type not in ("LH", "FSH"):
        raise HTTPException(
            status_code=400, detail="hormone_type must be 'LH' or 'FSH'")
    hormone_type = requested_type

    results = []
    for file in files:
        try:
            contents = await _read_image_upload(file)
            result = color_detector.analyze_image(contents, hormone_type=hormone_type)
            response = _build_analysis_response(result)
            results.append(
                {
                    "filename": file.filename,
                    "status": "FAILED" if result.get("analysis_status") == "FAILED" else "COMPLETED",
                    "data": response.model_dump(),
                }
            )
        except HTTPException as e:
            results.append(
                {"filename": file.filename, "status": "FAILED", "error": e.detail}
            )
        except Exception:
            logger.exception(f"Batch analysis error for {file.filename}")
            results.append(
                {
                    "filename": file.filename,
                    "status": "FAILED",
                    "error": "Analysis failed. Please try again.",
                }
            )

    return {"results": results}


@app.get("/info")
async def model_info():
    """Get information about the loaded model"""
    if _get_detector() is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    return color_detector.get_model_info()


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "service": "CycleIQ ML Service",
        "version": "0.1.0",
        "endpoints": {
            "health": "/health",
            "analyze": "/analyze (POST)",
            "batch_analyze": "/batch-analyze (POST)",
            "info": "/info",
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", 8000)),
        reload=os.getenv("ENVIRONMENT") == "development",
    )
