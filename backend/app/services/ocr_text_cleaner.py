"""
Stage E.4 Phase 3: Review-friendly OCR ingredient text cleaning and uncertainty detection.

Rules:
- Preserve raw OCR text verbatim without altering or inventing ingredient names.
- Never silently auto-correct ambiguous spellings or delete plausible ingredients.
- Flag low-confidence lines, symbol noise, and likely non-ingredient packaging clutter
  so users can review and confirm before calling POST /api/ingredients/analyze.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.schemas.ocr import OcrLineItem, OcrUncertainSegment

LOW_CONFIDENCE_THRESHOLD = 0.78

INGREDIENT_HEADER_RE = re.compile(
    r'^(?:other\s+ingredients|active\s+ingredients|ingredients|inci|composition|contains)\s*[:\-]?\s*(.*)$',
    re.IGNORECASE,
)

SECTION_STOP_RE = re.compile(
    r'^(?:directions|how\s+to\s+use|usage|caution|warnings?|warning|manufactured\s+by|'
    r'distributed\s+by|made\s+in|net\s+wt|keep\s+out\s+of\s+reach|for\s+external\s+use|'
    r'store\s+in|batch\s*(?:no|code)?|exp(?:iry)?\s*date|www\.|http)',
    re.IGNORECASE,
)

PACKAGING_NOISE_RE = re.compile(
    r'^(?:\d{8,14}|e?\s*\d+\s*(?:ml|g|oz|fl\.?\s*oz)\b)$',
    re.IGNORECASE,
)

LEADING_BULLET_RE = re.compile(r'^\s*(?:\(\d+\)\s+|\d+\s*[.)]\s+|[-*•·]+\s+)')
INLINE_BULLET_SEP_RE = re.compile(r'\s*[•·]+\s*')
INGREDIENT_SPLIT_RE = re.compile(r'(?:\r?\n|;|(?<!\d),|,(?!\d))')
SUSPICIOUS_CHARS_RE = re.compile(r'[@|~_^\\<>`$]')


@dataclass(frozen=True)
class RawOcrBoxLine:
    """Single OCR detection line paired with optional polygon box coordinates."""

    text: str
    confidence: float | None = None
    box: Any = None


@dataclass(frozen=True)
class CleanedOcrOutput:
    """Structured result combining verbatim raw OCR text and review-ready cleaning."""

    raw_ocr_text: str
    cleaned_ingredients_text: str
    detected_ingredient_count: int
    ocr_lines: list[OcrLineItem]
    uncertain_segments: list[OcrUncertainSegment]
    extraction_notes: list[str]
    has_uncertainty: bool


def _box_sort_key(item: RawOcrBoxLine) -> tuple[float, float]:
    """Compute approximate visual reading order (row bucket, left X) from polygon box."""
    box = item.box
    if box is None:
        return (0.0, 0.0)
    try:
        xs = [float(pt[0]) for pt in box]
        ys = [float(pt[1]) for pt in box]
        min_y = min(ys)
        max_y = max(ys)
        height = max(max_y - min_y, 8.0)
        mid_y = (min_y + max_y) / 2.0
        row_bucket = round(mid_y / max(height * 0.65, 6.0))
        return (float(row_bucket), min(xs))
    except Exception:
        return (0.0, 0.0)


def sort_ocr_lines(raw_lines: list[RawOcrBoxLine]) -> list[RawOcrBoxLine]:
    """Order detected text blocks top-to-bottom, left-to-right when bounding boxes exist."""
    non_empty = [
        RawOcrBoxLine(
            text=line.text.strip(),
            confidence=line.confidence,
            box=line.box,
        )
        for line in raw_lines
        if isinstance(line.text, str) and line.text.strip()
    ]
    if not non_empty:
        return []
    if all(line.box is not None for line in non_empty):
        return sorted(non_empty, key=_box_sort_key)
    return non_empty


def _assess_line_uncertainty(text: str, confidence: float | None) -> str | None:
    """Return a user-friendly uncertainty reason when OCR line reliability looks doubtful."""
    reasons: list[str] = []
    if confidence is not None and confidence < LOW_CONFIDENCE_THRESHOLD:
        reasons.append(f'Low OCR confidence ({confidence:.0%})')

    if SUSPICIOUS_CHARS_RE.search(text):
        reasons.append('Unusual symbol characters detected')

    non_space = [ch for ch in text if not ch.isspace()]
    if non_space:
        alnum_count = sum(1 for ch in non_space if ch.isalnum())
        if len(non_space) >= 4 and (alnum_count / len(non_space)) < 0.55:
            reasons.append('High punctuation/noise ratio')
    if text.count('(') != text.count(')'):
        reasons.append('Unbalanced parentheses — verify line break')

    return '; '.join(reasons) if reasons else None


def _count_candidate_ingredients(cleaned_text: str) -> int:
    """Count candidate ingredient tokens matching AnalyzerPage splitting rules."""
    if not cleaned_text.strip():
        return 0
    tokens = [
        LEADING_BULLET_RE.sub('', part).strip()
        for part in INGREDIENT_SPLIT_RE.split(cleaned_text)
    ]
    return sum(1 for tok in tokens if any(ch.isalnum() for ch in tok))


def _join_wrapped_lines(candidate_lines: list[str]) -> str:
    """Join wrapped label lines into review-ready ingredient text without mutating names."""
    if not candidate_lines:
        return ''

    merged_parts: list[str] = []
    for raw_line in candidate_lines:
        line = INLINE_BULLET_SEP_RE.sub(', ', raw_line)
        line = LEADING_BULLET_RE.sub('', line).strip()
        if not line:
            continue

        if not merged_parts:
            merged_parts.append(line)
            continue

        prev = merged_parts[-1]
        if prev.endswith('-'):
            # Preserve hyphenated breaks (e.g. PEG-\n40 -> PEG-40)
            merged_parts[-1] = f'{prev}{line}'
        elif prev.endswith((',', ';', ':')):
            merged_parts[-1] = f'{prev} {line}'
        elif line.startswith((',', ';')):
            merged_parts[-1] = f'{prev}{line}'
        else:
            # Preserve line break cleanly so wrapped lines stay faithful without inventing punctuation
            merged_parts.append(line)

    cleaned = '\n'.join(merged_parts)
    cleaned = re.sub(r'[ \t]*,[ \t]*', ', ', cleaned)
    cleaned = re.sub(r'(?:,\s*){2,}', ', ', cleaned)
    return cleaned.strip(' ,;\n')


def clean_extracted_ocr_lines(raw_lines: list[RawOcrBoxLine]) -> CleanedOcrOutput:
    """
    Preserve exact raw OCR text while isolating candidate ingredient lists,
    normalizing separators cleanly, and surfacing uncertain lines for review.
    """
    ordered = sort_ocr_lines(raw_lines)
    if not ordered:
        return CleanedOcrOutput(
            raw_ocr_text='',
            cleaned_ingredients_text='',
            detected_ingredient_count=0,
            ocr_lines=[],
            uncertain_segments=[],
            extraction_notes=[
                'No readable text was detected in the image. Try cropping closer to the ingredient list under even lighting.',
            ],
            has_uncertainty=True,
        )

    raw_ocr_text = '\n'.join(item.text for item in ordered)
    ocr_line_items: list[OcrLineItem] = []
    uncertain_segments: list[OcrUncertainSegment] = []
    notes: list[str] = []

    for idx, item in enumerate(ordered, start=1):
        reason = _assess_line_uncertainty(item.text, item.confidence)
        is_uncertain = reason is not None
        ocr_line_items.append(
            OcrLineItem(
                line_number=idx,
                text=item.text,
                confidence=round(item.confidence, 4) if item.confidence is not None else None,
                is_uncertain=is_uncertain,
                uncertainty_reason=reason,
            )
        )
        if is_uncertain and reason:
            uncertain_segments.append(
                OcrUncertainSegment(
                    text=item.text,
                    reason=reason,
                    confidence=round(item.confidence, 4) if item.confidence is not None else None,
                )
            )

    # Identify explicit ingredient header when present; otherwise keep all plausible text.
    start_idx = 0
    header_found = False
    for idx, item in enumerate(ordered):
        if INGREDIENT_HEADER_RE.match(item.text):
            start_idx = idx
            header_found = True
            break

    candidate_lines: list[str] = []
    stopped_on_footer = False
    for idx in range(start_idx, len(ordered)):
        text = ordered[idx].text
        if idx == start_idx and header_found:
            match = INGREDIENT_HEADER_RE.match(text)
            remainder = match.group(1).strip() if match else text
            if remainder:
                candidate_lines.append(remainder)
            continue

        if SECTION_STOP_RE.match(text):
            stopped_on_footer = True
            break

        if PACKAGING_NOISE_RE.match(text):
            notes.append(f'Skipped likely non-ingredient packaging token ("{text}") from cleaned text; preserved in raw OCR.')
            continue

        candidate_lines.append(text)

    if header_found:
        notes.append('Detected an ingredient section header and isolated following lines for review.')
    else:
        notes.append('No explicit "Ingredients:" heading was detected; included all extracted text lines for review.')

    if stopped_on_footer:
        notes.append('Stopped cleaning at a trailing usage/warning/manufacturer section; full text remains in raw OCR.')

    cleaned_ingredients_text = _join_wrapped_lines(candidate_lines)
    detected_count = _count_candidate_ingredients(cleaned_ingredients_text)

    if detected_count == 0 and raw_ocr_text.strip():
        # Never discard extracted text silently if heuristic filtering left empty text.
        cleaned_ingredients_text = _join_wrapped_lines([item.text for item in ordered])
        detected_count = _count_candidate_ingredients(cleaned_ingredients_text)
        notes.append('Restored full OCR text into the review box so no potential ingredient names are lost.')

    if uncertain_segments:
        notes.append(
            f'{len(uncertain_segments)} line(s) had lower OCR confidence or unusual symbols — check spelling before analyzing.'
        )

    return CleanedOcrOutput(
        raw_ocr_text=raw_ocr_text,
        cleaned_ingredients_text=cleaned_ingredients_text,
        detected_ingredient_count=detected_count,
        ocr_lines=ocr_line_items,
        uncertain_segments=uncertain_segments,
        extraction_notes=notes,
        has_uncertainty=bool(uncertain_segments) or not header_found,
    )
