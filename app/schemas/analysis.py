"""
Pydantic schemas for ML analysis - Version 2.0
3-line detection (T, R, C) with hormone level mapping
"""

from pydantic import BaseModel, Field
from typing import Optional, Literal, Dict, Any


class AnalysisRequest(BaseModel):
    """Request schema for test strip analysis"""

    image_base64: Optional[str] = Field(None, description="Base64 encoded image")
    test_date: Optional[str] = Field(None, description="Date of test (YYYY-MM-DD)")


class AnalysisResponse(BaseModel):
    """Response schema for test strip analysis - Version 2.0

    Returns hormone concentration level instead of binary POSITIVE/NEGATIVE
    """

    test_result: Literal["VALID", "INVALID"] = Field(
        ..., description="Test result: VALID if all 3 lines detected and analyzed, INVALID otherwise"
    )
    hormone_level: Optional[float] = Field(
        None, ge=0, description="Hormone concentration in mIU/mL (only for VALID results)"
    )
    hormone_range: Optional[str] = Field(
        None, description="Range category: '5-10', '10-30', '30-60', or '>60' mIU/mL"
    )
    model_confidence: float = Field(
        ..., ge=0, le=1, description="Model confidence score (0-1)"
    )
    image_quality_flag: Literal["GOOD", "POOR", "UNCLEAR", "INVALID"] = Field(
        ..., description="Image quality assessment"
    )
    analysis_status: Literal["COMPLETED", "FAILED", "PENDING"] = Field(
        default="COMPLETED", description="Analysis completion status"
    )
    analysis_error: Optional[str] = Field(None, description="Error message if analysis failed")
    error_type: Optional[str] = Field(
        None, description="Error classification (e.g., INVALID_CASSETTE, THREE_LINE_DETECTION_FAILED)"
    )
    error: Optional[str] = Field(None, description="User-friendly error message")
    debug: Optional[Dict[str, Any]] = Field(
        None, description="Debug information showing pipeline steps and values"
    )

    class Config:
        extra = "allow"  # Allow additional fields to pass through


class BatchAnalysisResponse(BaseModel):
    """Response schema for batch analysis"""

    filename: str
    status: Literal["COMPLETED", "FAILED"]
    data: Optional[AnalysisResponse] = None
    error: Optional[str] = None


class ModelInfo(BaseModel):
    """Model information"""

    model_name: str
    version: str
    input_shape: tuple
    detection_method: str
    framework: str
    lines_detected: list
    pantone_ranges: dict
    last_updated: str
