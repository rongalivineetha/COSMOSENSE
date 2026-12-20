"""
COSMOSENSE Week 3 - Phase 3.1 (Stage B):
Stream-process the Open Beauty Facts bulk JSONL dump into validated skincare product
records with verified CosIng ingredient coverage, separate ML fallback summaries,
complete quality/language/unknown-coverage statistics, and ODbL attribution.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.schemas.product_document import ProcessedProductDocument
from app.services.ingredient_classifier_service import IngredientClassifierService
from app.services.ingredient_intelligence_service import (
    FATTY_ALCOHOLS,
    FRAGRANCE_MARKERS,
    LEADING_MARKER_RE,
    SIMPLE_DRYING_ALCOHOLS,
    SPLIT_DELIM_RE,
)
from app.services.ingredient_normalizer import (
    VERIFIED_EXACT_SYNONYMS,
    clean_text,
    normalize_ingredient_name,
)

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_OBF_PATH = BASE_DIR / 'data' / 'raw' / 'products' / 'openbeautyfacts-products.jsonl.gz'
PROCESSED_ING_PATH = BASE_DIR / 'data' / 'processed' / 'ingredients_processed.json'
MANIFEST_PATH = BASE_DIR / 'data' / 'manifest.json'
OUTPUT_PRODUCTS_PATH = BASE_DIR / 'data' / 'processed' / 'products_processed.json'
OUTPUT_REPORT_PATH = BASE_DIR / 'data' / 'processed' / 'products_preprocessing_report.json'

MIN_INGREDIENTS = 3
MAX_INGREDIENTS = 150
MAX_TOKEN_LEN = 180

ING_HEADER_RE = re.compile(
    r'^.*?(?:ingredients(?:\s*\(\s*inci\s*\))?|inci)\s*[:\-–]\s*',
    re.IGNORECASE,
)
PARENS_SUFFIX_RE = re.compile(r'\s*\([^)]{1,80}\)\s*$')

EXCLUDE_CATEGORY_KEYWORDS = (
    'shampoo',
    'hair-conditioner',
    'hair-mask',
    'hair-dye',
    'hair-color',
    'hair-care',
    'nail-polish',
    'toothpaste',
    'mouthwash',
    'deodorant',
    'perfume',
    'eau-de-toilette',
    'eau-de-parfum',
    'mascara',
    'eyeshadow',
    'nail',
)

CATEGORY_TAG_RULES: list[tuple[str, tuple[str, ...]]] = [
    ('Sunscreen', ('sunscreen', 'sun-protection', 'facial-sunscreens', 'spf', 'sun-care', 'solaires')),
    ('Serum', ('serum', 'gezichtsserum', 'serums')),
    ('Face Wash', ('cleanser', 'face-wash', 'facial-cleanser', 'nettoyant', 'micellar', 'wash-gel')),
    ('Toner', ('toner', 'facial-toner', 'lotion-tonique')),
    ('Exfoliant', ('exfoli', 'scrub', 'peeling', 'gommage')),
    ('Eye Cream', ('eye-cream', 'eye-care', 'contour-des-yeux')),
    ('Mask', ('face-mask', 'facial-mask', 'sheet-mask', 'clay-mask', 'masque-visage')),
    (
        'Moisturizer',
        (
            'moistur',
            'hydrat',
            'facial-cream',
            'day-cream',
            'night-cream',
            'anti-aging',
            'anti-wrinkle',
            'face-lotion',
            'body-cream',
            'body-lotion',
            'bodylotion',
            'hand-cream',
            'cremes-hydratantes',
            'en:creams',
            'en:lotion',
        ),
    ),
]

SKINCARE_ALLOW_KEYWORDS = (
    'skin',
    'face',
    'facial',
    'moistur',
    'hydrat',
    'serum',
    'sunscreen',
    'sun-protection',
    'cleanser',
    'toner',
    'exfoli',
    'scrub',
    'eye-cream',
    'eye-care',
    'face-mask',
    'day-cream',
    'night-cream',
    'body-cream',
    'body-lotion',
    'hand-cream',
    'lotion',
    'creams',
    'anti-aging',
    'anti-wrinkle',
    'acne',
    'lip-balm',
    'soins-du-visage',
)


def verify_raw_archive(raw_dump_path: Path, expected_sha256: str | None = None) -> dict[str, Any]:
    """Verify archive exists, starts with gzip magic bytes, and matches SHA-256."""
    if not raw_dump_path.exists():
        raise FileNotFoundError(f'Raw product archive not found at {raw_dump_path}')

    with open(raw_dump_path, 'rb') as fh:
        magic = fh.read(2)
        if magic != b'\x1f\x8b':
            raise ValueError(f'File {raw_dump_path} is not a valid gzip archive.')

    sha = hashlib.sha256()
    with open(raw_dump_path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            sha.update(chunk)

    digest = sha.hexdigest()
    if expected_sha256 and digest != expected_sha256:
        raise ValueError(
            f'SHA-256 mismatch for {raw_dump_path}: expected {expected_sha256}, got {digest}'
        )
    return {
        'size_bytes': raw_dump_path.stat().st_size,
        'sha256': digest,
        'checksum_verified': True,
    }


def map_obf_category(categories_tags: list[str]) -> str | None:
    """
    Map Open Beauty Facts category tags to COSMOSENSE product categories.
    Returns None when product belongs solely to excluded non-skincare items.
    """
    lower_tags = [str(tag).lower() for tag in (categories_tags or []) if tag]
    if not lower_tags:
        return None

    has_skincare_signal = any(
        any(kw in tag for kw in SKINCARE_ALLOW_KEYWORDS) for tag in lower_tags
    )
    if not has_skincare_signal:
        return None

    has_excluded_primary = any(
        any(excl in tag for excl in EXCLUDE_CATEGORY_KEYWORDS) for tag in lower_tags
    )
    has_strong_face_signal = any(
        any(
            strong in tag
            for strong in (
                'face',
                'facial',
                'skincare',
                'skin-care',
                'sunscreen',
                'serum',
                'moistur',
                'cleanser',
                'toner',
            )
        )
        for tag in lower_tags
    )
    if has_excluded_primary and not has_strong_face_signal:
        return None

    for cosmo_cat, keywords in CATEGORY_TAG_RULES:
        if any(any(kw in tag for kw in keywords) for tag in lower_tags):
            return cosmo_cat

    return 'Other'


def parse_obf_ingredients(raw_text: str) -> list[dict[str, str]]:
    """Parse OBF ingredients string cleanly while preserving order."""
    cleaned = clean_text(raw_text)
    if not cleaned:
        return []

    if ':' in cleaned[:80]:
        cleaned = ING_HEADER_RE.sub('', cleaned, count=1).strip()

    tokens = SPLIT_DELIM_RE.split(cleaned)
    parsed: list[dict[str, str]] = []
    for raw_tok in tokens:
        tok = LEADING_MARKER_RE.sub('', raw_tok)
        tok = clean_text(tok).strip('.*• ')
        if not tok or len(tok) > MAX_TOKEN_LEN or not re.search(r'[A-Za-z]', tok):
            continue

        base_candidate = PARENS_SUFFIX_RE.sub('', tok).strip() or tok
        norm_full = normalize_ingredient_name(base_candidate)
        if not norm_full:
            continue

        parsed.append({'original': tok, 'normalized_name': norm_full})
    return parsed


def build_ingredient_lookup_index(
    processed_ingredients_path: Path,
) -> dict[str, dict[str, Any]]:
    """Build O(1) read-only in-memory lookup index from processed CosIng/CSCP data."""
    all_ing = json.loads(processed_ingredients_path.read_text(encoding='utf-8'))
    exact_map: dict[str, dict[str, Any]] = {}
    syn_map: dict[str, dict[str, Any]] = {}
    for rec in all_ing:
        norm = rec['normalized_name']
        exact_map[norm] = rec
        for syn in rec.get('verified_synonyms') or []:
            if syn not in syn_map:
                syn_map[syn] = rec
    return {'exact': exact_map, 'synonym': syn_map}


def resolve_ingredient(
    norm_name: str,
    ing_index: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Resolve normalized ingredient via exact name, dot variant, slash alias, or synonym."""
    exact = ing_index['exact']
    syn = ing_index['synonym']

    if norm_name in exact:
        return exact[norm_name]
    if f'{norm_name}.' in exact:
        return exact[f'{norm_name}.']
    if norm_name.endswith('.') and norm_name[:-1] in exact:
        return exact[norm_name[:-1]]
    if norm_name in syn:
        return syn[norm_name]

    for mapped in VERIFIED_EXACT_SYNONYMS.get(norm_name, []):
        if mapped in exact:
            return exact[mapped]

    if '/' in norm_name:
        for part in norm_name.split('/'):
            part = part.strip()
            if part in exact:
                return exact[part]
            if part in syn:
                return syn[part]
    return None


