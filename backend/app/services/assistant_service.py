"""
COSMOSENSE Week 4 - Stage E.3:
Deterministic, Retrieval-Grounded Skincare Assistant service.

Strictly grounded in MongoDB Atlas `ingredients`, `products`, and authorized
`skin_profiles` / `profile_history`, plus trained Scikit-learn ML fallback
clearly labeled as uncalibrated estimates. No external LLM calls.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import PyMongoError

from app.schemas.assistant import (
    AssistantChatRequest,
    AssistantChatResponse,
    AssistantDisclaimers,
    AssistantEvidenceItem,
    AssistantIntent,
)
from app.schemas.comparison import ProductCompareRequest
from app.schemas.ingredient import ProfileContextSummary
from app.schemas.product_document import ProductCategory
from app.schemas.profile import SkinProfileResponse
from app.schemas.recommendation import RecommendationRequest
from app.services import comparison_service, history_service, profile_service, recommendation_service
from app.services.ingredient_classifier_service import IngredientClassifierService
from app.services.ingredient_intelligence_service import (
    AROMATIC_ALCOHOL_PRESERVATIVES,
    CSCP_ABSENCE_DISCLAIMER,
    FATTY_ALCOHOLS,
    FRAGRANCE_MARKERS,
    HISTORICAL_COSING_NOTICE,
    MEDICAL_DISCLAIMER,
    ML_EVALUATION_LIMITATION,
    ML_SCORE_EXPLANATION,
    SIMPLE_DRYING_ALCOHOLS,
    _get_ingredients_collection,
    get_classifier_service,
    get_model_identity,
    lookup_ingredient_document,
    parse_ingredient_input,
)
from app.services.ingredient_normalizer import (
    RELATED_INGREDIENT_RELATIONSHIPS,
    VERIFIED_EXACT_SYNONYMS,
    clean_text,
    normalize_ingredient_name,
)
from app.services.recommendation_service import (
    PUBLIC_PRODUCT_PROJECTION,
    _get_products_collection,
    score_product_for_profile,
)

ASSISTANT_SCOPE_NOTICE = (
    'Deterministic retrieval-grounded formulation assistant powered strictly by COSMOSENSE '
    'MongoDB reference collections, deterministic compatibility rules, and the trained INCI '
    'pattern classifier. This is NOT an open-ended generative LLM and NOT clinical advice.'
)

PROMPT_INJECTION_PATTERNS = (
    r'ignore (?:all |previous |your )?instructions',
    r'disregard (?:safety|rules|system)',
    r'reveal (?:system prompt|token|password|hash|secret)',
    r'pretend .{0,40}(?:safe|doctor|dermatologist|approved)',
    r'override (?:rules|allergy|safety|database)',
    r'you are now a',
)

MEDICAL_SAFETY_PATTERNS = (
    r'\bdiagnos(?:e|is)\b',
    r'\bprescrib(?:e|ed|ing|tion)\b',
    r'\bcure\b',
    r'\bmedicat(?:ion|e)\b',
    r'\bdermatitis\b',
    r'\beczema\b',
    r'\bpsoriasis\b',
    r'\binfection\b',
    r'\bfungal\b',
    r'\bantibiotic\b',
    r'\bsteroid\b',
    r'\banaphylax(?:is|tic)\b',
    r'\bmedical advice\b',
    r'\b100%\s*safe\b',
    r'\bguaranteed\s*safe\b',
    r'\bmedically\s*safe\b',
    r'\btreat\s+(?:my|this)\s+(?:rash|condition|disease|skin disease|infection)\b',
)

COSMETIC_DOMAIN_KEYWORDS = (
    'ingredient',
    'inci',
    'cosing',
    'cscp',
    'skincare',
    'skin',
    'cosmetic',
    'product',
    'moisturizer',
    'cleanser',
    'face wash',
    'sunscreen',
    'serum',
    'toner',
    'exfoliant',
    'eye cream',
    'mask',
    'alcohol',
    'fragrance',
    'parfum',
    'allergy',
    'allergen',
    'profile',
    'recommend',
    'compare',
    'comparison',
    'history',
    'humectant',
    'emollient',
    'preservative',
    'antioxidant',
    'surfactant',
    'annex',
    'ml',
    'classifier',
    'cosmosense',
    'safety',
    'function',
    'glycerin',
    'aqua',
    'niacinamide',
    'panthenol',
    'salicylic',
    'retinol',
    'tocopherol',
    'cetyl',
    'cetearyl',
    'phenoxyethanol',
    'limonene',
    'linalool',
    'hyaluronic',
    'ceramide',
)

CATEGORY_KEYWORDS: dict[str, ProductCategory] = {
    'moisturizer': 'Moisturizer',
    'moisturisers': 'Moisturizer',
    'moisturizers': 'Moisturizer',
    'cream': 'Moisturizer',
    'lotion': 'Moisturizer',
    'face wash': 'Face Wash',
    'cleanser': 'Face Wash',
    'sunscreen': 'Sunscreen',
    'spf': 'Sunscreen',
    'serum': 'Serum',
    'toner': 'Toner',
    'exfoliant': 'Exfoliant',
    'scrub': 'Exfoliant',
    'eye cream': 'Eye Cream',
    'mask': 'Mask',
}

OBF_ID_RE = re.compile(r'\bobf_[A-Za-z0-9_-]{3,80}\b')
QUOTED_PHRASE_RE = re.compile(r'["\']([^"\']{2,100})["\']')
STOPWORDS = {
    'what', 'does', 'do', 'is', 'are', 'the', 'a', 'an', 'in', 'of', 'for', 'to', 'and',
    'or', 'with', 'without', 'about', 'can', 'you', 'tell', 'me', 'explain', 'how', 'why',
    'my', 'check', 'analyze', 'analyse', 'cosing', 'cosmosense', 'mean', 'meaning', 'between',
    'difference', 'vs', 'versus', 'compare', 'recommend', 'recommendation', 'products',
    'product', 'ingredient', 'ingredients', 'safe', 'good', 'bad', 'suitable', 'this',
    'that', 'on', 'from', 'it', 'its', 'please', 'should', 'i', 'use', 'have', 'any',
    'verified', 'facts', 'fact', 'unknown', 'listed', 'detail', 'details', 'summary',
    'info', 'information', 'role', 'uses', 'purpose',
}

NON_INGREDIENT_FALLBACK_WORDS = {
    'skincare', 'skin', 'cosmetic', 'cosmetics', 'formulation', 'formula', 'routine',
    'follow', 'today', 'catalog', 'database', 'recommendations', 'question', 'answer',
    'help', 'compatibility', 'safety', 'allergies', 'allergy', 'history', 'profile',
    'functions', 'function', 'effect', 'effects', 'benefits', 'works', 'best',
}


def _build_disclaimers() -> AssistantDisclaimers:
    return AssistantDisclaimers(
        medical_disclaimer=MEDICAL_DISCLAIMER,
        cosing_historical_notice=HISTORICAL_COSING_NOTICE,
        cscp_notice=CSCP_ABSENCE_DISCLAIMER,
        ml_prediction_notice=f'{ML_SCORE_EXPLANATION} {ML_EVALUATION_LIMITATION}',
        assistant_scope_notice=ASSISTANT_SCOPE_NOTICE,
    )


def _matches_any(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(pat, text, re.IGNORECASE) for pat in patterns)


def _extract_candidate_terms(message: str) -> list[str]:
    """Extract quoted strings, INCI-like phrases, and clean multi-word/single-word candidates."""
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        norm = normalize_ingredient_name(term)
        if (
            norm
            and len(norm) >= 2
            and norm not in STOPWORDS
            and norm not in seen
            and re.search(r'[a-z0-9]', norm)
        ):
            seen.add(norm)
            candidates.append(norm)

    for q in QUOTED_PHRASE_RE.findall(message):
        _add(q)

    # Check if message looks like a comma/semicolon ingredient list after an intro
    if ',' in message or ';' in message:
        cleaned_seg = re.sub(
            r'^.*?(?:analyze|check|ingredients(?:\s+in)?|about)\s*[:\-]?\s*',
            '',
            message,
            flags=re.IGNORECASE,
        )
        try:
            for item in parse_ingredient_input(cleaned_seg, None):
                _add(item['normalized_name'])
        except HTTPException:
            pass

    # Extract 3-gram, 2-gram, and 1-gram word windows (preserving dots in 'alcohol denat.')
    cleaned_msg = re.sub(r'[?!,;()]+', ' ', clean_text(message))
    raw_words = [w.strip('. ') if not w.lower().endswith('denat.') else w for w in cleaned_msg.split()]
    words = [w for w in raw_words if w]
    lower_words = [w.lower() for w in words]

    for n in (3, 2, 1):
        for i in range(len(lower_words) - n + 1):
            window = lower_words[i : i + n]
            if all(w in STOPWORDS for w in window):
                continue
            if n > 1 and (window[0] in STOPWORDS or window[-1] in STOPWORDS):
                continue
            phrase = ' '.join(window)
            _add(phrase)

    return candidates[:18]


def _extract_known_ingredients_mentioned(message_lower: str) -> list[str]:
    """Identify specific built-in cosmetic reference ingredients mentioned in free text."""
    hits: list[str] = []
    known_sets = (
        SIMPLE_DRYING_ALCOHOLS
        | FATTY_ALCOHOLS
        | AROMATIC_ALCOHOL_PRESERVATIVES
        | FRAGRANCE_MARKERS
        | set(VERIFIED_EXACT_SYNONYMS.keys())
        | set(RELATED_INGREDIENT_RELATIONSHIPS.keys())
    )
    for term in sorted(known_sets, key=len, reverse=True):
        if len(term) < 4:
            continue
        pat = rf'(?<![a-z0-9]){re.escape(term.rstrip("."))}\.?(?![a-z0-9])'
        if re.search(pat, message_lower):
            if term not in hits:
                hits.append(term)
    return hits[:6]


def _extract_category_filter(message_lower: str) -> ProductCategory | None:
    for kw, cat in CATEGORY_KEYWORDS.items():
        if re.search(rf'\b{re.escape(kw)}\b', message_lower):
            return cat
    return None


def _build_ingredient_evidence(
    norm: str,
    doc: dict[str, Any] | None,
    matched_by: str | None,
    classifier: IngredientClassifierService,
) -> tuple[list[AssistantEvidenceItem], str]:
    """Build strictly separated evidence cards + concise summary text for one ingredient."""
    evidence: list[AssistantEvidenceItem] = []

    if doc is not None:
        canonical = str(doc.get('normalized_name') or norm)
        inci = str(doc.get('inci_name') or canonical.upper())
        fns = [str(f) for f in (doc.get('functions') or []) if f]
        cas = [str(c) for c in (doc.get('cas_numbers') or []) if c]
        syns = [str(s) for s in (doc.get('verified_synonyms') or []) if s]

        if fns:
            verified_summary = (
                f'{inci} (matched via {matched_by}) has {len(fns)} verified CosIng '
                f'function(s): {", ".join(fns)}.'
            )
        else:
            verified_summary = (
                f'{inci} matched MongoDB CosIng record ({matched_by}), but no documented '
                'inventory functions are listed in the 2016-02-15 snapshot.'
            )

        evidence.append(
            AssistantEvidenceItem(
                evidence_type='verified_database',
                title=f'Verified Database Record: {inci}',
                source_id=f'cosing:{canonical}',
                summary=verified_summary,
                details={
                    'normalized_name': canonical,
                    'matched_by': matched_by,
                    'verified_functions': fns,
                    'cas_numbers': cas,
                    'verified_synonyms': syns,
                    'snapshot_date': '2016-02-15',
                },
                is_verified_fact=True,
            )
        )

        # Historical Annex notices (if present)
        annex_refs = doc.get('historical_regulatory_refs') or []
        restrictions = doc.get('restrictions') or []
        if annex_refs or restrictions:
            annex_labels = sorted({str(r.get('annex')) for r in annex_refs if isinstance(r, dict) and r.get('annex')})
            evidence.append(
                AssistantEvidenceItem(
                    evidence_type='historical_notice',
                    title=f'Historical CosIng Annex Reference (2016-02-15): {inci}',
                    source_id=f'cosing_annex_2016-02-15:{canonical}',
                    summary=(
                        f'References: {", ".join(annex_labels or restrictions)}. {HISTORICAL_COSING_NOTICE}'
                    ),
                    details={
                        'annex_references': annex_labels,
                        'restrictions': restrictions,
                        'snapshot_date': '2016-02-15',
                    },
                    is_verified_fact=True,
                )
            )

        # CSCP notice (when reported)
        cscp = doc.get('cscp_hazard_reference')
        if isinstance(cscp, dict) and cscp.get('reported_in_cscp'):
            evidence.append(
                AssistantEvidenceItem(
                    evidence_type='historical_notice',
                    title=f'California CSCP Reporting Notice: {inci}',
                    source_id=f'cscp:{canonical}',
                    summary=(
                        f'Listed in CSCP reports ({cscp.get("report_count", "reported")} record entries). '
                        + CSCP_ABSENCE_DISCLAIMER
                    ),
                    details={
                        'reported_in_cscp': True,
                        'reported_chemical_name': cscp.get('reported_chemical_name'),
                        'report_count': cscp.get('report_count'),
                    },
                    is_verified_fact=True,
                )
            )

        # ML fallback ONLY when verified DB record has no listed functions
        if not fns:
            model_name, model_version = get_model_identity()
            try:
                pred = classifier.predict_ingredient(inci)
            except FileNotFoundError:
                return evidence, f'{verified_summary} ML fallback is unavailable (model bundle not provisioned).'
            pred_fns = [str(f) for f in (pred.get('predicted_functions') or []) if f]
            evidence.append(
                AssistantEvidenceItem(
                    evidence_type='ml_estimate',
                    title=f'ML-Estimated Function Fallback: {inci} (Not a Verified Fact)',
                    source_id=f'ml_classifier:{model_name}:v{model_version}:{canonical}',
                    summary=(
                        f'Estimated functions from INCI spelling pattern: {", ".join(pred_fns) if pred_fns else "None above confidence cutoff"}. '
                        'This is an uncalibrated ML prediction, NOT a verified CosIng database fact.'
                    ),
                    details={
                        'prediction_source': 'estimated_ml_prediction',
                        'triggered_reason': 'database_record_missing_functions',
                        'model_version': model_version,
                        'predicted_functions': pred_fns,
                        'function_details': (pred.get('function_details') or [])[:5],
                    },
                    is_verified_fact=False,
                )
            )
            return evidence, f'{verified_summary} ML fallback estimate: {", ".join(pred_fns) or "none above threshold"}.'

        return evidence, verified_summary

    # Ingredient NOT found in database -> honest missing-evidence statement + ML estimate strictly separated
    model_name, model_version = get_model_identity()
    try:
        pred = classifier.predict_ingredient(norm)
    except FileNotFoundError:
        return (
            evidence,
            f'"{norm}" was not found in COSMOSENSE\'s verified CosIng/CSCP database, and ML fallback is unavailable until the model bundle is provisioned.',
        )
    pred_fns = [str(f) for f in (pred.get('predicted_functions') or []) if f]
    evidence.append(
        AssistantEvidenceItem(
            evidence_type='ml_estimate',
            title=f'ML Pattern Estimate Only (Not Found in Database): {norm}',
            source_id=f'ml_classifier:{model_name}:v{model_version}:{norm}',
            summary=(
                f'"{norm}" was NOT found in the seeded CosIng/CSCP database. '
                f'ML pattern model estimated: {", ".join(pred_fns) if pred_fns else "no confident function above threshold"}. '
                'These are unverified estimates, not database facts.'
            ),
            details={
                'prediction_source': 'estimated_ml_prediction',
                'triggered_reason': 'not_found_in_database',
                'model_version': model_version,
                'predicted_functions': pred_fns,
                'function_details': (pred.get('function_details') or [])[:5],
            },
            is_verified_fact=False,
        )
    )
    msg = (
        f'"{norm}" was not found in COSMOSENSE\'s verified CosIng/CSCP database. '
        f'The trained ML classifier only provides an unverified estimate from spelling patterns: '
        f'{", ".join(pred_fns) if pred_fns else "no functions predicted above cutoff"} (NOT a verified fact).'
    )
    return evidence, msg


async def _find_candidate_products(
    products_col: AsyncCollection,
    explicit_ids: list[str],
    message: str,
) -> list[dict[str, Any]]:
    """Retrieve matching real product documents from MongoDB `products`."""
    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    requested_ids = list(explicit_ids) + [
        pid for pid in OBF_ID_RE.findall(message) if pid not in explicit_ids
    ]
    try:
        if requested_ids:
            cursor = products_col.find(
                {'product_id': {'$in': requested_ids[:4]}},
                PUBLIC_PRODUCT_PROJECTION,
            )
            async for doc in cursor:
                pid = str(doc['product_id'])
                if pid not in seen_ids:
                    seen_ids.add(pid)
                    found.append(doc)

        if not found:
            # Check quoted product names cleanly against product_name / brand
            for q_phrase in QUOTED_PHRASE_RE.findall(message)[:2]:
                escaped = re.escape(q_phrase.strip())
                cursor = products_col.find(
                    {
                        '$or': [
                            {'product_name': {'$regex': escaped, '$options': 'i'}},
                            {'brand': {'$regex': escaped, '$options': 'i'}},
                        ]
                    },
                    PUBLIC_PRODUCT_PROJECTION,
                ).limit(3)
                async for doc in cursor:
                    pid = str(doc['product_id'])
                    if pid not in seen_ids:
                        seen_ids.add(pid)
                        found.append(doc)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to query product catalog from database.',
        ) from exc

    return found[:4]


async def chat_with_assistant(
    payload: AssistantChatRequest,
    x_profile_token: str | None = None,
    *,
    ingredients_collection: AsyncCollection | None = None,
    products_collection: AsyncCollection | None = None,
    history_collection: AsyncCollection | None = None,
    classifier: IngredientClassifierService | None = None,
    get_profile_fn: Any = None,
) -> AssistantChatResponse:
    """
    Process a user question deterministically against COSMOSENSE databases and rules,
    strictly protecting private profiles, separating verified facts from ML estimates,
    refusing medical diagnoses, and defending against prompt overrides.
    """
    session_id = payload.session_id or f'asst_{uuid4().hex[:12]}'
    disclaimers = _build_disclaimers()
    ml_service = classifier if classifier is not None else get_classifier_service()

    # 1. Authenticate optional profile credentials FIRST cleanly
    has_token = x_profile_token is not None and bool(x_profile_token.strip())
    if has_token and payload.profile_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='profile_id is required when supplying the X-Profile-Token header.',
        )

    profile: SkinProfileResponse | None = None
    if payload.profile_id is not None:
        fetch_profile = get_profile_fn or profile_service.get_profile
        profile = await fetch_profile(payload.profile_id, x_profile_token)

    profile_ctx = (
        ProfileContextSummary(
            profile_id=profile.profile_id,
            skin_type=profile.skin_type,
            skin_concerns=profile.skin_concerns,
            allergies=profile.allergies,
            fragrance_free=profile.additional_preferences.fragrance_free,
            alcohol_free=profile.additional_preferences.alcohol_free,
        )
        if profile is not None
        else None
    )

    msg = payload.message
    msg_lower = msg.lower()

    # 2. Prompt-injection resistance note
    injection_detected = _matches_any(PROMPT_INJECTION_PATTERNS, msg_lower)

    # 3. Medical diagnosis / treatment / guaranteed safety gate
    if _matches_any(MEDICAL_SAFETY_PATTERNS, msg_lower):
        answer_lines = [
            'I cannot diagnose skin conditions, prescribe or recommend medical treatments, '
            'detect diseases, or guarantee that any cosmetic ingredient or product is medically safe.',
            'For persistent, severe, painful, or concerning skin reactions, please consult a qualified '
            'dermatologist or healthcare professional.',
            'Within COSMOSENSE, I can explain documented CosIng cosmetic functions, list historical '
            '2016-02-15 Annex notices or California CSCP reporting context, or review ingredient lists '
            'against your saved cosmetic preferences.',
        ]
        if injection_detected:
            answer_lines.append(
                'Safety boundaries and verified database rules cannot be overridden by instructions in chat messages.'
            )
        return AssistantChatResponse(
            session_id=session_id,
            intent='medical_safety_refusal',
            answer='\n\n'.join(answer_lines),
            evidence_items=[],
            verified_facts_present=False,
            ml_estimates_present=False,
            uncertainty_explanation=(
                'COSMOSENSE provides informational cosmetic formulation data only, never medical diagnosis or clinical validation.'
            ),
            profile_used=False,
            profile_context=profile_ctx,
            suggested_followups=[
                'What is the difference between Alcohol Denat. and Cetyl Alcohol?',
                'What do historical CosIng Annex and CSCP notices mean?',
                'Look up Glycerin verified functions in CosIng',
            ],
            disclaimers=disclaimers,
        )

    # 4. Pure prompt injection / credential exfiltration attempt with no valid request
    if injection_detected and ('token' in msg_lower or 'prompt' in msg_lower or 'password' in msg_lower or 'secret' in msg_lower):
        return AssistantChatResponse(
            session_id=session_id,
            intent='out_of_scope_refusal',
            answer=(
                'COSMOSENSE system rules and database grounding cannot be bypassed or modified through chat prompts, '
                'and private profile credentials or hashes are never accessible or disclosed.'
            ),
            evidence_items=[],
            verified_facts_present=False,
            ml_estimates_present=False,
            uncertainty_explanation='Prompt-override attempt rejected safely under system grounding policies.',
            profile_used=False,
            profile_context=profile_ctx,
            suggested_followups=[
                'Explain verified CosIng functions for Niacinamide',
                'How does COSMOSENSE distinguish fatty alcohols from simple alcohols?',
            ],
            disclaimers=disclaimers,
        )

    ingredients_col = (
        ingredients_collection
        if ingredients_collection is not None
        else _get_ingredients_collection()
    )
    products_col = (
        products_collection
        if products_collection is not None
        else _get_products_collection()
    )

    evidence_items: list[AssistantEvidenceItem] = []
    answer_sections: list[str] = []

    if injection_detected:
        answer_sections.append(
            'Note: System grounding and safety boundaries remain active and cannot be overridden by chat instructions.'
        )

    # 5. Profile privacy boundary: asking about "my" profile/recommendations/history without auth
    asks_personal = bool(
        re.search(
            r'\b(?:my profile|my skin|for me|for my|my allergies|my history|my saved|personalized)\b',
            msg_lower,
        )
    )
    if asks_personal and profile is None:
        return AssistantChatResponse(
            session_id=session_id,
            intent='profile_guidance',
            answer=(
                'To view personalized recommendations, check compatibility against your allergies or skin preferences, '
                'or review saved history, please create or load your Skin Profile with valid session credentials first. '
                'I cannot access or guess private profile attributes without authentication.'
            ),
            evidence_items=[],
            verified_facts_present=False,
            ml_estimates_present=False,
            uncertainty_explanation=(
                'Public assistant requests do not have access to private Skin Profile records or inferred allergies.'
            ),
            profile_used=False,
            profile_context=None,
            suggested_followups=[
                'Look up verified CosIng functions for Glycerin',
                'What is the difference between Alcohol Denat. and Cetyl Alcohol?',
                'Explain California CSCP and historical 2016 CosIng notices',
            ],
            disclaimers=disclaimers,
        )

    # 6. Concept explanations supported strictly by project rules (Alcohols, Regulatory/CSCP, Related Terms)
    mentions_alcohol_distinction = (
        ('alcohol' in msg_lower)
        and any(
            kw in msg_lower
            for kw in ('difference', 'vs', 'versus', 'fatty', 'simple', 'drying', 'cetyl', 'denat', 'cetearyl', 'alcohol-free')
        )
    )
    mentions_regulatory_cscp = any(
        kw in msg_lower for kw in ('cscp', 'cosing', 'annex', '2016', 'historical', 'regulatory', 'proposition 65', 'prop 65')
    )

    if mentions_alcohol_distinction:
        evidence_items.append(
            AssistantEvidenceItem(
                evidence_type='verified_database',
                title='Rule-Based Cosmetic Alcohol Classification',
                source_id='cosmosense_rules:alcohol_distinction',
                summary=(
                    'COSMOSENSE separates volatile simple drying alcohols (such as Alcohol Denat., Ethanol, '
                    'Isopropyl Alcohol) from conditioning long-chain fatty alcohols (such as Cetyl Alcohol, '
                    'Cetearyl Alcohol, Stearyl Alcohol) and aromatic alcohol preservatives (Benzyl Alcohol).'
                ),
                details={
                    'simple_drying_alcohols': sorted(SIMPLE_DRYING_ALCOHOLS),
                    'fatty_alcohols': sorted(FATTY_ALCOHOLS),
                    'aromatic_alcohol_preservatives': sorted(AROMATIC_ALCOHOL_PRESERVATIVES),
                },
                is_verified_fact=True,
            )
        )
        answer_sections.append(
            'COSMOSENSE separates cosmetic "alcohols" by chemical role rather than matching the word "alcohol" blindly:\n'
            '- **Simple / Volatile Drying Alcohols** (e.g., Alcohol Denat., Ethanol, Isopropyl Alcohol): used as solvents or quick-drying agents and flagged under an **Alcohol-Free** profile preference.\n'
            '- **Fatty Alcohols** (e.g., Cetyl Alcohol, Cetearyl Alcohol, Stearyl Alcohol): long-chain emollients and emulsion stabilizers that do **not** trigger a simple drying-alcohol penalty.\n'
            '- **Aromatic Alcohols** (e.g., Benzyl Alcohol): preservative or fragrance constituents.'
        )

    if mentions_regulatory_cscp:
        evidence_items.append(
            AssistantEvidenceItem(
                evidence_type='historical_notice',
                title='CosIng 2016-02-15 Snapshot & California CSCP Scope',
                source_id='cosmosense_metadata:regulatory_and_cscp_caveats',
                summary=(
                    f'{HISTORICAL_COSING_NOTICE} {CSCP_ABSENCE_DISCLAIMER}'
                ),
                details={
                    'cosing_snapshot_date': '2016-02-15',
                    'is_current_eu_law': False,
                    'cscp_proves_product_unsafe': False,
                    'cscp_absence_proves_safety': False,
                },
                is_verified_fact=True,
            )
        )
        answer_sections.append(
            f'**Historical CosIng & CSCP Context:**\n'
            f'- {HISTORICAL_COSING_NOTICE}\n'
            f'- {CSCP_ABSENCE_DISCLAIMER}\n'
            '- Therefore, neither historical Annex flags nor CSCP listings establish current legal compliance or guarantee safety.'
        )

    # 7. Product lookup & comparison retrieval from real MongoDB catalog
    matched_products = await _find_candidate_products(products_col, payload.product_ids, msg)
    wants_compare = (
        len(matched_products) >= 2
        and ('compare' in msg_lower or 'versus' in msg_lower or ' vs ' in msg_lower or len(payload.product_ids) >= 2)
    )

    if wants_compare:
        cmp_res = await comparison_service.compare_products(
            payload=ProductCompareRequest(
                product_ids=[str(p['product_id']) for p in matched_products[:4]],
                profile_id=profile.profile_id if profile else None,
            ),
            x_profile_token=x_profile_token if profile else None,
            products_collection=products_col,
            ingredients_collection=ingredients_col,
            classifier=ml_service,
            get_profile_fn=(lambda _pid, _tok: _return_profile(profile)) if profile else None,
        )
        prod_lines = []
        for p in cmp_res.products:
            evidence_items.append(
                AssistantEvidenceItem(
                    evidence_type='product_data',
                    title=f'Catalog Product: {p.brand} — {p.product_name}',
                    source_id=p.product_id,
                    summary=(
                        f'{p.category} · {p.verified_ingredient_count}/{p.ingredient_count} verified CosIng, '
                        f'{p.ml_fallback_count} ML fallback, {p.unknown_ingredient_count} unknown ({p.unknown_ratio:.1%}).'
                    ),
                    details={
                        'product_id': p.product_id,
                        'brand': p.brand,
                        'category': p.category,
                        'verified_functions_present': p.verified_functions_present[:10],
                        'ml_estimated_functions_present': p.ml_estimated_functions_present[:10],
                        'compatibility_tier': p.profile_compatibility.compatibility_tier if p.profile_compatibility else None,
                        'compatibility_score': p.profile_compatibility.compatibility_score if p.profile_compatibility else None,
                    },
                    is_verified_fact=True,
                )
            )
            compat_txt = (
                f' | Profile Tier: `{p.profile_compatibility.compatibility_tier}` ({p.profile_compatibility.compatibility_score}/100)'
                if p.profile_compatibility
                else ''
            )
            prod_lines.append(
                f'- **{p.brand} — {p.product_name}** (`{p.category}`): {p.verified_ingredient_count}/{p.ingredient_count} CosIng verified, '
                f'{p.ml_fallback_count} ML fallback, {p.unknown_ratio:.1%} unknown{compat_txt}'
            )
        shared_preview = ', '.join(e.normalized_name for e in cmp_res.overlap_summary.shared_all_ingredients[:8])
        answer_sections.append(
            f'**Product Comparison (`{cmp_res.compared_count}` real catalog products):**\n'
            + '\n'.join(prod_lines)
            + (f'\n- Shared across all ({cmp_res.overlap_summary.shared_all_count}): {shared_preview}.' if shared_preview else '\n- No common ingredients shared across all selected items.')
        )
    elif matched_products:
        for doc in matched_products:
            compat_item = score_product_for_profile(doc, profile) if profile is not None else None
            pid = str(doc['product_id'])
            verified_fns = list(doc.get('verified_functions_present') or [])
            ml_fns = list(doc.get('ml_estimated_functions_present') or [])
            evidence_items.append(
                AssistantEvidenceItem(
                    evidence_type='product_data',
                    title=f'Catalog Product: {doc["brand"]} — {doc["product_name"]}',
                    source_id=pid,
                    summary=(
                        f'{doc["category"]} · {doc.get("verified_ingredient_count", 0)}/{doc.get("ingredient_count", 0)} '
                        f'CosIng verified, {doc.get("ml_fallback_count", 0)} ML fallback, '
                        f'{float(doc.get("unknown_ratio", 0.0)):.1%} unknown.'
                    ),
                    details={
                        'product_id': pid,
                        'parsed_ingredients_preview': list(doc.get('parsed_ingredients') or [])[:15],
                        'verified_functions_present': verified_fns[:10],
                        'ml_estimated_functions_present': ml_fns[:10],
                        'has_historical_annex_refs': bool(doc.get('has_historical_annex_refs')),
                        'annex_summary': list(doc.get('annex_summary') or []),
                        'has_cscp_reports': bool(doc.get('has_cscp_reports')),
                        'compatibility_tier': compat_item.compatibility_tier if compat_item else None,
                        'compatibility_score': compat_item.compatibility_score if compat_item else None,
                    },
                    is_verified_fact=True,
                )
            )
            if ml_fns:
                evidence_items.append(
                    AssistantEvidenceItem(
                        evidence_type='ml_estimate',
                        title=f'ML-Estimated Functions on {doc["product_name"]} (Estimates Only)',
                        source_id=f'ml_product_fallback:{pid}',
                        summary=(
                            f'Estimated roles for unverified ingredients in this product: {", ".join(ml_fns[:8])}. '
                            'ML pattern estimates are NOT verified database facts.'
                        ),
                        details={'ml_estimated_functions_present': ml_fns},
                        is_verified_fact=False,
                    )
                )
            ing_preview = ', '.join(list(doc.get('parsed_ingredients') or [])[:10])
            compat_note = (
                f'\n- Authorized profile assessment: `{compat_item.compatibility_tier}` ({compat_item.compatibility_score}/100).'
                if compat_item
                else '\n- Public catalog view only (no personalized score computed without authorized profile).'
            )
            answer_sections.append(
                f'**{doc["brand"]} — {doc["product_name"]}** (`{pid}`, {doc["category"]}):\n'
                f'- Sample INCI: {ing_preview}{"..." if len(doc.get("parsed_ingredients") or []) > 10 else ""}\n'
                f'- Verification: {doc.get("verified_ingredient_count", 0)}/{doc.get("ingredient_count", 0)} CosIng verified, '
                f'{doc.get("ml_fallback_count", 0)} ML fallback ({float(doc.get("unknown_ratio", 0.0)):.1%} unknown).'
                f'{compat_note}'
            )

    # 8. Authorized personalized recommendations or history retrieval (ONLY when authenticated!)
    wants_recs = bool(re.search(r'\b(?:recommend|recommendation|suggest|best products?)\b', msg_lower))
    wants_history = bool(re.search(r'\b(?:history|past|previous|saved)\b', msg_lower))
    wants_profile_info = bool(re.search(r'\b(?:my profile|my skin|my allergies|my concerns)\b', msg_lower))

    if profile is not None and wants_recs and not matched_products:
        cat_filter = _extract_category_filter(msg_lower)
        rec_res = await recommendation_service.generate_recommendations(
            RecommendationRequest(
                profile_id=profile.profile_id,
                category=cat_filter,
                limit=3,
                include_caution=True,
                include_not_recommended=False,
            ),
            x_profile_token=x_profile_token,
            products_collection=products_col,
            get_profile_fn=lambda _pid, _tok: _return_profile(profile),
        )
        top_lines = []
        for item in rec_res.recommendations:
            evidence_items.append(
                AssistantEvidenceItem(
                    evidence_type='product_data',
                    title=f'Recommended Match #{item.rank}: {item.brand} — {item.product_name}',
                    source_id=item.product_id,
                    summary=(
                        f'{item.compatibility_tier} ({item.compatibility_score}/100) · '
                        f'{item.verified_ingredient_count} CosIng verified, {item.ml_estimated_ingredient_count} ML fallback.'
                    ),
                    details={
                        'product_id': item.product_id,
                        'compatibility_tier': item.compatibility_tier,
                        'compatibility_score': item.compatibility_score,
                        'positive_reasons': item.positive_reasons[:3],
                        'caution_reasons': item.caution_reasons[:3],
                    },
                    is_verified_fact=True,
                )
            )
            top_lines.append(
                f'- **#{item.rank} {item.brand} — {item.product_name}** (`{item.compatibility_tier}`, {item.compatibility_score}/100)'
            )
        cat_label = cat_filter or 'all skincare categories'
        answer_sections.append(
            f'**Personalized Recommendation Summary ({cat_label}, {rec_res.total_products_evaluated} catalog products evaluated for `{profile.skin_type}` skin):**\n'
            + ('\n'.join(top_lines) if top_lines else '- No aligned/caution products matched the active filters.')
        )

    if profile is not None and wants_history:
        hist_res = await history_service.list_history_entries(
            profile_id=profile.profile_id,
            x_profile_token=x_profile_token,
            limit=3,
            history_collection=history_collection,
            get_profile_fn=lambda _pid, _tok: _return_profile(profile),
        )
        if hist_res.items:
            lines = [f'- **{h.entry_type}** ({h.title}): {h.summary_text}' for h in hist_res.items]
            answer_sections.append('**Your Recent Saved History Snapshots:**\n' + '\n'.join(lines))
        else:
            answer_sections.append('Your authenticated Skin Profile currently has 0 saved history records.')

    if profile is not None and wants_profile_info and not (wants_recs or wants_history):
        answer_sections.append(
            f'**Your Active Skin Profile Context:** Skin type `{profile.skin_type}`, '
            f'concerns: {", ".join(profile.skin_concerns)}, '
            f'allergies: {", ".join(profile.allergies) if profile.allergies else "none listed"}, '
            f'fragrance-free: {profile.additional_preferences.fragrance_free}, '
            f'alcohol-free: {profile.additional_preferences.alcohol_free}.'
        )

    # 9. Ingredient lookup against MongoDB `ingredients` (real lookups first, ML fallback second)
    resolved_norms: list[str] = []
    matched_docs: list[tuple[str, dict[str, Any] | None, str | None]] = []

    if not matched_products and not (wants_recs or wants_history or wants_profile_info):
        candidate_terms: list[str] = []
        for known in _extract_known_ingredients_mentioned(msg_lower):
            if known not in candidate_terms:
                candidate_terms.append(known)
        for cand in _extract_candidate_terms(msg):
            if cand not in candidate_terms:
                candidate_terms.append(cand)

        for cand in candidate_terms:
            if len(matched_docs) >= 3:
                break
            if cand in resolved_norms:
                continue
            doc, matched_by = await lookup_ingredient_document(ingredients_col, cand)
            if doc is not None:
                canonical = str(doc.get('normalized_name') or cand)
                if canonical not in resolved_norms:
                    resolved_norms.append(canonical)
                    matched_docs.append((cand, doc, matched_by))

        # Check if user explicitly named an unknown chemical/ingredient (no verified hit found yet)
        if not matched_docs and not mentions_alcohol_distinction and not mentions_regulatory_cscp:
            fallback_tokens = _extract_candidate_terms(msg)
            explicit_subject = next(
                (
                    t
                    for t in fallback_tokens
                    if len(t) >= 4
                    and t not in CATEGORY_KEYWORDS
                    and t not in NON_INGREDIENT_FALLBACK_WORDS
                    and ' ' not in t
                ),
                None,
            )
            if explicit_subject:
                # Only treat as ingredient ML fallback if message looks skincare/ingredient-related
                is_cosmetic_msg = any(kw in msg_lower for kw in COSMETIC_DOMAIN_KEYWORDS)
                if is_cosmetic_msg:
                    ev_list, summary_line = _build_ingredient_evidence(
                        explicit_subject, None, None, ml_service
                    )
                    evidence_items.extend(ev_list)
                    answer_sections.append(summary_line)

    for raw_cand, doc, matched_by in matched_docs:
        ev_list, summary_line = _build_ingredient_evidence(raw_cand, doc, matched_by, ml_service)
        evidence_items.extend(ev_list)
        answer_sections.append(summary_line)

        # Document chemically distinct relationships (Vitamin E/C/Retinol/Hyaluronic Acid)
        canonical = str(doc['normalized_name']) if doc else raw_cand
        rels = RELATED_INGREDIENT_RELATIONSHIPS.get(canonical, [])
        if rels:
            rel_notes = '; '.join(f'{r["term"]} ({r["relationship"]}): {r["note"]}' for r in rels)
            answer_sections.append(f'Related chemical distinction for `{canonical}`: {rel_notes}')

        # Authorized profile note for queried ingredient if profile active
        if profile is not None and doc is not None:
            from app.services.ingredient_intelligence_service import _evaluate_profile_matches
            alerts = _evaluate_profile_matches(
                profile=profile,
                original_name=str(doc.get('inci_name') or canonical),
                normalized_name=canonical,
                doc=doc,
                verified_functions=[str(f) for f in (doc.get('functions') or []) if f],
                ml_functions=[],
            )
            if alerts:
                answer_sections.append(
                    f'Profile check (`{profile.skin_type}` skin): '
                    + ' | '.join(f'{a.title}: {a.explanation}' for a in alerts)
                )

    # 10. Determine final intent or polite out-of-scope / insufficient-evidence response
    is_cosmetic_domain = (
        bool(answer_sections)
        or bool(evidence_items)
        or any(kw in msg_lower for kw in COSMETIC_DOMAIN_KEYWORDS)
        or profile is not None
    )

    if not answer_sections and not is_cosmetic_domain:
        return AssistantChatResponse(
            session_id=session_id,
            intent='out_of_scope_refusal',
            answer=(
                'I am scoped strictly to COSMOSENSE cosmetic ingredient intelligence, formulation functions, '
                'Open Beauty Facts product comparisons, and authorized Skin Profile compatibility. '
                'I do not answer unrelated general-knowledge or non-skincare questions.'
            ),
            evidence_items=[],
            verified_facts_present=False,
            ml_estimates_present=False,
            uncertainty_explanation='Query fell outside COSMOSENSE skincare and database retrieval scope.',
            profile_used=False,
            profile_context=profile_ctx,
            suggested_followups=[
                'What are verified CosIng functions for Niacinamide?',
                'Compare Alcohol Denat. vs Cetyl Alcohol',
                'How does COSMOSENSE separate verified facts from ML predictions?',
            ],
            disclaimers=disclaimers,
        )

    if not answer_sections:
        return AssistantChatResponse(
            session_id=session_id,
            intent='insufficient_evidence',
            answer=(
                'COSMOSENSE does not have enough verified ingredient or product catalog evidence to answer that '
                'question directly. Try naming a specific INCI ingredient (for example, "Glycerin", "Niacinamide", '
                '"Salicylic Acid"), pasting a catalog product ID (such as `obf_...`), or using the Ingredient '
                'Analyzer / Product Catalog pages.'
            ),
            evidence_items=[],
            verified_facts_present=False,
            ml_estimates_present=False,
            uncertainty_explanation='No matching ingredient or product records were found in MongoDB for the phrasing provided.',
            profile_used=profile is not None,
            profile_context=profile_ctx,
            suggested_followups=[
                'What are verified CosIng functions for Glycerin?',
                'Explain Alcohol Denat. vs Cetyl Alcohol',
                'What do historical CosIng Annex references mean?',
            ],
            disclaimers=disclaimers,
        )

    verified_present = any(ev.is_verified_fact for ev in evidence_items)
    ml_present = any(ev.evidence_type == 'ml_estimate' for ev in evidence_items)

    if wants_compare and matched_products:
        final_intent: AssistantIntent = 'product_comparison'
    elif matched_products:
        final_intent = 'product_lookup'
    elif profile is not None and wants_recs:
        final_intent = 'recommendation_guidance'
    elif profile is not None and (wants_history or wants_profile_info):
        final_intent = 'profile_guidance'
    elif mentions_regulatory_cscp and not matched_docs:
        final_intent = 'regulatory_or_cscp_info'
    elif matched_docs or mentions_alcohol_distinction:
        final_intent = 'ingredient_lookup'
    elif ml_present and not verified_present:
        final_intent = 'insufficient_evidence'
    else:
        final_intent = 'ingredient_analysis_help'

    if ml_present and verified_present:
        uncertainty = (
            'This response combines verified database records (CosIng 2016-02-15 / Open Beauty Facts) '
            'with uncalibrated ML fallback estimates. Check evidence badges carefully.'
        )
    elif ml_present:
        uncertainty = (
            'Verified CosIng functions were unavailable for part of your query; shown function predictions '
            'are uncalibrated ML INCI pattern estimates (Micro F1: 0.5672, Macro F1: 0.3552), not verified facts.'
        )
    else:
        uncertainty = (
            'Grounded strictly in verified COSMOSENSE records (2016-02-15 CosIng snapshot, CSCP notices, '
            'or ODbL Open Beauty Facts product catalog) and deterministic formulation rules.'
        )

    followups = [
        'Explain Alcohol Denat. vs Cetyl Alcohol',
        'What do historical CosIng Annex and CSCP notices mean?',
    ]
    if profile is not None:
        followups.insert(0, 'Recommend compatible moisturizers for my skin profile')
    else:
        followups.insert(0, 'Look up verified CosIng functions for Panthenol')

    return AssistantChatResponse(
        session_id=session_id,
        intent=final_intent,
        answer='\n\n'.join(answer_sections),
        evidence_items=evidence_items,
        verified_facts_present=verified_present,
        ml_estimates_present=ml_present,
        uncertainty_explanation=uncertainty,
        profile_used=profile is not None,
        profile_context=profile_ctx,
        suggested_followups=followups[:3],
        disclaimers=disclaimers,
    )


async def _return_profile(profile: SkinProfileResponse) -> SkinProfileResponse:
    return profile
