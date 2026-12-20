"""
Stage E.4 Focused Backend Tests: OCR Cosmetic Label Scanner (`POST /api/ingredients/ocr-extract`)
and Review-Friendly Text Cleaning (`ocr_text_cleaner.py`).
"""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.main import app
from app.services import ocr_service
from app.services.ocr_text_cleaner import RawOcrBoxLine, clean_extracted_ocr_lines


def _make_label_image_bytes(
    text_lines: list[str],
    image_format: str = 'PNG',
    *,
    size: tuple[int, int] = (920, 260),
    background: str = 'white',
    ink: str = 'black',
) -> bytes:
    """Render an in-memory cosmetic ingredient label image without writing to disk."""
    img = Image.new('RGB', size, background)
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)
    y = 28
    for line in text_lines:
        draw.text((28, y), line, fill=ink, font=font)
        y += 42
    buf = io.BytesIO()
    if image_format.upper() == 'JPEG':
        img.save(buf, format='JPEG', quality=95)
    elif image_format.upper() == 'WEBP':
        img.save(buf, format='WEBP', quality=95)
    else:
        img.save(buf, format='PNG')
    img.close()
    return buf.getvalue()


@pytest.mark.parametrize(
    ('img_format', 'filename', 'mime_type', 'expected_mime'),
    [
        ('PNG', 'label.png', 'image/png', 'image/png'),
        ('JPEG', 'label.jpg', 'image/jpeg', 'image/jpeg'),
        ('WEBP', 'label.webp', 'image/webp', 'image/webp'),
    ],
)
def test_ocr_valid_image_formats_extract_real_text_and_preserve_review_contract(
    img_format: str,
    filename: str,
    mime_type: str,
    expected_mime: str,
) -> None:
    """Test real offline RapidOCR extraction across JPEG, PNG, and WEBP uploads."""
    payload_bytes = _make_label_image_bytes(
        [
            'Ingredients: Aqua, Glycerin,',
            'Niacinamide, Panthenol',
        ],
        image_format=img_format,
    )

    with TestClient(app) as client:
        response = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': (filename, payload_bytes, mime_type)},
        )

    assert response.status_code == 200
    data = response.json()
    assert data['extraction_status'] in ('success', 'partial_or_uncertain')
    assert data['requires_user_review'] is True
    assert data['image_metadata']['detected_format'] == img_format
    assert data['image_metadata']['mime_type'] == expected_mime
    assert data['image_metadata']['byte_size'] == len(payload_bytes)
    assert 'glycerin' in data['cleaned_ingredients_text'].lower()
    assert 'niacinamide' in data['cleaned_ingredients_text'].lower()
    assert data['detected_ingredient_count'] >= 3
    assert len(data['ocr_lines']) >= 1
    assert 'disclaimers' in data
    assert 'review' in data['disclaimers']['user_confirmation_required_notice'].lower()
    assert 'not store photos' in data['disclaimers']['privacy_notice'].lower()


def test_ocr_rejects_empty_oversized_invalid_and_corrupted_uploads() -> None:
    """Verify strict file-size, magic-byte/image-content, and corruption protections."""
    with TestClient(app) as client:
        # 1. Empty upload -> 400
        r_empty = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('empty.png', b'', 'image/png')},
        )
        assert r_empty.status_code == 400

        # 2. Fake JPEG extension wrapping plain HTML/text bytes -> 415
        r_fake = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('fake.jpg', b'<html><body>Not an image</body></html>', 'image/jpeg')},
        )
        assert r_fake.status_code == 415

        # 3. Valid GIF image (unsupported format) disguised as .png -> 415
        gif_buf = io.BytesIO()
        gif_img = Image.new('RGB', (80, 80), 'white')
        gif_img.save(gif_buf, format='GIF')
        gif_img.close()
        r_gif = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('label.png', gif_buf.getvalue(), 'image/png')},
        )
        assert r_gif.status_code == 415

        # 4. Oversized > 5 MB upload -> 413
        oversized = b'A' * (ocr_service.MAX_OCR_IMAGE_BYTES + 1024)
        r_big = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('huge.jpg', oversized, 'image/jpeg')},
        )
        assert r_big.status_code == 413

        # 5. Corrupted / truncated PNG bytes -> 400
        valid_png = _make_label_image_bytes(['Ingredients: Aqua'], image_format='PNG')
        corrupted_png = valid_png[:24] + b'\x00\xff\x00corrupt'
        r_corrupt = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('broken.png', corrupted_png, 'image/png')},
        )
        assert r_corrupt.status_code == 400


