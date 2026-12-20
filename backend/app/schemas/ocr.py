"""Pydantic schemas for Stage E.4 OCR Cosmetic Ingredient Label Extraction."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

OcrExtractionStatus = Literal[
    'success',
    'partial_or_uncertain',
    'no_text_detected',
]


class OcrLineItem(BaseModel):
    """Single text line extracted by local OCR with confidence and uncertainty flags."""

    line_number: int = Field(ge=1)
    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False
    uncertainty_reason: str | None = None


class OcrUncertainSegment(BaseModel):
    """Specific OCR line or fragment requiring manual user verification."""

    text: str
    reason: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class OcrImageMetadata(BaseModel):
    """Non-identifying technical metadata about the processed in-memory image."""

    detected_format: str
    mime_type: str
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    byte_size: int = Field(ge=1)
    preprocessed: bool = True


class OcrDisclaimers(BaseModel):
    """Mandatory transparency and review disclosures for OCR extractions."""

    ocr_estimate_notice: str
    user_confirmation_required_notice: str
    privacy_notice: str


class OcrExtractResponse(BaseModel):
    """Structured response for POST /api/ingredients/ocr-extract."""

    extraction_status: OcrExtractionStatus
    engine_name: str
    raw_ocr_text: str
    cleaned_ingredients_text: str
    detected_ingredient_count: int = Field(ge=0)
    ocr_lines: list[OcrLineItem] = Field(default_factory=list)
    uncertain_segments: list[OcrUncertainSegment] = Field(default_factory=list)
    extraction_notes: list[str] = Field(default_factory=list)
    image_metadata: OcrImageMetadata
    requires_user_review: bool = True
    disclaimers: OcrDisclaimers
