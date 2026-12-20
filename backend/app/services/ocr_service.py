"""
Stage E.4 Phase 2: Local/offline OCR service using RapidOCR + Pillow.

Security and data handling guarantees:
- Strict 5 MB upload ceiling enforced during streaming read.
- Magic-byte / image-header inspection via Pillow (JPEG, PNG, WEBP only).
- Decompression-bomb pixel cap (25 MP) and corrupt-image rejection.
- Purely in-memory processing with explicit buffer/array cleanup (never persisted to disk or DB).
"""

from __future__ import annotations

import asyncio
import io
import logging
import threading
from typing import Any

import numpy as np
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.schemas.ocr import (
    OcrDisclaimers,
    OcrExtractResponse,
    OcrImageMetadata,
)
from app.services.ocr_text_cleaner import RawOcrBoxLine, clean_extracted_ocr_lines

logger = logging.getLogger(__name__)

MAX_OCR_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_PIXELS = 25_000_000  # 25 megapixels decompression bomb limit
MIN_IMAGE_DIMENSION = 16
MAX_LONG_EDGE_PX = 2200
READ_CHUNK_SIZE = 64 * 1024

SUPPORTED_IMAGE_FORMATS: dict[str, str] = {
    'JPEG': 'image/jpeg',
    'PNG': 'image/png',
    'WEBP': 'image/webp',
}

OCR_ENGINE_NAME = 'RapidOCR (local PP-OCR ONNX)'

OCR_DISCLAIMERS = OcrDisclaimers(
    ocr_estimate_notice=(
        'OCR text extraction is automated image recognition and may misread tiny fonts, '
        'curved bottles, glare, or chemical spellings. Never treat raw OCR output as verified facts.'
    ),
    user_confirmation_required_notice=(
        'Review and edit the extracted ingredient text below before clicking Analyze Ingredients. '
        'Nothing is submitted to the Ingredient Intelligence API automatically.'
    ),
    privacy_notice=(
        'Uploaded label photos are processed strictly in memory to extract text and are immediately '
        'discarded — COSMOSENSE does not store photos on disk or in your profile history.'
    ),
)

_engine_lock = threading.Lock()
_ocr_engine: Any = None


def get_ocr_engine() -> Any:
    """Lazily initialize and cache the local RapidOCR engine instance."""
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine

    with _engine_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        from rapidocr import RapidOCR

        _ocr_engine = RapidOCR()
        return _ocr_engine


