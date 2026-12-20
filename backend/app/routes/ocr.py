"""API route for Stage E.4 in-memory cosmetic ingredient label OCR extraction."""

from fastapi import APIRouter, Depends, File, UploadFile

from app.schemas.ocr import OcrExtractResponse
from app.services import ocr_service
from app.services.rate_limiter import limit_ocr_requests

router = APIRouter(prefix='/api/ingredients', tags=['Ingredient Label OCR'])


@router.post(
    '/ocr-extract',
    response_model=OcrExtractResponse,
    dependencies=[Depends(limit_ocr_requests)],
)
async def extract_ingredients_ocr_endpoint(
    file: UploadFile = File(
        ...,
        description='Cosmetic ingredient label image (JPEG, PNG, or WEBP, max 5 MB).',
    ),
) -> OcrExtractResponse:
    """
    Extract readable ingredient label text from an uploaded image strictly in memory.
    Never persists images and never triggers automated analysis without user review.
    """
    return await ocr_service.extract_ingredients_from_upload(file)