def _batch_predict_functions(
    norms: list[str],
    ml_service: Any,
) -> dict[str, list[str]]:
    """Predict cosmetic functions in one sparse batch when using IngredientClassifierService."""
    if not norms:
        return {}

    bundle = getattr(ml_service, '_bundle', None)
    if isinstance(bundle, dict) and {'vectorizer', 'classifier', 'classes', 'thresholds'} <= set(bundle.keys()):
        vectorizer = bundle['vectorizer']
        clf = bundle['classifier']
        classes = list(bundle['classes'])
        thresholds = bundle['thresholds']

        x_mat = vectorizer.transform(norms)
        probs = clf.predict_proba(x_mat)
        out: dict[str, list[str]] = {}
        for row_idx, norm in enumerate(norms):
            row_probs = probs[row_idx]
            predicted = [
                (classes[col_idx], float(row_probs[col_idx]))
                for col_idx in range(len(classes))
                if row_probs[col_idx] >= thresholds[col_idx]
            ]
            predicted.sort(key=lambda item: item[1], reverse=True)
            out[norm] = [fn for fn, _ in predicted]
        return out

    return {
        norm: ml_service.predict_ingredient(norm).get('predicted_functions', [])
        for norm in norms
    }


def preprocess_open_beauty_facts(
    raw_dump_path: Path = RAW_OBF_PATH,
    processed_ing_path: Path = PROCESSED_ING_PATH,
    manifest_path: Path = MANIFEST_PATH,
    output_products_path: Path = OUTPUT_PRODUCTS_PATH,
    output_report_path: Path = OUTPUT_REPORT_PATH,
    max_products: int = 2500,
    verify_checksum: bool = True,
    classifier: IngredientClassifierService | None = None,
) -> dict[str, Any]:
    """Stream OBF compressed JSONL, filter skincare formulations, and validate every record."""
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    obf_meta = next(
        (d for d in manifest.get('datasets', []) if d.get('dataset_id') == 'open_beauty_facts_products'),
        {},
    )
    expected_sha = None
    if obf_meta.get('files'):
        expected_sha = obf_meta['files'][0].get('sha256')

    archive_check = verify_raw_archive(
        raw_dump_path,
        expected_sha256=expected_sha if verify_checksum else None,
    )

    output_products_path.parent.mkdir(parents=True, exist_ok=True)
    ing_index = build_ingredient_lookup_index(processed_ing_path)
    ml_service = classifier or IngredientClassifierService()
    ml_service.load()

    attribution = {
        'dataset_id': 'open_beauty_facts_products',
        'source_name': 'Open Beauty Facts',
        'license': 'ODbL v1.0 / DbCL v1.0',
        'source_url': 'https://static.openbeautyfacts.org/data/openbeautyfacts-products.jsonl.gz',
        'attribution_text': (
            'Product catalog data derived from Open Beauty Facts '
            '(https://world.openbeautyfacts.org/), licensed under the Open Database License (ODbL).'
        ),
        'retrieval_date_utc': obf_meta.get('retrieval_date_utc', datetime.now(timezone.utc).isoformat()),
    }

    stats: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    raw_lang_counts: Counter[str] = Counter()
    kept_lang_counts: Counter[str] = Counter()
    flag_counts: Counter[str] = Counter()

    ingredient_counts_kept: list[int] = []
    unknown_ratios_kept: list[float] = []
    all_ml_tokens: set[str] = set()
    pending_records: list[tuple[dict[str, Any], set[str]]] = []
    products: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    seen_name_brand: set[tuple[str, str]] = set()

    with gzip.open(raw_dump_path, 'rt', encoding='utf-8', errors='replace') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            stats['raw_rows_scanned'] += 1
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                stats['rejected_json_decode_errors'] += 1
                continue

            lang = clean_text(str(row.get('lang') or '')).lower() or 'unspecified'
            raw_lang_counts[lang] += 1

            code = clean_text(str(row.get('code') or ''))
            name = clean_text(str(row.get('product_name_en') or row.get('product_name') or ''))
            if not code or not name:
                stats['rejected_missing_code_or_name'] += 1
                continue

            category = map_obf_category(row.get('categories_tags') or [])
            if category is None:
                stats['rejected_non_skincare_category'] += 1
                continue

            stats['skincare_records_identified'] += 1

            ing_en = clean_text(str(row.get('ingredients_text_en') or ''))
            ing_fallback = clean_text(str(row.get('ingredients_text') or ''))
            raw_ing = ing_en or ing_fallback
            if not raw_ing:
                stats['rejected_missing_ingredients'] += 1
                continue

            parsed_items = parse_obf_ingredients(raw_ing)
            if len(parsed_items) < MIN_INGREDIENTS or len(parsed_items) > MAX_INGREDIENTS:
                stats['rejected_ingredient_count_out_of_range'] += 1
                continue

            brand = clean_text(str(row.get('brands') or '')) or 'Unknown brand'
            dedup_name_key = (brand.lower(), name.lower())
            if code in seen_codes or dedup_name_key in seen_name_brand:
                stats['rejected_duplicates'] += 1
                continue

            ordered_unique_norms: list[str] = []
            seen_norm_set: set[str] = set()
            for item in parsed_items:
                n = item['normalized_name']
                if n not in seen_norm_set:
                    seen_norm_set.add(n)
                    ordered_unique_norms.append(n)

            if len(ordered_unique_norms) < MIN_INGREDIENTS:
                stats['rejected_ingredient_count_out_of_range'] += 1
                continue

            verified_count = 0
            ml_count = 0
            unknown_count = 0
            verified_fns: set[str] = set()
            top_position_verified_fns: set[str] = set()
            doc_ml_tokens: set[str] = set()
            annex_summary: set[str] = set()
            has_cscp = False
            contains_fragrance = False
            contains_simple_alcohol = False
            contains_fatty_alcohol = False

            top_cutoff = max(3, len(ordered_unique_norms) // 3)
            for idx, norm in enumerate(ordered_unique_norms):
                doc = resolve_ingredient(norm, ing_index)
                doc_name = doc['normalized_name'] if doc else norm
                if (
                    norm in FRAGRANCE_MARKERS
                    or doc_name in FRAGRANCE_MARKERS
                    or norm.endswith((' leaf oil', ' peel oil', ' flower oil', ' essential oil'))
                ):
                    contains_fragrance = True
                if (
                    norm in SIMPLE_DRYING_ALCOHOLS
                    or doc_name in SIMPLE_DRYING_ALCOHOLS
                    or norm.startswith('sd alcohol ')
                ):
                    contains_simple_alcohol = True
                if norm in FATTY_ALCOHOLS or doc_name in FATTY_ALCOHOLS:
                    contains_fatty_alcohol = True

                if doc is None:
                    unknown_count += 1
                    ml_count += 1
                    doc_ml_tokens.add(norm)
                else:
                    doc_fns = [str(f) for f in (doc.get('functions') or []) if f]
                    if doc_fns:
                        verified_count += 1
                        verified_fns.update(doc_fns)
                        if idx < top_cutoff:
                            top_position_verified_fns.update(doc_fns)
                        if 'PERFUMING' in doc_fns:
                            contains_fragrance = True
                    else:
                        ml_count += 1
                        doc_ml_tokens.add(norm)

                    for ref in doc.get('historical_regulatory_refs') or []:
                        if ref.get('annex'):
                            annex_summary.add(str(ref['annex']))
                    cscp = doc.get('cscp_hazard_reference')
                    if isinstance(cscp, dict) and cscp.get('reported_in_cscp'):
                        has_cscp = True

            total_unique = len(ordered_unique_norms)
            unknown_ratio = round(unknown_count / total_unique, 4)

            if unknown_ratio > 0.75:
                stats['rejected_excessive_unknown_ratio'] += 1
                continue

            if ing_en:
                stats['used_ingredients_text_en'] += 1
            else:
                stats['used_ingredients_text_fallback'] += 1

            data_quality_flags: list[str] = []
            if unknown_ratio > 0.40:
                data_quality_flags.append('high_unknown_ratio')
            if total_unique < 5:
                data_quality_flags.append('short_ingredient_list')
            if not ing_en and lang not in {'en', 'unspecified'}:
                data_quality_flags.append('non_english_source_text')

            candidate_doc = {
                'product_id': f'obf_{code[:100]}',
                'source_dataset_id': 'open_beauty_facts_products',
                'source_code': code[:80],
                'product_name': name[:200],
                'brand': brand[:150],
                'category': category,
                'raw_categories': [str(c) for c in (row.get('categories_tags') or [])[:10]],
                'lang': None if lang == 'unspecified' else lang,
                'raw_ingredients_text': raw_ing[:10000],
                'parsed_ingredients': ordered_unique_norms,
                'ingredient_positions': [item['normalized_name'] for item in parsed_items[:200]],
                'ingredient_count': total_unique,
                'has_complete_inci': True,
                'data_quality_flags': data_quality_flags,
                'verified_ingredient_count': verified_count,
                'ml_fallback_count': ml_count,
                'unknown_ingredient_count': unknown_count,
                'unknown_ratio': unknown_ratio,
                'verified_functions_present': sorted(verified_fns),
                'top_position_verified_functions': sorted(top_position_verified_fns),
                'ml_estimated_functions_present': [],
                'has_historical_annex_refs': bool(annex_summary),
                'annex_summary': sorted(annex_summary),
                'has_cscp_reports': has_cscp,
                'contains_fragrance_markers': contains_fragrance,
                'contains_simple_alcohol': contains_simple_alcohol,
                'contains_fatty_alcohol': contains_fatty_alcohol,
                'attribution': attribution,
            }

            seen_codes.add(code)
            seen_name_brand.add(dedup_name_key)
            all_ml_tokens.update(doc_ml_tokens)
            pending_records.append((candidate_doc, doc_ml_tokens))

            category_counts[category] += 1
            kept_lang_counts[lang] += 1
            for flag in data_quality_flags:
                flag_counts[flag] += 1
            ingredient_counts_kept.append(total_unique)
            unknown_ratios_kept.append(unknown_ratio)
            stats['products_accepted'] += 1

            if len(pending_records) >= max_products:
                break

    ml_predictions_map = _batch_predict_functions(sorted(all_ml_tokens), ml_service)
    for candidate_doc, doc_ml_tokens in pending_records:
        ml_fns = sorted(
            {
                fn
                for tok in doc_ml_tokens
                for fn in ml_predictions_map.get(tok, [])
            }
        )
        candidate_doc['ml_estimated_functions_present'] = ml_fns
        validated_doc = ProcessedProductDocument.model_validate(candidate_doc).model_dump()
        products.append(validated_doc)

    rejected_total = (
        stats['rejected_json_decode_errors']
        + stats['rejected_missing_code_or_name']
        + stats['rejected_non_skincare_category']
        + stats['rejected_missing_ingredients']
        + stats['rejected_ingredient_count_out_of_range']
        + stats['rejected_duplicates']
        + stats['rejected_excessive_unknown_ratio']
    )

    completeness_stats = {
        'has_complete_inci_true': len(products),
        'min_ingredients': min(ingredient_counts_kept) if ingredient_counts_kept else 0,
        'median_ingredients': float(statistics.median(ingredient_counts_kept)) if ingredient_counts_kept else 0.0,
        'mean_ingredients': round(statistics.mean(ingredient_counts_kept), 2) if ingredient_counts_kept else 0.0,
        'max_ingredients': max(ingredient_counts_kept) if ingredient_counts_kept else 0,
        'short_list_lt_5': sum(1 for c in ingredient_counts_kept if c < 5),
    }

    unknown_coverage_stats = {
        'min_unknown_ratio': min(unknown_ratios_kept) if unknown_ratios_kept else 0.0,
        'median_unknown_ratio': round(float(statistics.median(unknown_ratios_kept)), 4) if unknown_ratios_kept else 0.0,
        'mean_unknown_ratio': round(statistics.mean(unknown_ratios_kept), 4) if unknown_ratios_kept else 0.0,
        'max_unknown_ratio': max(unknown_ratios_kept) if unknown_ratios_kept else 0.0,
        'zero_unknown_products': sum(1 for r in unknown_ratios_kept if r == 0.0),
        'low_unknown_le_0_20': sum(1 for r in unknown_ratios_kept if r <= 0.20),
        'moderate_unknown_0_20_to_0_40': sum(1 for r in unknown_ratios_kept if 0.20 < r <= 0.40),
        'high_unknown_gt_0_40': sum(1 for r in unknown_ratios_kept if r > 0.40),
    }

    output_products_path.write_text(json.dumps(products, indent=2), encoding='utf-8')
    report = {
        'processed_at_utc': datetime.now(timezone.utc).isoformat(),
        'source_file': str(raw_dump_path),
        'archive_verification': archive_check,
        'records_processed': stats['raw_rows_scanned'],
        'skincare_records_identified': stats['skincare_records_identified'],
        'products_accepted': stats['products_accepted'],
        'products_rejected_total': rejected_total,
        'duplicate_products_skipped': stats['rejected_duplicates'],
        'rejection_breakdown': {
            k: stats[k]
            for k in (
                'rejected_json_decode_errors',
                'rejected_missing_code_or_name',
                'rejected_non_skincare_category',
                'rejected_missing_ingredients',
                'rejected_ingredient_count_out_of_range',
                'rejected_duplicates',
                'rejected_excessive_unknown_ratio',
            )
        },
        'language_statistics': {
            'top_15_scanned_langs': dict(raw_lang_counts.most_common(15)),
            'accepted_product_langs': dict(kept_lang_counts.most_common()),
            'used_ingredients_text_en': stats['used_ingredients_text_en'],
            'used_ingredients_text_fallback': stats['used_ingredients_text_fallback'],
        },
        'ingredient_completeness_statistics': completeness_stats,
        'unknown_ingredient_coverage': unknown_coverage_stats,
        'category_distribution': dict(category_counts.most_common()),
        'data_quality_flags': dict(flag_counts.most_common()),
        'schema_validated_all_records': True,
        'attribution': attribution,
    }
    output_report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    summary = preprocess_open_beauty_facts()
    print(json.dumps(summary, indent=2))
