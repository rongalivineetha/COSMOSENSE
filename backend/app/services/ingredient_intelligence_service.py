"""
COSMOSENSE Week 2 - Phase 2.4:
Read-only Ingredient Intelligence service combining MongoDB ingredient lookups,
ML function fallback predictions, historical CosIng Annex & California CSCP notices,
and optional authorized rule-based Skin Profile matching.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import PyMongoError

from app.database import get_database
from app.schemas.ingredient import (
    AnalysisDisclaimers,
    AnalysisSummaryCounts,
    CscpNoticeInfo,
    HistoricalRegulatoryRefItem,
    HistoricalRegulatorySection,
    IngredientAnalysisItem,
    IngredientAnalyzeRequest,
    IngredientAnalyzeResponse,
    IngredientSearchResponse,
    MlBelowThresholdCandidate,
    MlFeatureContribution,
    MlPredictedFunctionDetail,
    MlPredictionInfo,
    ProductInfo,
    ProfileContextSummary,
    ProfileMatchAlert,
    PublicIngredientRecord,
    RelatedIngredientTerm,
    VerifiedFunctionInfo,
)
from app.schemas.profile import SkinProfileResponse
from app.services import profile_service
from app.services.ingredient_classifier_service import (
    DEFAULT_ARTIFACT_DIR,
    ML_PREDICTION_DISCLAIMER,
    IngredientClassifierService,
    resolve_bundle_path,
)
from app.services.ingredient_normalizer import (
    VERIFIED_EXACT_SYNONYMS,
    clean_text,
    normalize_ingredient_name,
)

INGREDIENTS_COLLECTION = 'ingredients'
MAX_PARSED_INGREDIENTS = 200
MAX_SINGLE_INGREDIENT_LENGTH = 300

HISTORICAL_COSING_NOTICE = (
    'Historical CosIng regulatory snapshot dated 2016-02-15. '
    'Informational reference only; this does not establish current regulatory status or approval.'
)
CSCP_ABSENCE_DISCLAIMER = (
    'Reported chemicals under the California Safe Cosmetics Program (CSCP) meet specific '
    'reporting criteria (Prop 65 / IARC / NTP / EPA hazard lists and company reporting thresholds). '
    'Absence from CSCP is NOT proof of safety.'
)
CSCP_NOT_REPORTED_NOTICE = (
    'Not listed in the inspected California Safe Cosmetics Program (CSCP) dataset. '
    'This reflects dataset reporting criteria only and does not prove ingredient safety.'
)
ML_SCORE_EXPLANATION = (
    'Decision scores are uncalibrated outputs from balanced One-vs-Rest logistic regression '
    'classifiers compared against validation-tuned per-label cutoffs. They are NOT calibrated '
    'probabilities or percentages of certainty.'
)
ML_EVALUATION_LIMITATION = (
    'Trained on 62 CosIng cosmetic functions (support >= 20) from INCI spelling patterns '
    '(held-out test Micro F1: 0.5672, Macro F1: 0.3552). Predictions vary in reliability '
    'across functions, are weaker on low-support labels, and are NOT verified database facts.'
)
MEDICAL_DISCLAIMER = (
    'COSMOSENSE provides informational cosmetic formulation references only. '
    'It does not diagnose skin conditions, guarantee medical safety, or replace advice from '
    'a qualified healthcare professional or dermatologist.'
)

# Strictly approved public projection (excludes _id, internal source_rows, malformed_cas_values, etc.)
PUBLIC_INGREDIENT_PROJECTION: dict[str, int] = {
    '_id': 0,
    'normalized_name': 1,
    'inci_name': 1,
    'verified_synonyms': 1,
    'related_terms': 1,
    'cas_numbers': 1,
    'functions': 1,
    'descriptions': 1,
    'restrictions': 1,
    'historical_regulatory_refs': 1,
    'cscp_hazard_reference': 1,
    'sources': 1,
    'metadata': 1,
}

# Rule-based reference sets (non-ML, cosmetic formulation distinctions)
FRAGRANCE_MARKERS = {
    'parfum',
    'fragrance',
    'aroma',
    'linalool',
    'limonene',
    'citronellol',
    'geraniol',
    'eugenol',
    'cinnamal',
    'hexyl cinnamal',
    'coumarin',
    'citral',
    'farnesol',
    'hydroxycitronellal',
    'isoeugenol',
    'benzyl benzoate',
    'benzyl salicylate',
    'butylphenyl methylpropional',
    'alpha-isomethyl ionone',
}

SIMPLE_DRYING_ALCOHOLS = {
    'alcohol',
    'alcohol denat.',
    'alcohol denat',
    'ethanol',
    'sd alcohol',
    'isopropyl alcohol',
    'isopropanol',
    'methanol',
    'propyl alcohol',
    'denatured alcohol',
}

FATTY_ALCOHOLS = {
    'cetyl alcohol',
    'cetearyl alcohol',
    'stearyl alcohol',
    'behenyl alcohol',
    'myristyl alcohol',
    'lauryl alcohol',
    'oleyl alcohol',
    'arachidyl alcohol',
    'caprylic alcohol',
    'decyl alcohol',
    'isostearyl alcohol',
    'octyldodecanol',
    'batyl alcohol',
    'lanolin alcohol',
}

AROMATIC_ALCOHOL_PRESERVATIVES = {
    'benzyl alcohol',
    'phenethyl alcohol',
}

LEADING_MARKER_RE = re.compile(r'^\s*(?:\(\d+\)\s+|\d+\s*[.)]\s+|[-*•]+\s+)')
SPLIT_DELIM_RE = re.compile(r'(?:\r?\n|;|(?<!\d),|,(?!\d))')

_classifier_singleton: IngredientClassifierService | None = None
_model_meta_cache: tuple[str, str] | None = None


def get_classifier_service() -> IngredientClassifierService:
    """Return shared lazy IngredientClassifierService instance."""
    global _classifier_singleton
    target_path = resolve_bundle_path()
    if _classifier_singleton is None or _classifier_singleton.bundle_path != target_path:
        _classifier_singleton = IngredientClassifierService(bundle_path=target_path)
    return _classifier_singleton


def get_model_identity() -> tuple[str, str]:
    """Read trained model name and version from saved metadata artifact."""
    global _model_meta_cache
    if _model_meta_cache is not None:
        return _model_meta_cache

    meta_path = DEFAULT_ARTIFACT_DIR / 'model_metadata.json'
    model_name = 'COSMOSENSE-INCI-MultiLabel-Function-Classifier'
    model_version = '1.0.0'
    if meta_path.exists():
        try:
            data = json.loads(meta_path.read_text(encoding='utf-8'))
            model_name = str(data.get('model_name') or model_name)
            model_version = str(data.get('version') or model_version)
        except Exception:  # noqa: BLE001
            pass

    _model_meta_cache = (model_name, model_version)
    return _model_meta_cache


def _get_ingredients_collection() -> AsyncCollection:
    """Return MongoDB ingredients collection or raise HTTP 503 if disconnected."""
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Database connection is not available.',
        )
    return db[INGREDIENTS_COLLECTION]


def parse_ingredient_input(
    ingredients_text: str | None,
    ingredients_list: list[str] | None,
) -> list[dict[str, Any]]:
    """
    Parse raw cosmetic ingredient text and/or list into ordered, normalized tokens
    while preserving duplicates, original strings, and 1-based positions.
    """
    raw_candidates: list[str] = []
    if ingredients_text:
        raw_candidates.extend(SPLIT_DELIM_RE.split(ingredients_text))
    if ingredients_list:
        raw_candidates.extend(ingredients_list)

    parsed_entries: list[dict[str, Any]] = []
    first_position_by_norm: dict[str, int] = {}
    counts_by_norm: dict[str, int] = {}

    for candidate in raw_candidates:
        stripped_marker = LEADING_MARKER_RE.sub('', candidate)
        cleaned_original = clean_text(stripped_marker)
        if not cleaned_original:
            continue

        # Reject standalone punctuation noise without silently inventing an entry
        if not re.search(r'[A-Za-z0-9]', cleaned_original):
            continue

        if len(cleaned_original) > MAX_SINGLE_INGREDIENT_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f'Ingredient entry exceeds {MAX_SINGLE_INGREDIENT_LENGTH} characters '
                    '(check missing commas or line breaks between ingredients).'
                ),
            )

        norm = normalize_ingredient_name(cleaned_original)
        if not norm:
            continue

        position = len(parsed_entries) + 1
        if position > MAX_PARSED_INGREDIENTS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f'Maximum of {MAX_PARSED_INGREDIENTS} ingredients per analysis request.',
            )

        is_duplicate = norm in first_position_by_norm
        duplicate_of = first_position_by_norm.get(norm)
        if not is_duplicate:
            first_position_by_norm[norm] = position
        counts_by_norm[norm] = counts_by_norm.get(norm, 0) + 1

        parsed_entries.append(
            {
                'position': position,
                'original_name': cleaned_original,
                'normalized_name': norm,
                'is_duplicate': is_duplicate,
                'duplicate_of_position': duplicate_of,
            }
        )

    if not parsed_entries:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                'No valid ingredient names found. Provide comma-, semicolon-, or newline-separated '
                'cosmetic ingredient names containing letters or numbers.'
            ),
        )

    for entry in parsed_entries:
        entry['occurrence_count'] = counts_by_norm[entry['normalized_name']]

    return parsed_entries


async def lookup_ingredient_document(
    collection: AsyncCollection,
    normalized_name: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """
    Read-only MongoDB lookup:
    1. Exact normalized_name match
    2. Trailing-period abbreviation match (e.g. 'alcohol denat' -> 'alcohol denat.')
    3. Verified exact synonyms match (and reverse canonical mapping)
    """
    try:
        doc = await collection.find_one(
            {'normalized_name': normalized_name},
            PUBLIC_INGREDIENT_PROJECTION,
        )
        if doc is not None:
            return doc, 'exact_normalized_name'

        dot_variants = []
        if normalized_name.endswith('.'):
            dot_variants.append(normalized_name[:-1].strip())
        else:
            dot_variants.append(f'{normalized_name}.')

        for variant in dot_variants:
            if variant:
                doc = await collection.find_one(
                    {'normalized_name': variant},
                    PUBLIC_INGREDIENT_PROJECTION,
                )
                if doc is not None:
                    return doc, 'abbreviation_dot_variant'

        doc = await collection.find_one(
            {'verified_synonyms': normalized_name},
            PUBLIC_INGREDIENT_PROJECTION,
        )
        if doc is not None:
            return doc, 'verified_synonym'

        mapped_synonyms = VERIFIED_EXACT_SYNONYMS.get(normalized_name, [])
        if mapped_synonyms:
            doc = await collection.find_one(
                {'normalized_name': {'$in': mapped_synonyms}},
                PUBLIC_INGREDIENT_PROJECTION,
            )
            if doc is not None:
                return doc, 'verified_synonym'

        return None, None
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to query ingredient records from database.',
        ) from exc


def _build_historical_regulatory_section(
    doc: dict[str, Any] | None,
) -> HistoricalRegulatorySection | None:
    if doc is None:
        return None
    restrictions = [str(r) for r in (doc.get('restrictions') or []) if r]
    annex_raw = doc.get('historical_regulatory_refs') or []
    if not restrictions and not annex_raw:
        return None

    annex_items = [
        HistoricalRegulatoryRefItem(
            annex=str(item.get('annex', '')),
            annex_description=item.get('annex_description'),
            reference_number=item.get('reference_number'),
            chemical_name=item.get('chemical_name'),
            glossary_name=item.get('glossary_name'),
            max_concentration=item.get('max_concentration'),
            conditions_and_warnings=item.get('conditions_and_warnings'),
            product_type_body_parts=item.get('product_type_body_parts'),
            regulation=item.get('regulation'),
            cmr=item.get('cmr'),
            is_historical_snapshot=bool(item.get('is_historical_snapshot', True)),
            snapshot_date=item.get('snapshot_date') or '2016-02-15',
        )
        for item in annex_raw
    ]
    snapshot_date = str(
        (doc.get('metadata') or {}).get('cosing_snapshot_date') or '2016-02-15'
    )
    return HistoricalRegulatorySection(
        snapshot_date=snapshot_date,
        notice=HISTORICAL_COSING_NOTICE,
        restrictions=restrictions,
        annex_references=annex_items,
    )


def _build_cscp_notice(doc: dict[str, Any] | None) -> CscpNoticeInfo:
    cscp = doc.get('cscp_hazard_reference') if doc else None
    if isinstance(cscp, dict) and cscp.get('reported_in_cscp'):
        return CscpNoticeInfo(
            reported_in_cscp=True,
            reported_chemical_name=cscp.get('reported_chemical_name'),
            report_count=cscp.get('report_count'),
            active_report_count=cscp.get('active_report_count'),
            primary_categories=list(cscp.get('primary_categories') or []),
            source_citation=str(
                cscp.get('source_citation')
                or 'California Safe Cosmetics Program, California Department of Public Health.'
            ),
            notice=(
                'Reported under California Safe Cosmetics Program (CSCP) criteria covering '
                'specified carcinogen/developmental/reproductive hazard lists and reporting thresholds.'
            ),
            absence_disclaimer=str(
                cscp.get('safety_disclaimer') or CSCP_ABSENCE_DISCLAIMER
            ),
        )

    return CscpNoticeInfo(
        reported_in_cscp=False,
        source_citation='California Safe Cosmetics Program, California Department of Public Health.',
        notice=CSCP_NOT_REPORTED_NOTICE,
        absence_disclaimer=CSCP_ABSENCE_DISCLAIMER,
    )


def _build_ml_prediction(
    classifier: IngredientClassifierService,
    raw_name: str,
    reason: str,
) -> MlPredictionInfo:
    model_name, model_version = get_model_identity()
    try:
        raw_pred = classifier.predict_ingredient(raw_name)
    except FileNotFoundError:
        return MlPredictionInfo(
            model_name=model_name,
            model_version=model_version,
            triggered_reason=reason,
            predicted_functions=[],
            function_details=[],
            below_threshold_candidates=[],
            score_explanation=ML_SCORE_EXPLANATION,
            model_limitations=ML_EVALUATION_LIMITATION,
            disclaimer=(
                'ML classifier bundle is not currently provisioned on this host; '
                'verified CosIng database results remain unaffected.'
            ),
        )

    details = [
        MlPredictedFunctionDetail(
            function=item['function'],
            decision_score=item['decision_score'],
            threshold=item['threshold'],
            above_threshold=item['above_threshold'],
            score_interpretation=(
                'Uncalibrated OvR logistic decision score above validation cutoff; '
                'not a probability or certainty percentage.'
            ),
            top_contributing_features=[
                MlFeatureContribution(
                    feature=feat['feature'],
                    contribution=feat['contribution'],
                )
                for feat in (item.get('top_contributing_features') or [])
            ],
        )
        for item in (raw_pred.get('function_details') or [])
    ]

    below = [
        MlBelowThresholdCandidate(
            function=cand['function'],
            decision_score=cand['decision_score'],
            threshold=cand['threshold'],
        )
        for cand in (raw_pred.get('below_threshold_candidates') or [])
    ]

    return MlPredictionInfo(
        model_name=model_name,
        model_version=model_version,
        triggered_reason=reason,
        predicted_functions=list(raw_pred.get('predicted_functions') or []),
        function_details=details,
        below_threshold_candidates=below,
        score_explanation=ML_SCORE_EXPLANATION,
        model_limitations=ML_EVALUATION_LIMITATION,
        disclaimer=str(raw_pred.get('disclaimer') or ML_PREDICTION_DISCLAIMER),
    )


def _contains_token_or_phrase(haystack: str, needle: str) -> bool:
    if not haystack or not needle:
        return False
    pattern = rf'(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])'
    return bool(re.search(pattern, haystack))


def _evaluate_profile_matches(
    profile: SkinProfileResponse,
    original_name: str,
    normalized_name: str,
    doc: dict[str, Any] | None,
    verified_functions: list[str],
    ml_functions: list[str],
) -> list[ProfileMatchAlert]:
    """
    Deterministic, rule-based cosmetic cross-referencing against an authorized profile.
    Explicitly non-ML and non-medical.
    """
    alerts: list[ProfileMatchAlert] = []
    candidate_names = {normalized_name}
    if doc:
        if doc.get('normalized_name'):
            candidate_names.add(str(doc['normalized_name']).lower())
        for syn in doc.get('verified_synonyms') or []:
            candidate_names.add(str(syn).lower())
    for extra_syn in VERIFIED_EXACT_SYNONYMS.get(normalized_name, []):
        candidate_names.add(extra_syn.lower())

    all_functions = {fn.upper() for fn in (verified_functions or ml_functions)}
    matched_canonical = (
        str(doc['normalized_name']).lower()
        if doc and doc.get('normalized_name')
        else normalized_name
    )

    # 1. Allergy / sensitivity term matching
    for allergy in profile.allergies:
        allergy_norm = normalize_ingredient_name(allergy)
        if not allergy_norm:
            continue

        direct_hit = any(
            allergy_norm == cname or _contains_token_or_phrase(cname, allergy_norm)
            for cname in candidate_names
        )
        fragrance_allergy_hit = allergy_norm in {'fragrance', 'parfum', 'perfume'} and (
            bool(candidate_names & FRAGRANCE_MARKERS) or 'PERFUMING' in verified_functions
        )

        if direct_hit or fragrance_allergy_hit:
            alerts.append(
                ProfileMatchAlert(
                    category='allergy_match',
                    severity='alert',
                    title=f'Potential match with listed sensitivity: {allergy}',
                    explanation=(
                        f'"{original_name}" matches your profile sensitivity entry "{allergy}". '
                        'Review the full product label carefully; this is a preference/ingredient '
                        'match, not a medical prediction of an allergic reaction.'
                    ),
                    matched_terms=[allergy],
                )
            )

    # 2. Fragrance-free preference
    if profile.additional_preferences.fragrance_free:
        is_fragrance = (
            bool(candidate_names & FRAGRANCE_MARKERS)
            or 'PERFUMING' in all_functions
            or any(
                cname.endswith((' leaf oil', ' peel oil', ' flower oil', ' essential oil'))
                for cname in candidate_names
            )
        )
        if is_fragrance:
            alerts.append(
                ProfileMatchAlert(
                    category='fragrance_preference',
                    severity='caution',
                    title='Conflicts with fragrance-free preference',
                    explanation=(
                        f'"{original_name}" is listed as a perfuming/fragrance or aromatic '
                        'botanical component, which may conflict with your fragrance-free preference.'
                    ),
                    matched_terms=['fragrance_free'],
                )
            )

    # 3. Alcohol-free preference (simple drying vs fatty vs aromatic alcohol distinction)
    if profile.additional_preferences.alcohol_free:
        is_fatty = bool(candidate_names & FATTY_ALCOHOLS)
        is_simple = bool(candidate_names & SIMPLE_DRYING_ALCOHOLS) or any(
            cname.startswith('sd alcohol ') for cname in candidate_names
        )
        is_aromatic_pres = bool(candidate_names & AROMATIC_ALCOHOL_PRESERVATIVES)

        if is_simple:
            alerts.append(
                ProfileMatchAlert(
                    category='alcohol_preference',
                    severity='caution',
                    title='Simple/volatile alcohol conflicts with alcohol-free preference',
                    explanation=(
                        f'"{original_name}" is a simple/volatile alcohol (such as ethanol, '
                        'alcohol denat., or isopropyl alcohol), distinct from conditioning fatty alcohols.'
                    ),
                    matched_terms=['alcohol_free', 'simple_alcohol'],
                )
            )
        elif is_fatty:
            alerts.append(
                ProfileMatchAlert(
                    category='alcohol_preference',
                    severity='info',
                    title='Fatty alcohol distinction (emollient/thickener)',
                    explanation=(
                        f'"{original_name}" contains "alcohol" in its INCI name, but it is a '
                        'long-chain fatty alcohol typically used as an emollient or emulsion '
                        'stabilizer rather than a volatile drying alcohol.'
                    ),
                    matched_terms=['fatty_alcohol'],
                )
            )
        elif is_aromatic_pres:
            alerts.append(
                ProfileMatchAlert(
                    category='alcohol_preference',
                    severity='info',
                    title='Aromatic alcohol preservative distinction',
                    explanation=(
                        f'"{original_name}" is an aromatic alcohol commonly used as a preservative '
                        'or fragrance constituent rather than ethanol.'
                    ),
                    matched_terms=['aromatic_alcohol'],
                )
            )

    # 4. Non-medical cosmetic cues for Skin Type & Skin Concerns
    concerns_lower = ' | '.join(c.lower() for c in profile.skin_concerns)
    skin_type = profile.skin_type.lower()

    if (
        skin_type in {'sensitive'} or 'redness' in concerns_lower or 'sensitivity' in concerns_lower
    ):
        if bool(candidate_names & SIMPLE_DRYING_ALCOHOLS) or bool(
            candidate_names & FRAGRANCE_MARKERS
        ):
            alerts.append(
                ProfileMatchAlert(
                    category='skin_type_note',
                    severity='caution',
                    title='Sensitive-skin cosmetic formulation note',
                    explanation=(
                        f'Formulations with "{original_name}" are often patch-tested when '
                        'targeting sensitive or redness-prone skin preferences (cosmetic note only).'
                    ),
                    matched_terms=[skin_type],
                )
            )
        elif any(acid in matched_canonical for acid in ('glycolic acid', 'salicylic acid', 'lactic acid')):
            alerts.append(
                ProfileMatchAlert(
                    category='skin_concern_note',
                    severity='caution',
                    title='Exfoliating acid note for sensitive skin',
                    explanation=(
                        f'"{original_name}" is an exfoliating/keratolytic acid whose tolerance '
                        'depends on concentration and formulation pH.'
                    ),
                    matched_terms=[skin_type],
                )
            )

    if skin_type in {'dry'} or 'dryness' in concerns_lower or 'barrier' in concerns_lower:
        if {'HUMECTANT', 'EMOLLIENT'} & all_functions:
            alerts.append(
                ProfileMatchAlert(
                    category='skin_concern_note',
                    severity='info',
                    title='Hydration/conditioning role aligned with dry-skin preferences',
                    explanation=(
                        f'"{original_name}" carries humectant/emollient functions commonly used '
                        'in formulations aimed at dry or barrier-conscious routines.'
                    ),
                    matched_terms=['dryness_hydration_role'],
                )
            )

    return alerts


async def analyze_ingredients(
    payload: IngredientAnalyzeRequest,
    x_profile_token: str | None = None,
    *,
    collection: AsyncCollection | None = None,
    classifier: IngredientClassifierService | None = None,
    get_profile_fn: Any = None,
) -> IngredientAnalyzeResponse:
    """
    Parse an ingredient list, perform read-only MongoDB lookups, invoke ML fallback
    only when verified DB functions are unavailable, and cross-reference an authorized profile.
    """
    has_profile_id = payload.profile_id is not None
    has_token = x_profile_token is not None and bool(x_profile_token.strip())

    if has_token and not has_profile_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='profile_id is required when supplying the X-Profile-Token header.',
        )

    profile: SkinProfileResponse | None = None
    if has_profile_id:
        fetch_profile = get_profile_fn or profile_service.get_profile
        profile = await fetch_profile(payload.profile_id, x_profile_token)

    parsed_entries = parse_ingredient_input(payload.ingredients_text, payload.ingredients)
    ingredients_col = collection if collection is not None else _get_ingredients_collection()
    ml_service = classifier if classifier is not None else get_classifier_service()

    cache: dict[str, tuple[dict[str, Any] | None, str | None, MlPredictionInfo | None]] = {}
    items: list[IngredientAnalysisItem] = []

    unique_norms: set[str] = set()
    db_matched_unique: set[str] = set()
    db_with_functions_unique: set[str] = set()
    ml_fallback_unique: set[str] = set()
    unknown_list: list[str] = []
    seen_unknown_norms: set[str] = set()
    annex_match_unique: set[str] = set()
    cscp_match_unique: set[str] = set()

    all_profile_alert_summaries: list[dict[str, Any]] = []
    allergy_alert_count = 0
    preference_alert_count = 0

    for entry in parsed_entries:
        norm = entry['normalized_name']
        unique_norms.add(norm)

        if norm not in cache:
            doc, matched_by = await lookup_ingredient_document(ingredients_col, norm)
            ml_pred: MlPredictionInfo | None = None
            db_functions = [str(f) for f in (doc.get('functions') or []) if f] if doc else []

            if doc is None:
                ml_pred = _build_ml_prediction(
                    ml_service,
                    entry['original_name'],
                    reason='not_found_in_database',
                )
            elif not db_functions:
                ml_pred = _build_ml_prediction(
                    ml_service,
                    doc.get('inci_name') or entry['original_name'],
                    reason='database_record_missing_functions',
                )
            cache[norm] = (doc, matched_by, ml_pred)

        doc, matched_by, ml_pred = cache[norm]
        db_functions = [str(f) for f in (doc.get('functions') or []) if f] if doc else []

        if doc is None:
            lookup_status = 'not_in_database'
            if norm not in seen_unknown_norms:
                seen_unknown_norms.add(norm)
                unknown_list.append(entry['original_name'])
        elif db_functions:
            lookup_status = 'database_matched_with_functions'
            db_matched_unique.add(norm)
            db_with_functions_unique.add(norm)
        else:
            lookup_status = 'database_matched_no_functions'
            db_matched_unique.add(norm)

        if ml_pred is not None:
            ml_fallback_unique.add(norm)

        verified_fn_section: VerifiedFunctionInfo | None = None
        if doc is not None and db_functions:
            verified_fn_section = VerifiedFunctionInfo(
                functions=db_functions,
                sources=[str(s) for s in (doc.get('sources') or [])],
                snapshot_date=str(
                    (doc.get('metadata') or {}).get('cosing_snapshot_date') or '2016-02-15'
                ),
                note='Verified from stored CosIng ingredient database records (2016-02-15 snapshot).',
            )

        historical_section = _build_historical_regulatory_section(doc)
        if historical_section is not None and historical_section.annex_references:
            annex_match_unique.add(norm)

        cscp_section = _build_cscp_notice(doc)
        if cscp_section.reported_in_cscp:
            cscp_match_unique.add(norm)

        profile_alerts: list[ProfileMatchAlert] = []
        if profile is not None:
            profile_alerts = _evaluate_profile_matches(
                profile=profile,
                original_name=entry['original_name'],
                normalized_name=norm,
                doc=doc,
                verified_functions=db_functions,
                ml_functions=ml_pred.predicted_functions if ml_pred else [],
            )
            if not entry['is_duplicate']:
                for alert in profile_alerts:
                    all_profile_alert_summaries.append(
                        {
                            'ingredient': entry['original_name'],
                            'position': entry['position'],
                            'category': alert.category,
                            'severity': alert.severity,
                            'title': alert.title,
                            'explanation': alert.explanation,
                            'method': alert.method,
                        }
                    )
                    if alert.category == 'allergy_match':
                        allergy_alert_count += 1
                    elif alert.category in {'fragrance_preference', 'alcohol_preference'}:
                        preference_alert_count += 1

        if lookup_status == 'database_matched_with_functions':
            explanation = (
                f'Matched verified MongoDB CosIng record ({matched_by}) with '
                f"{len(db_functions)} documented cosmetic function(s)."
            )
        elif lookup_status == 'database_matched_no_functions':
            explanation = (
                f'Matched MongoDB record ({matched_by}), which has no documented inventory functions; '
                'ML model estimated functions from INCI nomenclature patterns.'
            )
        else:
            explanation = (
                'Ingredient was not found in the MongoDB CosIng/CSCP collection; remaining unknown '
                'in the reference database with ML pattern estimation shown separately.'
            )

        related_terms = [
            RelatedIngredientTerm(**rel)
            for rel in (doc.get('related_terms') or [])
            if isinstance(rel, dict) and {'term', 'relationship', 'note'} <= set(rel.keys())
        ] if doc else []

        items.append(
            IngredientAnalysisItem(
                position=entry['position'],
                original_name=entry['original_name'],
                normalized_name=norm,
                is_duplicate=entry['is_duplicate'],
                duplicate_of_position=entry['duplicate_of_position'],
                occurrence_count=entry['occurrence_count'],
                lookup_status=lookup_status,
                matched_by=matched_by,
                matched_inci_name=doc.get('inci_name') if doc else None,
                matched_normalized_name=doc.get('normalized_name') if doc else None,
                verified_synonyms=list(doc.get('verified_synonyms') or []) if doc else [],
                related_terms=related_terms,
                cas_numbers=list(doc.get('cas_numbers') or []) if doc else [],
                verified_functions=verified_fn_section,
                ml_prediction=ml_pred,
                historical_cosing_regulatory=historical_section,
                cscp_notice=cscp_section,
                profile_matches=profile_alerts,
                explanation=explanation,
            )
        )

    profile_summary: ProfileContextSummary | None = None
    if profile is not None:
        profile_summary = ProfileContextSummary(
            profile_id=profile.profile_id,
            skin_type=profile.skin_type,
            skin_concerns=profile.skin_concerns,
            allergies=profile.allergies,
            fragrance_free=profile.additional_preferences.fragrance_free,
            alcohol_free=profile.additional_preferences.alcohol_free,
        )

    return IngredientAnalyzeResponse(
        product=ProductInfo(
            product_name=payload.product_name,
            category=payload.category,
        ),
        summary=AnalysisSummaryCounts(
            total_submitted=len(parsed_entries),
            unique_ingredients=len(unique_norms),
            duplicate_mentions=len(parsed_entries) - len(unique_norms),
            database_matched=len(db_matched_unique),
            database_with_verified_functions=len(db_with_functions_unique),
            ml_fallback_used=len(ml_fallback_unique),
            unknown_ingredients=len(unknown_list),
            historical_annex_matches=len(annex_match_unique),
            cscp_reported_matches=len(cscp_match_unique),
            profile_alert_count=len(all_profile_alert_summaries),
            allergy_alert_count=allergy_alert_count,
            preference_alert_count=preference_alert_count,
        ),
        profile_context=profile_summary,
        profile_alerts=all_profile_alert_summaries,
        unknown_ingredients=unknown_list,
        ingredients=items,
        disclaimers=AnalysisDisclaimers(
            cosing_historical_notice=HISTORICAL_COSING_NOTICE,
            cscp_notice=CSCP_ABSENCE_DISCLAIMER,
            ml_prediction_notice=f'{ML_SCORE_EXPLANATION} {ML_EVALUATION_LIMITATION}',
            medical_disclaimer=MEDICAL_DISCLAIMER,
        ),
    )


def _to_public_record(doc: dict[str, Any]) -> PublicIngredientRecord:
    """Map a projected MongoDB ingredient document to strictly approved public fields."""
    meta = doc.get('metadata') or {}
    annex_items = [
        HistoricalRegulatoryRefItem(
            annex=str(item.get('annex', '')),
            annex_description=item.get('annex_description'),
            reference_number=item.get('reference_number'),
            chemical_name=item.get('chemical_name'),
            glossary_name=item.get('glossary_name'),
            max_concentration=item.get('max_concentration'),
            conditions_and_warnings=item.get('conditions_and_warnings'),
            product_type_body_parts=item.get('product_type_body_parts'),
            regulation=item.get('regulation'),
            cmr=item.get('cmr'),
            is_historical_snapshot=bool(item.get('is_historical_snapshot', True)),
            snapshot_date=item.get('snapshot_date') or '2016-02-15',
        )
        for item in (doc.get('historical_regulatory_refs') or [])
    ]
    related_terms = [
        RelatedIngredientTerm(**rel)
        for rel in (doc.get('related_terms') or [])
        if isinstance(rel, dict) and {'term', 'relationship', 'note'} <= set(rel.keys())
    ]
    cscp = doc.get('cscp_hazard_reference')
    safe_cscp = None
    if isinstance(cscp, dict):
        safe_cscp = {
            'reported_in_cscp': bool(cscp.get('reported_in_cscp')),
            'reported_chemical_name': cscp.get('reported_chemical_name'),
            'report_count': cscp.get('report_count'),
            'active_report_count': cscp.get('active_report_count'),
            'primary_categories': list(cscp.get('primary_categories') or []),
            'source_citation': cscp.get('source_citation'),
            'safety_disclaimer': cscp.get('safety_disclaimer') or CSCP_ABSENCE_DISCLAIMER,
        }

    return PublicIngredientRecord(
        normalized_name=str(doc.get('normalized_name', '')),
        inci_name=doc.get('inci_name'),
        verified_synonyms=list(doc.get('verified_synonyms') or []),
        related_terms=related_terms,
        cas_numbers=list(doc.get('cas_numbers') or []),
        functions=list(doc.get('functions') or []),
        descriptions=list(doc.get('descriptions') or []),
        restrictions=list(doc.get('restrictions') or []),
        historical_regulatory_refs=annex_items,
        cscp_hazard_reference=safe_cscp,
        sources=list(doc.get('sources') or []),
        cosing_snapshot_date=meta.get('cosing_snapshot_date'),
        cosing_disclaimer=str(meta.get('cosing_disclaimer') or HISTORICAL_COSING_NOTICE),
    )


async def search_ingredients(
    query: str,
    limit: int = 10,
    *,
    collection: AsyncCollection | None = None,
) -> IngredientSearchResponse:
    """Read-only search returning approved public fields for matching ingredients."""
    normalized_q = normalize_ingredient_name(query)
    if not normalized_q or not re.search(r'[a-z0-9]', normalized_q):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='Search query must contain alphanumeric characters.',
        )

    ingredients_col = collection if collection is not None else _get_ingredients_collection()
    escaped_q = re.escape(normalized_q)

    try:
        docs: list[dict[str, Any]] = []
        seen_names: set[str] = set()

        def _add_docs(candidates: list[dict[str, Any]]) -> None:
            for item in candidates:
                name_key = str(item.get('normalized_name', ''))
                if name_key and name_key not in seen_names:
                    seen_names.add(name_key)
                    docs.append(item)

        # Stage 1: Exact normalized_name or verified_synonym match (indexed)
        exact_cursor = ingredients_col.find(
            {'$or': [{'normalized_name': normalized_q}, {'verified_synonyms': normalized_q}]},
            PUBLIC_INGREDIENT_PROJECTION,
        ).limit(limit)
        exact_docs = [doc async for doc in exact_cursor]
        exact_docs.sort(
            key=lambda d: (0 if d.get('normalized_name') == normalized_q else 1, str(d.get('normalized_name', '')))
        )
        _add_docs(exact_docs)

        # Stage 2: Indexed prefix match on normalized_name
        if len(docs) < limit:
            remaining = limit - len(docs)
            prefix_cursor = ingredients_col.find(
                {'normalized_name': {'$regex': f'^{escaped_q}'}},
                PUBLIC_INGREDIENT_PROJECTION,
            ).limit(remaining + len(seen_names))
            prefix_docs = [doc async for doc in prefix_cursor]
            prefix_docs.sort(key=lambda d: str(d.get('normalized_name', '')))
            _add_docs(prefix_docs)

        # Stage 3: Substring fallback if still below limit
        if len(docs) < limit:
            remaining = limit - len(docs)
            sub_cursor = ingredients_col.find(
                {'normalized_name': {'$regex': escaped_q}},
                PUBLIC_INGREDIENT_PROJECTION,
            ).limit(remaining + len(seen_names))
            sub_docs = [doc async for doc in sub_cursor]
            sub_docs.sort(key=lambda d: str(d.get('normalized_name', '')))
            _add_docs(sub_docs)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to search ingredient records in database.',
        ) from exc

    public_results = [_to_public_record(doc) for doc in docs[:limit]]
    return IngredientSearchResponse(
        query=clean_text(query),
        normalized_query=normalized_q,
        count=len(public_results),
        results=public_results,
        cosing_historical_notice=HISTORICAL_COSING_NOTICE,
        cscp_absence_disclaimer=CSCP_ABSENCE_DISCLAIMER,
    )
