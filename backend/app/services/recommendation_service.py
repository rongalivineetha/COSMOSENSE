"""
COSMOSENSE Week 3 - Stage C:
Explainable, rule-based Cosmetic Product Recommendation & Catalog Search service.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import PyMongoError

from app.database import get_database
from app.schemas.ingredient import (
    IngredientAnalyzeRequest,
    ProfileContextSummary,
)
from app.schemas.product_document import ProductAttribution
from app.schemas.recommendation import (
    CompatibilityTier,
    DataQualityIndicators,
    ProductAnalysisResponse,
    ProductSearchResponse,
    PublicProductSummary,
    RecommendationDisclaimers,
    RecommendationRequest,
    RecommendationResponse,
    RecommendationScoreBreakdown,
    RecommendedProductItem,
    RegulatoryAndHazardSummary,
    ScoreBreakdownItem,
    normalize_product_category,
)
from app.schemas.profile import SkinProfileResponse
from app.services import ingredient_intelligence_service, profile_service
from app.services.ingredient_classifier_service import IngredientClassifierService
from app.services.ingredient_intelligence_service import (
    CSCP_ABSENCE_DISCLAIMER,
    FATTY_ALCOHOLS,
    FRAGRANCE_MARKERS,
    HISTORICAL_COSING_NOTICE,
    MEDICAL_DISCLAIMER,
    ML_EVALUATION_LIMITATION,
    ML_SCORE_EXPLANATION,
    SIMPLE_DRYING_ALCOHOLS,
    _contains_token_or_phrase,
)
from app.services.ingredient_normalizer import VERIFIED_EXACT_SYNONYMS, clean_text, normalize_ingredient_name

PRODUCTS_COLLECTION = 'products'

ML_ESTIMATION_LABEL = (
    'Estimated by ML INCI pattern model (uncalibrated scores; NOT verified CosIng database facts).'
)
RECOMMENDATION_SCOPE_NOTICE = (
    'Product compatibility tiers and numeric scores are deterministic, rule-based formulation '
    'alignments against your declared cosmetic preferences and historical reference data. '
    'They do not represent clinical trials, allergy testing, or guaranteed safety.'
)
PRODUCT_CSCP_REPORTED_NOTICE = (
    'One or more ingredients match entries in California Safe Cosmetics Program (CSCP) reports '
    'under statutory hazard reporting criteria. A CSCP listing alone is NOT proof that a finished '
    'product is unsafe; absence from CSCP is likewise NOT proof of safety.'
)
PRODUCT_CSCP_NOT_REPORTED_NOTICE = (
    'No ingredients matched entries in the inspected California Safe Cosmetics Program (CSCP) '
    'dataset. Absence from CSCP is NOT proof of safety.'
)

PUBLIC_PRODUCT_PROJECTION: dict[str, int] = {
    '_id': 0,
    'product_id': 1,
    'source_dataset_id': 1,
    'source_code': 1,
    'product_name': 1,
    'brand': 1,
    'category': 1,
    'lang': 1,
    'raw_ingredients_text': 1,
    'parsed_ingredients': 1,
    'ingredient_positions': 1,
    'ingredient_count': 1,
    'has_complete_inci': 1,
    'data_quality_flags': 1,
    'verified_ingredient_count': 1,
    'ml_fallback_count': 1,
    'unknown_ingredient_count': 1,
    'unknown_ratio': 1,
    'verified_functions_present': 1,
    'top_position_verified_functions': 1,
    'ml_estimated_functions_present': 1,
    'has_historical_annex_refs': 1,
    'annex_summary': 1,
    'has_cscp_reports': 1,
    'contains_fragrance_markers': 1,
    'contains_simple_alcohol': 1,
    'contains_fatty_alcohol': 1,
    'attribution': 1,
}

DEFAULT_OBF_ATTRIBUTION = ProductAttribution(
    dataset_id='open_beauty_facts_products',
    source_name='Open Beauty Facts',
    license='ODbL v1.0 / DbCL v1.0',
    source_url='https://static.openbeautyfacts.org/data/openbeautyfacts-products.jsonl.gz',
    attribution_text=(
        'Product catalog data derived from Open Beauty Facts '
        '(https://world.openbeautyfacts.org/), licensed under the Open Database License (ODbL).'
    ),
    retrieval_date_utc='2026-12-07T04:35:28.394738+00:00',
)

# Deterministic concern rules mapped to verified CosIng cosmetic functions and INCI actives
CONCERN_FUNCTION_RULES: tuple[tuple[tuple[str, ...], str, set[str], set[str], float], ...] = (
    (
        ('dryness', 'dehydrated', 'hydration', 'moisture', 'barrier', 'flaking'),
        'hydration & barrier conditioning roles',
        {'HUMECTANT', 'EMOLLIENT', 'SKIN PROTECTING'},
        {'glycerin', 'sodium hyaluronate', 'panthenol', 'squalane', 'butyrospermum parkii butter', 'ceramide np'},
        8.0,
    ),
    (
        ('acne', 'blemish', 'breakout', 'pores', 'blackhead', 'oiliness', 'sebum'),
        'pore-clarifying / sebum-balancing roles',
        {'KERATOLYTIC', 'ANTIMICROBIAL', 'ASTRINGENT', 'CLEANSING'},
        {'salicylic acid', 'niacinamide', 'zinc pca', 'azelaic acid'},
        8.0,
    ),
    (
        ('dark spots', 'pigmentation', 'hyperpigmentation', 'dullness', 'brightening', 'uneven', 'aging', 'wrinkle', 'fine lines', 'anti-aging', 'sun'),
        'antioxidant / UV-protection / tone-conditioning roles',
        {'ANTIOXIDANT', 'UV FILTER', 'BLEACHING', 'KERATOLYTIC'},
        {'niacinamide', 'ascorbic acid', 'tocopherol', 'tocopheryl acetate', 'retinol'},
        8.0,
    ),
    (
        ('redness', 'sensitivity', 'irritation', 'calm', 'soothing', 'rosacea'),
        'soothing & skin-protecting roles',
        {'SOOTHING', 'SKIN PROTECTING'},
        {'panthenol', 'allantoin', 'bisabolol', 'centella asiatica extract'},
        6.0,
    ),
)

EXFOLIATING_ACIDS = {'glycolic acid', 'salicylic acid', 'lactic acid', 'mandelic acid'}


def build_disclaimers() -> RecommendationDisclaimers:
    """Return consistent regulatory, ML, non-medical, and scope disclaimers."""
    return RecommendationDisclaimers(
        cosing_historical_notice=HISTORICAL_COSING_NOTICE,
        cscp_notice=CSCP_ABSENCE_DISCLAIMER,
        ml_prediction_notice=f'{ML_SCORE_EXPLANATION} {ML_EVALUATION_LIMITATION}',
        medical_disclaimer=MEDICAL_DISCLAIMER,
        recommendation_scope_notice=RECOMMENDATION_SCOPE_NOTICE,
    )


def _get_products_collection() -> AsyncCollection:
    """Return MongoDB products collection or raise HTTP 503 if disconnected."""
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Database connection is not available.',
        )
    return db[PRODUCTS_COLLECTION]


def _build_attribution(doc: dict[str, Any]) -> ProductAttribution:
    raw = doc.get('attribution')
    if isinstance(raw, dict):
        try:
            return ProductAttribution.model_validate(raw)
        except Exception:  # noqa: BLE001
            pass
    return DEFAULT_OBF_ATTRIBUTION


def _to_public_product_summary(doc: dict[str, Any]) -> PublicProductSummary:
    """Project a stored product document into safe public summary fields."""
    return PublicProductSummary(
        product_id=str(doc['product_id']),
        product_name=str(doc['product_name']),
        brand=str(doc['brand']),
        category=doc['category'],
        lang=doc.get('lang'),
        ingredient_count=int(doc.get('ingredient_count') or len(doc.get('parsed_ingredients') or [])),
        has_complete_inci=bool(doc.get('has_complete_inci', False)),
        verified_ingredient_count=int(doc.get('verified_ingredient_count', 0)),
        ml_fallback_count=int(doc.get('ml_fallback_count', 0)),
        unknown_ingredient_count=int(doc.get('unknown_ingredient_count', 0)),
        unknown_ratio=float(doc.get('unknown_ratio', 0.0)),
        data_quality_flags=[str(f) for f in (doc.get('data_quality_flags') or [])],
        verified_functions_present=[str(f) for f in (doc.get('verified_functions_present') or [])],
        ml_estimated_functions_present=[str(f) for f in (doc.get('ml_estimated_functions_present') or [])],
        ml_estimation_label=ML_ESTIMATION_LABEL,
        contains_fragrance_markers=bool(doc.get('contains_fragrance_markers', False)),
        contains_simple_alcohol=bool(doc.get('contains_simple_alcohol', False)),
        contains_fatty_alcohol=bool(doc.get('contains_fatty_alcohol', False)),
        has_historical_annex_refs=bool(doc.get('has_historical_annex_refs', False)),
        annex_summary=[str(a) for a in (doc.get('annex_summary') or [])],
        has_cscp_reports=bool(doc.get('has_cscp_reports', False)),
        attribution=_build_attribution(doc),
    )


def _detect_ingredient_markers(doc: dict[str, Any]) -> dict[str, Any]:
    """Detect simple vs fatty alcohols and fragrance markers from stored flags + parsed INCI."""
    parsed = [normalize_ingredient_name(x) for x in (doc.get('parsed_ingredients') or []) if normalize_ingredient_name(x)]
    simple_hits: list[str] = []
    fatty_hits: list[str] = []
    fragrance_hits: list[str] = []

    for norm in parsed:
        if norm in SIMPLE_DRYING_ALCOHOLS or norm.startswith('sd alcohol '):
            simple_hits.append(norm)
        elif norm in FATTY_ALCOHOLS:
            fatty_hits.append(norm)

        if (
            norm in FRAGRANCE_MARKERS
            or norm.endswith((' leaf oil', ' peel oil', ' flower oil', ' essential oil'))
        ):
            fragrance_hits.append(norm)

    has_simple = bool(doc.get('contains_simple_alcohol', False)) or bool(simple_hits)
    has_fatty = bool(doc.get('contains_fatty_alcohol', False)) or bool(fatty_hits)
    has_fragrance = bool(doc.get('contains_fragrance_markers', False)) or bool(fragrance_hits)

    return {
        'parsed': parsed,
        'simple_hits': simple_hits,
        'fatty_hits': fatty_hits,
        'fragrance_hits': fragrance_hits,
        'has_simple': has_simple,
        'has_fatty': has_fatty,
        'has_fragrance': has_fragrance,
    }


def _find_allergy_matches(
    allergies: list[str],
    parsed_ingredients: list[str],
    has_fragrance: bool,
    verified_functions: set[str],
) -> list[str]:
    """Match profile declared allergies deterministically against parsed ingredients & synonyms."""
    alerts: list[str] = []
    if not allergies:
        return alerts

    for allergy in allergies:
        allergy_norm = normalize_ingredient_name(allergy)
        if not allergy_norm:
            continue

        matched_tokens: list[str] = []
        for ing in parsed_ingredients:
            candidates = {ing, *(s.lower() for s in VERIFIED_EXACT_SYNONYMS.get(ing, []))}
            if any(
                allergy_norm == cand or _contains_token_or_phrase(cand, allergy_norm)
                for cand in candidates
            ):
                matched_tokens.append(ing)

        fragrance_allergy = allergy_norm in {'fragrance', 'parfum', 'perfume'} and (
            has_fragrance or 'PERFUMING' in verified_functions
        )

        if matched_tokens:
            sample = ', '.join(matched_tokens[:3])
            alerts.append(
                f'Allergy match for "{allergy}": detected ingredient(s) [{sample}]. '
                'Mandatory exclusion applied (not_recommended).'
            )
        elif fragrance_allergy:
            alerts.append(
                f'Allergy match for "{allergy}": perfuming/fragrance markers present in formulation. '
                'Mandatory exclusion applied (not_recommended).'
            )

    return alerts


def _score_skin_type(
    skin_type: str,
    category: str,
    verified_fns: set[str],
    top_verified_fns: set[str],
    ml_only_fns: set[str],
    has_simple: bool,
    has_fatty: bool,
    has_fragrance: bool,
    parsed_set: set[str],
) -> tuple[float, float, list[str], list[str]]:
    """Return (verified_and_rule_points, ml_points, positive_reasons, caution_reasons)."""
    points = 0.0
    ml_points = 0.0
    positives: list[str] = []
    cautions: list[str] = []
    skin = skin_type.lower()

    def _add_fn_points(targets: set[str], top_w: float, base_w: float, cap: float, ml_w: float = 0.75) -> None:
        nonlocal points, ml_points
        earned = 0.0
        for fn in sorted(targets):
            if fn in top_verified_fns:
                earned += top_w
            elif fn in verified_fns:
                earned += base_w
        earned = min(earned, cap)
        points += earned
        if earned > 0:
            matched_list = ', '.join(sorted(targets & verified_fns))
            positives.append(
                f'Verified database functions aligned with {skin} skin: {matched_list}.'
            )
        else:
            ml_hits = sorted(targets & ml_only_fns)
            if ml_hits:
                ml_bonus = min(1.5, len(ml_hits) * ml_w)
                ml_points += ml_bonus
                positives.append(
                    f'Estimated skin-type alignment via ML function prediction (ML estimate - not a verified database fact): {", ".join(ml_hits)}.'
                )

    if skin == 'dry':
        _add_fn_points({'HUMECTANT', 'EMOLLIENT', 'SKIN PROTECTING'}, 4.0, 2.5, 11.0)
        if has_fatty and not has_simple:
            points += 2.0
            positives.append('Contains conditioning fatty alcohol(s) supportive for dry skin barrier feel.')
        if has_simple:
            points -= 8.0
            cautions.append('Contains simple/volatile alcohol(s) which may feel drying for dry skin.')
        if category in {'Moisturizer', 'Serum', 'Eye Cream'} and 'CLEANSING' in top_verified_fns and 'EMULSIFYING' not in top_verified_fns:
            points -= 2.5
            cautions.append('Top-position cleansing surfactant listed in leave-on formulation.')
    elif skin == 'oily':
        _add_fn_points({'ASTRINGENT', 'ANTIMICROBIAL', 'KERATOLYTIC', 'CLEANSING', 'HUMECTANT'}, 3.5, 2.0, 10.0)
        if category in {'Serum', 'Face Wash', 'Toner', 'Exfoliant'}:
            points += 3.0
            positives.append(f'Lightweight/cleansing category ({category}) aligns well with oily skin routines.')
        elif category == 'Moisturizer' and {'EMOLLIENT', 'SKIN PROTECTING'} <= top_verified_fns:
            points -= 2.0
            cautions.append('Rich top-position emollients/protectants may feel heavy on oily skin.')
    elif skin == 'sensitive':
        if not has_fragrance:
            points += 8.0
            positives.append('No common fragrance or perfuming markers detected for sensitive-skin preference.')
        else:
            points -= 10.0
            cautions.append('Contains fragrance/perfuming markers often patch-tested for sensitive skin.')
        if not has_simple:
            points += 4.0
        else:
            points -= 8.0
            cautions.append('Contains simple/volatile alcohol(s) that may feel harsh on sensitive skin.')
        if 'SOOTHING' in verified_fns or 'SKIN PROTECTING' in verified_fns:
            points += 3.0
            positives.append('Contains verified skin-protecting or soothing functional ingredient(s).')
        if parsed_set & EXFOLIATING_ACIDS:
            points -= 4.0
            cautions.append('Contains exfoliating acid(s); tolerance depends on formulation pH and percentage.')
    elif skin == 'combination':
        _add_fn_points({'HUMECTANT', 'SKIN CONDITIONING', 'ANTIOXIDANT', 'SOOTHING'}, 3.0, 2.0, 10.0)
        if has_simple:
            points -= 4.0
            cautions.append('Contains simple/volatile alcohol(s) which may over-dry drier facial zones.')
    else:  # normal
        _add_fn_points({'HUMECTANT', 'ANTIOXIDANT', 'SKIN CONDITIONING', 'EMOLLIENT', 'UV FILTER'}, 3.0, 2.0, 11.0)
        if has_simple:
            points -= 3.0
            cautions.append('Contains simple/volatile alcohol(s).')

    return round(max(-15.0, min(15.0, points)), 2), round(min(2.0, ml_points), 2), positives, cautions


def _score_skin_concerns(
    concerns: list[str],
    verified_fns: set[str],
    ml_only_fns: set[str],
    parsed_set: set[str],
    has_fragrance: bool,
    has_simple: bool,
) -> tuple[float, float, list[str], list[str]]:
    """Score skin concerns using verified CosIng roles first and capped ML fallback second."""
    concerns_text = ' | '.join(c.lower() for c in concerns)
    points = 0.0
    ml_points = 0.0
    positives: list[str] = []
    cautions: list[str] = []

    for keywords, label, target_fns, target_ings, max_pts in CONCERN_FUNCTION_RULES:
        if not any(kw in concerns_text for kw in keywords):
            continue

        verified_fn_hits = sorted(target_fns & verified_fns)
        ing_hits = sorted(target_ings & parsed_set)
        if verified_fn_hits or ing_hits:
            earned = min(max_pts, len(verified_fn_hits) * 3.0 + len(ing_hits) * 2.5)
            points += earned
            evidence = ', '.join((ing_hits or verified_fn_hits)[:3])
            positives.append(
                f'Verified database ingredients/functions support {label} ({evidence}).'
            )
        else:
            ml_hits = sorted(target_fns & ml_only_fns)
            if ml_hits:
                ml_bonus = min(1.0, len(ml_hits) * 0.75)
                ml_points += ml_bonus
                positives.append(
                    f'ML-estimated function suggests possible {label} ({", ".join(ml_hits)}; ML estimate - not a verified database fact).'
                )

    if any(kw in concerns_text for kw in ('redness', 'sensitivity', 'irritation', 'rosacea')):
        if has_fragrance or has_simple:
            points -= 6.0
            cautions.append('Fragrance or simple alcohol markers conflict with redness/sensitivity concern.')

    return round(max(-8.0, min(16.0, points)), 2), round(min(1.5, ml_points), 2), positives, cautions


def score_product_for_profile(
    doc: dict[str, Any],
    profile: SkinProfileResponse,
    rank: int = 0,
) -> RecommendedProductItem:
    """Deterministically evaluate, score, and tier a single product against an authorized profile."""
    markers = _detect_ingredient_markers(doc)
    parsed = markers['parsed']
    parsed_set = set(parsed)
    has_fragrance = markers['has_fragrance']
    has_simple = markers['has_simple']
    has_fatty = markers['has_fatty']

    ingredient_count = int(doc.get('ingredient_count') or len(parsed))
    has_complete_inci = bool(doc.get('has_complete_inci', False))
    verified_count = int(doc.get('verified_ingredient_count', 0))
    ml_count = int(doc.get('ml_fallback_count', 0))
    unknown_count = int(doc.get('unknown_ingredient_count', 0))
    unknown_ratio = float(doc.get('unknown_ratio', 0.0))
    flags = [str(f) for f in (doc.get('data_quality_flags') or [])]

    verified_list = [str(f).upper() for f in (doc.get('verified_functions_present') or []) if f]
    top_verified_list = [str(f).upper() for f in (doc.get('top_position_verified_functions') or []) if f]
    ml_list = [str(f).upper() for f in (doc.get('ml_estimated_functions_present') or []) if f]

    verified_fns = set(verified_list)
    top_verified_fns = set(top_verified_list)
    ml_only_fns = set(ml_list) - verified_fns

    positive_reasons: list[str] = []
    caution_reasons: list[str] = []
    components: list[ScoreBreakdownItem] = [
        ScoreBreakdownItem(
            component='base_score',
            points=55.0,
            source_basis='baseline',
            note='Neutral formulation baseline before profile alignment and quality checks.',
        )
    ]

    # 1. Allergy hard gate
    allergy_alerts = _find_allergy_matches(profile.allergies, parsed, has_fragrance, verified_fns)
    allergy_override = bool(allergy_alerts)

    # 2. Skin type + concerns
    skin_pts, ml_skin_pts, skin_pos, skin_caut = _score_skin_type(
        skin_type=profile.skin_type,
        category=str(doc.get('category', 'Other')),
        verified_fns=verified_fns,
        top_verified_fns=top_verified_fns,
        ml_only_fns=ml_only_fns,
        has_simple=has_simple,
        has_fatty=has_fatty,
        has_fragrance=has_fragrance,
        parsed_set=parsed_set,
    )
    concern_pts, ml_concern_pts, conc_pos, conc_caut = _score_skin_concerns(
        concerns=profile.skin_concerns,
        verified_fns=verified_fns,
        ml_only_fns=ml_only_fns,
        parsed_set=parsed_set,
        has_fragrance=has_fragrance,
        has_simple=has_simple,
    )
    positive_reasons.extend(skin_pos)
    positive_reasons.extend(conc_pos)
    caution_reasons.extend(skin_caut)
    caution_reasons.extend(conc_caut)

    # 3. Formulation preferences (fragrance-free & alcohol-free with fatty-alcohol distinction)
    pref_pts = 0.0
    pref_cap_required = False
    fatty_note: str | None = None

    if has_fatty and not has_simple:
        fatty_sample = ', '.join(markers['fatty_hits'][:3]) or 'fatty alcohol'
        fatty_note = (
            f'Contains conditioning fatty alcohol ({fatty_sample}), distinct from simple drying/volatile alcohols.'
        )

    if profile.additional_preferences.fragrance_free:
        if has_fragrance:
            pref_pts -= 15.0
            pref_cap_required = True
            frag_sample = ', '.join(markers['fragrance_hits'][:3]) or 'perfuming ingredient'
            caution_reasons.append(
                f'Fragrance-free preference conflict: fragrance/perfuming component detected ({frag_sample}).'
            )
        else:
            pref_pts += 5.0
            positive_reasons.append('Matches fragrance-free preference (no common fragrance markers detected).')

    if profile.additional_preferences.alcohol_free:
        if has_simple:
            pref_pts -= 15.0
            pref_cap_required = True
            alc_sample = ', '.join(markers['simple_hits'][:3]) or 'simple alcohol'
            caution_reasons.append(
                f'Alcohol-free preference conflict: simple/volatile drying alcohol detected ({alc_sample}).'
            )
        elif has_fatty:
            pref_pts += 3.0
            positive_reasons.append(
                f'Matches alcohol-free preference regarding simple drying alcohols ({fatty_note}).'
            )
        else:
            pref_pts += 5.0
            positive_reasons.append('Matches alcohol-free preference (no simple or volatile alcohols detected).')

    # 4. Data quality & verification coverage (verified DB evidence weighted above ML)
    qual_pts = 0.0
    insufficient_data = (
        (not has_complete_inci)
        or ingredient_count < 3
        or len(parsed) < 3
        or verified_count == 0
        or unknown_ratio > 0.75
    )
    unknown_cap_applied = unknown_ratio > 0.40

    if ingredient_count > 0:
        verified_cov = verified_count / ingredient_count
        if verified_cov >= 0.75 and not insufficient_data:
            qual_pts += 8.0
            positive_reasons.append(
                f'High CosIng database coverage ({verified_count}/{ingredient_count} ingredients verified).'
            )
        elif verified_cov >= 0.50 and not insufficient_data:
            qual_pts += 4.0

    if unknown_cap_applied:
        qual_pts -= 12.0
        caution_reasons.append(
            f'Unknown ingredient ratio is {unknown_ratio:.1%} (> 40% threshold); compatibility capped at use_with_caution.'
        )
    elif unknown_ratio > 0.20:
        qual_pts -= 4.0
        caution_reasons.append(
            f'Moderate proportion of unrecognized ingredients ({unknown_ratio:.1%} unknown in CosIng).'
        )

    if 'short_ingredient_list' in flags or ingredient_count < 5:
        qual_pts -= 3.0
        caution_reasons.append('Short ingredient list (< 5 entries); inspect source packaging for completeness.')
    if 'non_english_source_text' in flags:
        qual_pts -= 2.0
        caution_reasons.append('Derived from non-English source ingredient text; localized terms may reduce database coverage.')
    if insufficient_data:
        qual_pts -= 20.0
        caution_reasons.append(
            'Missing or insufficient verified ingredient data; cannot assign a positive recommendation tier.'
        )

    # Strict cap on ML bonus so verified database functions always carry substantially greater weight
    ml_bonus_pts = round(min(2.5, ml_skin_pts + ml_concern_pts), 2)

    # 5. Historical regulatory & CSCP notices
    has_annex = bool(doc.get('has_historical_annex_refs', False))
    annex_summary = [str(a) for a in (doc.get('annex_summary') or [])]
    has_cscp = bool(doc.get('has_cscp_reports', False))

    reg_pts = 0.0
    annex_cap_required = False
    if has_annex and 'Annex II' in annex_summary:
        reg_pts -= 12.0
        annex_cap_required = True
        caution_reasons.append(
            'Historical EU CosIng Annex II match in 2016-02-15 snapshot (informational snapshot only; verify current regulatory status).'
        )

    cscp_text = PRODUCT_CSCP_REPORTED_NOTICE if has_cscp else PRODUCT_CSCP_NOT_REPORTED_NOTICE
    if has_cscp:
        caution_reasons.append(
            'Contains ingredient(s) listed in California Safe Cosmetics Program (CSCP) reports; CSCP reporting alone is not proof that this product is unsafe.'
        )

    # Build transparent component list
    components.extend(
        [
            ScoreBreakdownItem(
                component='skin_type_alignment',
                points=skin_pts,
                source_basis='verified_database',
                note=f'Verified ingredient function and formulation alignment for {profile.skin_type} skin.',
            ),
            ScoreBreakdownItem(
                component='skin_concern_alignment',
                points=concern_pts,
                source_basis='verified_database',
                note='Verified ingredient/function match against declared skin concerns.',
            ),
            ScoreBreakdownItem(
                component='preference_alignment',
                points=round(pref_pts, 2),
                source_basis='rule_based_profile',
                note='Fragrance-free and simple vs. fatty alcohol preference rules.',
            ),
            ScoreBreakdownItem(
                component='verification_and_data_quality',
                points=round(qual_pts, 2),
                source_basis='data_quality',
                note='Verified CosIng database coverage, completeness, and unknown-ratio penalties.',
            ),
            ScoreBreakdownItem(
                component='ml_estimated_functions_bonus',
                points=ml_bonus_pts,
                source_basis='ml_estimated',
                note='Lower-weight supplementary signal from uncalibrated ML function estimates.',
            ),
            ScoreBreakdownItem(
                component='historical_regulatory_notice',
                points=round(reg_pts, 2),
                source_basis='regulatory_notice',
                note='Informational historical CosIng Annex check (2016-02-15 snapshot).',
            ),
        ]
    )

    raw_score = round(55.0 + skin_pts + concern_pts + pref_pts + qual_pts + ml_bonus_pts + reg_pts, 2)
    clamped = round(max(0.0, min(100.0, raw_score)), 2)

    # Strict tier precedence (Mandatory Rules 1, 5, 6)
    tier_cap_applied: str | None = None
    if allergy_override:
        tier: CompatibilityTier = 'not_recommended'
        tier_cap_applied = 'allergy_override'
        final_score = min(clamped, 20.0)
        components.append(
            ScoreBreakdownItem(
                component='allergy_override',
                points=round(final_score - clamped, 2),
                source_basis='rule_based_profile',
                note='Declared allergy match overrides positive score and forces not_recommended.',
            )
        )
    elif insufficient_data:
        tier = 'insufficient_data'
        tier_cap_applied = 'insufficient_ingredient_data'
        final_score = min(clamped, 40.0)
    else:
        if clamped >= 68.0:
            tier = 'aligned_with_profile'
        elif clamped >= 45.0:
            tier = 'use_with_caution'
        else:
            tier = 'not_recommended'

        if tier == 'aligned_with_profile' and unknown_cap_applied:
            tier = 'use_with_caution'
            tier_cap_applied = 'unknown_ratio_above_40_percent'
        elif tier == 'aligned_with_profile' and (pref_cap_required or annex_cap_required):
            tier = 'use_with_caution'
            tier_cap_applied = 'preference_or_historical_annex_caution'
        final_score = clamped

    if has_annex:
        hist_notice = (
            f'Historical Annex reference(s): {", ".join(annex_summary)}. '
            + HISTORICAL_COSING_NOTICE
        )
    else:
        hist_notice = 'No historical CosIng Annex II-VI references matched in product records. ' + HISTORICAL_COSING_NOTICE

    dq_note = (
        f'{verified_count} verified CosIng ingredient(s), {ml_count} ML-fallback ingredient(s), '
        f'{unknown_count} unrecognized token(s) ({unknown_ratio:.1%} unknown ratio).'
    )

    return RecommendedProductItem(
        rank=rank,
        product_id=str(doc['product_id']),
        product_name=str(doc['product_name']),
        brand=str(doc['brand']),
        category=doc['category'],
        compatibility_tier=tier,
        compatibility_score=round(final_score, 2),
        score_breakdown=RecommendationScoreBreakdown(
            base_score=55.0,
            skin_type_points=skin_pts,
            skin_concern_points=concern_pts,
            preference_points=round(pref_pts, 2),
            verification_quality_points=round(qual_pts, 2),
            ml_estimated_bonus_points=ml_bonus_pts,
            regulatory_notice_points=round(reg_pts, 2),
            allergy_override_applied=allergy_override,
            tier_cap_applied=tier_cap_applied,
            raw_score=raw_score,
            final_score=round(final_score, 2),
            components=components,
        ),
        positive_reasons=positive_reasons,
        caution_reasons=caution_reasons,
        allergy_alerts=allergy_alerts,
        verified_ingredient_count=verified_count,
        ml_estimated_ingredient_count=ml_count,
        unknown_ingredient_count=unknown_count,
        verified_functions_present=verified_list,
        ml_estimated_functions_present=ml_list,
        ml_estimation_label=ML_ESTIMATION_LABEL,
        contains_fragrance_markers=has_fragrance,
        contains_simple_alcohol=has_simple,
        contains_fatty_alcohol=has_fatty,
        fatty_alcohol_note=fatty_note,
        data_quality=DataQualityIndicators(
            ingredient_count=ingredient_count,
            has_complete_inci=has_complete_inci,
            verified_ingredient_count=verified_count,
            ml_fallback_count=ml_count,
            unknown_ingredient_count=unknown_count,
            unknown_ratio=unknown_ratio,
            data_quality_flags=flags,
            unknown_cap_applied=unknown_cap_applied,
            insufficient_data_applied=insufficient_data,
            note=dq_note,
        ),
        regulatory_notices=RegulatoryAndHazardSummary(
            has_historical_annex_refs=has_annex,
            annex_summary=annex_summary,
            historical_snapshot_date='2016-02-15',
            historical_notice=hist_notice,
            has_cscp_reports=has_cscp,
            cscp_notice=cscp_text,
        ),
        attribution=_build_attribution(doc),
    )


def _tier_sort_priority(tier: CompatibilityTier) -> int:
    order = {
        'aligned_with_profile': 0,
        'use_with_caution': 1,
        'insufficient_data': 2,
        'not_recommended': 3,
    }
    return order[tier]


def _profile_summary(profile: SkinProfileResponse) -> ProfileContextSummary:
    return ProfileContextSummary(
        profile_id=profile.profile_id,
        skin_type=profile.skin_type,
        skin_concerns=profile.skin_concerns,
        allergies=profile.allergies,
        fragrance_free=profile.additional_preferences.fragrance_free,
        alcohol_free=profile.additional_preferences.alcohol_free,
    )


async def generate_recommendations(
    payload: RecommendationRequest,
    x_profile_token: str | None,
    *,
    products_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
) -> RecommendationResponse:
    """Authenticate profile ownership, evaluate MongoDB skincare products, and rank deterministically."""
    fetch_profile = get_profile_fn or profile_service.get_profile
    profile = await fetch_profile(payload.profile_id, x_profile_token)

    products_col = products_collection if products_collection is not None else _get_products_collection()
    mongo_filter: dict[str, Any] = {}
    if payload.category is not None:
        mongo_filter['category'] = payload.category
    if payload.search_query:
        escaped = re.escape(payload.search_query)
        mongo_filter['$or'] = [
            {'product_name': {'$regex': escaped, '$options': 'i'}},
            {'brand': {'$regex': escaped, '$options': 'i'}},
        ]

    try:
        cursor = products_col.find(mongo_filter, PUBLIC_PRODUCT_PROJECTION)
        raw_products = [doc async for doc in cursor]
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve cosmetic products from database.',
        ) from exc

    scored_all = [score_product_for_profile(doc, profile) for doc in raw_products]
    tier_counts: dict[CompatibilityTier, int] = {
        'aligned_with_profile': 0,
        'use_with_caution': 0,
        'not_recommended': 0,
        'insufficient_data': 0,
    }
    for item in scored_all:
        tier_counts[item.compatibility_tier] += 1

    allowed_tiers: set[CompatibilityTier] = {'aligned_with_profile'}
    if payload.include_caution:
        allowed_tiers.add('use_with_caution')
    if payload.include_not_recommended:
        allowed_tiers.update({'not_recommended', 'insufficient_data'})

    filtered = [item for item in scored_all if item.compatibility_tier in allowed_tiers]
    filtered.sort(
        key=lambda item: (
            _tier_sort_priority(item.compatibility_tier),
            -item.compatibility_score,
            item.data_quality.unknown_ratio,
            item.product_name.lower(),
        )
    )

    top_items: list[RecommendedProductItem] = []
    for idx, item in enumerate(filtered[: payload.limit], start=1):
        top_items.append(item.model_copy(update={'rank': idx}))

    return RecommendationResponse(
        profile_context=_profile_summary(profile),
        total_products_evaluated=len(scored_all),
        matching_candidates_count=len(filtered),
        tier_counts=tier_counts,
        recommendations=top_items,
        disclaimers=build_disclaimers(),
    )


async def search_products(
    *,
    q: str | None = None,
    brand: str | None = None,
    category: str | None = None,
    limit: int = 12,
    products_collection: AsyncCollection | None = None,
) -> ProductSearchResponse:
    """Public read-only catalog search over stored skincare products (no personalization)."""
    cleaned_q = clean_text(q) or None
    cleaned_brand = clean_text(brand) or None
    normalized_cat: str | None = None
    if category is not None and category.strip():
        try:
            normalized_cat = normalize_product_category(category)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    mongo_filter: dict[str, Any] = {}
    if normalized_cat is not None:
        mongo_filter['category'] = normalized_cat
    if cleaned_brand is not None:
        mongo_filter['brand'] = {'$regex': re.escape(cleaned_brand), '$options': 'i'}
    if cleaned_q is not None:
        escaped_q = re.escape(cleaned_q)
        mongo_filter['$or'] = [
            {'product_name': {'$regex': escaped_q, '$options': 'i'}},
            {'brand': {'$regex': escaped_q, '$options': 'i'}},
        ]

    products_col = products_collection if products_collection is not None else _get_products_collection()
    try:
        total_matching = await products_col.count_documents(mongo_filter)
        cursor = (
            products_col.find(mongo_filter, PUBLIC_PRODUCT_PROJECTION)
            .sort([('has_complete_inci', -1), ('unknown_ratio', 1), ('product_name', 1)])
            .limit(limit)
        )
        docs = [doc async for doc in cursor]
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to search products in database.',
        ) from exc

    results = [_to_public_product_summary(doc) for doc in docs]
    return ProductSearchResponse(
        query=cleaned_q,
        brand=cleaned_brand,
        category=normalized_cat,  # type: ignore[arg-type]
        total_matching=int(total_matching),
        count=len(results),
        results=results,
        disclaimers=build_disclaimers(),
    )


async def analyze_product_by_id(
    product_id: str,
    *,
    profile_id: str | None = None,
    x_profile_token: str | None = None,
    products_collection: AsyncCollection | None = None,
    ingredients_collection: AsyncCollection | None = None,
    classifier: IngredientClassifierService | None = None,
    get_profile_fn: Any = None,
) -> ProductAnalysisResponse:
    """
    Retrieve a stored product, perform full ingredient-level analysis via
    Ingredient Intelligence Service, and optionally include authorized profile scoring.
    """
    cleaned_profile_id = profile_id.strip() if isinstance(profile_id, str) and profile_id.strip() else None
    if profile_id is not None and cleaned_profile_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='profile_id cannot be blank when provided.',
        )

    has_token = x_profile_token is not None and bool(x_profile_token.strip())
    if has_token and cleaned_profile_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='profile_id is required when supplying the X-Profile-Token header.',
        )

    profile: SkinProfileResponse | None = None
    if cleaned_profile_id is not None:
        fetch_profile = get_profile_fn or profile_service.get_profile
        profile = await fetch_profile(cleaned_profile_id, x_profile_token)

    products_col = products_collection if products_collection is not None else _get_products_collection()
    try:
        doc = await products_col.find_one(
            {'product_id': product_id.strip()},
            PUBLIC_PRODUCT_PROJECTION,
        )
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve product from database.',
        ) from exc

    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Product not found.',
        )

    raw_text = clean_text(str(doc.get('raw_ingredients_text') or ''))
    parsed_list = [str(x) for x in (doc.get('parsed_ingredients') or []) if str(x).strip()]
    profile_id_arg = profile.profile_id if profile is not None else None

    async def _verified_profile(_pid: str, _tok: str | None) -> SkinProfileResponse:
        assert profile is not None
        return profile

    analyze_kwargs: dict[str, Any] = {
        'x_profile_token': x_profile_token if profile is not None else None,
        'collection': ingredients_collection,
        'classifier': classifier,
        'get_profile_fn': _verified_profile if profile is not None else None,
    }

    if raw_text:
        try:
            ingredient_analysis = await ingredient_intelligence_service.analyze_ingredients(
                payload=IngredientAnalyzeRequest(
                    product_name=str(doc['product_name'])[:150],
                    category=str(doc['category']),
                    ingredients_text=raw_text,
                    profile_id=profile_id_arg,
                ),
                **analyze_kwargs,
            )
        except HTTPException as exc:
            if exc.status_code != status.HTTP_422_UNPROCESSABLE_CONTENT or not parsed_list:
                raise
            ingredient_analysis = await ingredient_intelligence_service.analyze_ingredients(
                payload=IngredientAnalyzeRequest(
                    product_name=str(doc['product_name'])[:150],
                    category=str(doc['category']),
                    ingredients=parsed_list,
                    profile_id=profile_id_arg,
                ),
                **analyze_kwargs,
            )
    else:
        ingredient_analysis = await ingredient_intelligence_service.analyze_ingredients(
            payload=IngredientAnalyzeRequest(
                product_name=str(doc['product_name'])[:150],
                category=str(doc['category']),
                ingredients=parsed_list,
                profile_id=profile_id_arg,
            ),
            **analyze_kwargs,
        )

    compatibility: RecommendedProductItem | None = None
    if profile is not None:
        compatibility = score_product_for_profile(doc, profile, rank=1)

    return ProductAnalysisResponse(
        product=_to_public_product_summary(doc),
        raw_ingredients_text=raw_text or ', '.join(parsed_list),
        ingredient_analysis=ingredient_analysis,
        compatibility_assessment=compatibility,
    )