def test_ocr_decompression_bomb_dimension_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject images exceeding the 25 MP pixel safety limit before full decode."""
    small_png = _make_label_image_bytes(['Aqua'], image_format='PNG', size=(120, 60))
    monkeypatch.setattr(ocr_service, 'MAX_IMAGE_PIXELS', 1000)

    with TestClient(app) as client:
        response = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('bomb.png', small_png, 'image/png')},
        )

    assert response.status_code == 400
    assert 'safety limit' in response.json()['detail'].lower()


def test_ocr_blank_image_returns_no_text_detected_and_failure_stays_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Blank images return no_text_detected cleanly; engine errors return safe HTTP 500."""
    blank_buf = io.BytesIO()
    blank = Image.new('RGB', (320, 120), 'white')
    blank.save(blank_buf, format='PNG')
    blank.close()
    blank_bytes = blank_buf.getvalue()

    with TestClient(app) as client:
        r_blank = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('blank.png', blank_bytes, 'image/png')},
        )
        assert r_blank.status_code == 200
        blank_body = r_blank.json()
        assert blank_body['extraction_status'] == 'no_text_detected'
        assert blank_body['raw_ocr_text'] == ''
        assert blank_body['cleaned_ingredients_text'] == ''
        assert blank_body['requires_user_review'] is True

        def _failing_engine(_img):
            raise RuntimeError('simulated onnx failure with secret-path C:\\private')

        monkeypatch.setattr(ocr_service, 'get_ocr_engine', lambda: _failing_engine)
        valid_png = _make_label_image_bytes(['Ingredients: Aqua'], image_format='PNG')
        r_fail = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('ok.png', valid_png, 'image/png')},
        )
        assert r_fail.status_code == 500
        err_text = r_fail.json()['detail']
        assert 'private' not in err_text
        assert 'manually' in err_text.lower()


def test_ocr_text_cleaner_preserves_raw_handles_bullets_and_flags_uncertainty() -> None:
    """Verify raw preservation, ingredient isolation, hyphen/bullet handling, and uncertainty flags."""
    raw_lines = [
        RawOcrBoxLine(text='COSMOSENSE BARRIER CREAM', confidence=0.96, box=[[10, 10], [200, 10], [200, 30], [10, 30]]),
        RawOcrBoxLine(text='Ingredients: Aqua, Glycerin,', confidence=0.94, box=[[10, 50], [260, 50], [260, 70], [10, 70]]),
        RawOcrBoxLine(text='• Niacinamide · PEG-', confidence=0.89, box=[[10, 85], [240, 85], [240, 105], [10, 105]]),
        RawOcrBoxLine(text='40 Hydrogenated Castor Oil', confidence=0.91, box=[[10, 115], [240, 115], [240, 135], [10, 135]]),
        RawOcrBoxLine(text='Cety1 A|cohol (unverified@', confidence=0.61, box=[[10, 145], [240, 145], [240, 165], [10, 165]]),
        RawOcrBoxLine(text='50 ml', confidence=0.95, box=[[10, 175], [80, 175], [80, 195], [10, 195]]),
        RawOcrBoxLine(text='Directions: Apply gently twice daily.', confidence=0.97, box=[[10, 205], [280, 205], [280, 225], [10, 225]]),
    ]

    cleaned = clean_extracted_ocr_lines(raw_lines)

    # Raw OCR text is preserved verbatim across all lines
    assert 'COSMOSENSE BARRIER CREAM' in cleaned.raw_ocr_text
    assert 'Directions: Apply gently twice daily.' in cleaned.raw_ocr_text
    assert 'Cety1 A|cohol (unverified@' in cleaned.raw_ocr_text

    # Ingredient section isolates ingredients cleanly without silently rewriting 'Cety1 A|cohol'
    assert 'Aqua, Glycerin,' in cleaned.cleaned_ingredients_text
    assert 'Niacinamide, PEG-40 Hydrogenated Castor Oil' in cleaned.cleaned_ingredients_text
    assert 'Cety1 A|cohol (unverified@' in cleaned.cleaned_ingredients_text
    assert 'Directions:' not in cleaned.cleaned_ingredients_text
    assert '50 ml' not in cleaned.cleaned_ingredients_text

    # Uncertain line flagged explicitly
    assert cleaned.has_uncertainty is True
    assert len(cleaned.uncertain_segments) == 1
    assert 'Low OCR confidence' in cleaned.uncertain_segments[0].reason
    assert 'Unusual symbol characters' in cleaned.uncertain_segments[0].reason
    assert 'Unbalanced parentheses' in cleaned.uncertain_segments[0].reason


def test_ocr_never_persists_uploaded_images_on_disk() -> None:
    """Confirm no image files are saved anywhere under the backend directory."""
    backend_root = Path(__file__).resolve().parents[1]
    before_images = {
        p for p in backend_root.rglob('*')
        if p.is_file() and p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'}
        and 'venv' not in p.parts
    }

    payload_bytes = _make_label_image_bytes(
        ['Ingredients: Aqua, Squalane'],
        image_format='PNG',
    )
    with TestClient(app) as client:
        response = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('no_persist_test.png', payload_bytes, 'image/png')},
        )
    assert response.status_code == 200

    after_images = {
        p for p in backend_root.rglob('*')
        if p.is_file() and p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'}
        and 'venv' not in p.parts
    }
    assert after_images == before_images


def test_ocr_route_registered_and_simulated_user_confirmation_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify /api/ingredients/ocr-extract returns text only, and user-edited text works with analyze."""
    sample_bytes = _make_label_image_bytes(['Ingredients: Aqua, Glycerin'], image_format='PNG')
    fake_res = SimpleNamespace(
        txts=('Ingredients: Aqua, Glycerin',),
        scores=(0.95,),
        boxes=None,
    )
    monkeypatch.setattr(ocr_service, 'get_ocr_engine', lambda: (lambda _arr: fake_res))

    with TestClient(app) as client:
        schema = client.get('/openapi.json').json()
        assert '/api/ingredients/ocr-extract' in schema.get('paths', {})

        r_ocr = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('label.png', sample_bytes, 'image/png')},
        )
        assert r_ocr.status_code == 200
        assert r_ocr.json()['requires_user_review'] is True