async def _read_bounded_upload(upload: UploadFile) -> bytes:
    """Read uploaded bytes up to MAX_OCR_IMAGE_BYTES, rejecting empty or oversized files."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_OCR_IMAGE_BYTES:
            chunks.clear()
            raise HTTPException(
                status_code=413,
                detail='Image exceeds the maximum 5 MB upload size. Please crop or compress the photo.',
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(
            status_code=400,
            detail='Uploaded file is empty. Please choose a JPEG, PNG, or WEBP label photo.',
        )

    return b''.join(chunks)


def _has_supported_magic_bytes(raw_bytes: bytes) -> bool:
    """Inspect leading signature bytes so spoofed non-image files fail fast."""
    if raw_bytes.startswith(b'\xff\xd8\xff'):
        return True
    if raw_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
        return True
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b'RIFF' and raw_bytes[8:12] == b'WEBP':
        return True
    return False


def _validate_and_preprocess_image(raw_bytes: bytes) -> tuple[np.ndarray, OcrImageMetadata]:
    """
    Validate actual image headers/content, guard against corrupt images or decompression bombs,
    normalize EXIF orientation/alpha, resize cleanly for OCR, and release source buffers.
    """
    if not _has_supported_magic_bytes(raw_bytes):
        raise HTTPException(
            status_code=415,
            detail='Unsupported or invalid image content. Upload a valid JPEG, PNG, or WEBP photograph.',
        )

    byte_size = len(raw_bytes)
    verify_buf = io.BytesIO(raw_bytes)
    decode_buf: io.BytesIO | None = None

    try:
        try:
            with Image.open(verify_buf) as probe:
                detected_format = (probe.format or '').upper()
                if detected_format not in SUPPORTED_IMAGE_FORMATS:
                    raise HTTPException(
                        status_code=415,
                        detail=(
                            'Unsupported or invalid image format. Upload a valid JPEG, PNG, or WEBP photograph.'
                        ),
                    )
                width, height = probe.size
                if width < MIN_IMAGE_DIMENSION or height < MIN_IMAGE_DIMENSION:
                    raise HTTPException(
                        status_code=400,
                        detail='Image is too small to contain readable label text (minimum 16x16 pixels).',
                    )
                if width * height > MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=400,
                        detail='Image dimensions exceed the safety limit (25 megapixels max).',
                    )
                probe.verify()
        except HTTPException:
            raise
        except Image.DecompressionBombError as exc:
            raise HTTPException(
                status_code=400,
                detail='Image dimensions exceed the safety limit and cannot be processed.',
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail='Image file appears corrupted or unreadable. Please upload a valid JPEG, PNG, or WEBP photo.',
            ) from exc

        decode_buf = io.BytesIO(raw_bytes)
        try:
            with Image.open(decode_buf) as img:
                img.load()
                transposed = ImageOps.exif_transpose(img)
                if transposed is not img:
                    img_to_use = transposed
                else:
                    img_to_use = img

                orig_w, orig_h = img_to_use.size
                if orig_w * orig_h > MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=400,
                        detail='Image dimensions exceed the safety limit (25 megapixels max).',
                    )

                if img_to_use.mode in ('RGBA', 'LA', 'PA') or (
                    img_to_use.mode == 'P' and 'transparency' in img_to_use.info
                ):
                    rgba = img_to_use.convert('RGBA')
                    rgb_img = Image.new('RGB', rgba.size, (255, 255, 255))
                    rgb_img.paste(rgba, mask=rgba.getchannel('A'))
                    rgba.close()
                elif img_to_use.mode != 'RGB':
                    rgb_img = img_to_use.convert('RGB')
                else:
                    rgb_img = img_to_use.copy()

                if transposed is not img:
                    transposed.close()

                cur_w, cur_h = rgb_img.size
                long_edge = max(cur_w, cur_h)
                preprocessed = False
                if long_edge < 1000 and min(cur_w, cur_h) < 700:
                    scale = min(2.0, MAX_LONG_EDGE_PX / max(long_edge, 1))
                    if scale > 1.05:
                        new_size = (max(1, int(cur_w * scale)), max(1, int(cur_h * scale)))
                        resized = rgb_img.resize(new_size, Image.Resampling.LANCZOS)
                        rgb_img.close()
                        rgb_img = resized
                        preprocessed = True
                elif long_edge > MAX_LONG_EDGE_PX:
                    scale = MAX_LONG_EDGE_PX / long_edge
                    new_size = (max(1, int(cur_w * scale)), max(1, int(cur_h * scale)))
                    resized = rgb_img.resize(new_size, Image.Resampling.LANCZOS)
                    rgb_img.close()
                    rgb_img = resized
                    preprocessed = True

                contrast_img = ImageOps.autocontrast(rgb_img, cutoff=1)
                rgb_img.close()
                preprocessed = True

                image_array = np.asarray(contrast_img, dtype=np.uint8).copy()
                contrast_img.close()

                metadata = OcrImageMetadata(
                    detected_format=detected_format,
                    mime_type=SUPPORTED_IMAGE_FORMATS[detected_format],
                    width=orig_w,
                    height=orig_h,
                    byte_size=byte_size,
                    preprocessed=preprocessed,
                )
                return image_array, metadata
        except HTTPException:
            raise
        except Image.DecompressionBombError as exc:
            raise HTTPException(
                status_code=400,
                detail='Image dimensions exceed the safety limit and cannot be processed.',
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail='Unable to decode the uploaded image cleanly. Please try a clearer JPEG, PNG, or WEBP photo.',
            ) from exc
    finally:
        verify_buf.close()
        if decode_buf is not None:
            decode_buf.close()


def _parse_engine_output(result: Any) -> list[RawOcrBoxLine]:
    """Convert RapidOCR output structure cleanly without NumPy truthiness issues."""
    if result is None:
        return []

    txts = getattr(result, 'txts', None)
    scores = getattr(result, 'scores', None)
    boxes = getattr(result, 'boxes', None)

    if txts is None:
        return []

    lines: list[RawOcrBoxLine] = []
    for idx, txt in enumerate(txts):
        if not isinstance(txt, str) or not txt.strip():
            continue
        conf: float | None = None
        if scores is not None and idx < len(scores) and scores[idx] is not None:
            try:
                conf = max(0.0, min(1.0, float(scores[idx])))
            except (TypeError, ValueError):
                conf = None
        box = None
        if boxes is not None and idx < len(boxes):
            box = boxes[idx]
        lines.append(RawOcrBoxLine(text=txt, confidence=conf, box=box))
    return lines


async def extract_ingredients_from_upload(upload: UploadFile) -> OcrExtractResponse:
    """Read, validate, OCR-process in memory, clean, and return review-ready ingredient text."""
    raw_bytes: bytes | None = None
    image_array: np.ndarray | None = None

    try:
        raw_bytes = await _read_bounded_upload(upload)
        image_array, metadata = _validate_and_preprocess_image(raw_bytes)
        raw_bytes = None  # Drop raw compressed upload bytes immediately after decode

        try:
            engine = get_ocr_engine()
            ocr_result = await asyncio.to_thread(engine, image_array)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning('Local OCR inference error: %s', type(exc).__name__)
            raise HTTPException(
                status_code=500,
                detail=(
                    'Local OCR text extraction encountered an error. You can still enter or paste '
                    'your ingredient list manually.'
                ),
            ) from exc

        raw_lines = _parse_engine_output(ocr_result)
        cleaned = clean_extracted_ocr_lines(raw_lines)

        if not cleaned.raw_ocr_text.strip():
            extraction_status = 'no_text_detected'
        elif cleaned.has_uncertainty:
            extraction_status = 'partial_or_uncertain'
        else:
            extraction_status = 'success'

        return OcrExtractResponse(
            extraction_status=extraction_status,
            engine_name=OCR_ENGINE_NAME,
            raw_ocr_text=cleaned.raw_ocr_text,
            cleaned_ingredients_text=cleaned.cleaned_ingredients_text,
            detected_ingredient_count=cleaned.detected_ingredient_count,
            ocr_lines=cleaned.ocr_lines,
            uncertain_segments=cleaned.uncertain_segments,
            extraction_notes=cleaned.extraction_notes,
            image_metadata=metadata,
            requires_user_review=True,
            disclaimers=OCR_DISCLAIMERS,
        )
    finally:
        raw_bytes = None
        if image_array is not None:
            del image_array
        try:
            await upload.close()
        except Exception:
            pass
