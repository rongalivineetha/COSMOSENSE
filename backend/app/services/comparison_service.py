"""
COSMOSENSE Week 4 - Stage E.1:
Real side-by-side cosmetic product comparison using MongoDB Atlas `products`
and `ingredients` collections, ML fallback separation, and existing
`recommendation_service.score_product_for_profile` for authorized profile scoring.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import PyMongoError

from app.schemas.comparison import (
    ComparedIngredientEntry,
    ComparedProductItem,
    ComparisonDisclaimers,
    ComparisonOverlapSummary,
    IngredientPositionInfo,
    ProductCompareRequest,
    ProductCompareResponse,
)
from app.schemas.ingredient import ProfileContextSummary
from app.schemas.recommendation import RecommendedProductItem
from app.schemas.profile import SkinProfileResponse
from app.services import profile_service
from app.services.ingredient_classifier_service import IngredientClassifierService
from app.services.ingredient_intelligence_service import (
    HISTORICAL_COSING_NOTICE,
    PUBLIC_INGREDIENT_PROJECTION,
    get_classifier_service,
    _get_ingredients_collection,
)
from app.services.ingredient_normalizer import VERIFIED_EXACT_SYNONYMS, normalize_ingredient_name
from app.services.recommendation_service import (
    ML_ESTIMATION_LABEL,
    PRODUCT_CSCP_NOT_REPORTED_NOTICE,
    PRODUCT_CSCP_REPORTED_NOTICE,
    PUBLIC_PRODUCT_PROJECTION,
    _build_attribution,
    _detect_ingredient_markers,
    _get_products_collection,
    _tier_sort_priority,
    build_disclaimers,
    score_product_for_profile,
)

INCI_ORDER_DISCLAIMER = (
    'Ingredient listing positions reflect catalog INCI order (typically descending '
    'predominance above ~1%). Position numbers do NOT establish exact percentage '
    'concentration, bioavailable dose, or clinical potency.'
)


async def _batch_lookup_ingredients(
    ingredients_col: AsyncCollection,
    unique_norms: list[str],
) -> dict[str, dict[str, Any]]:
    """Batch read-only lookup over `ingredients` preserving synonym & dot-variant resolution."""
    if not unique_norms:
        return {}

    query_terms: set[str] = set()
    for norm in unique_norms:
        query_terms.add(norm)
        if norm.endswith('.'):
            query_terms.add(norm[:-1].strip())
        else:
            query_terms.add(f'{norm}.')
        for syn in VERIFIED_EXACT_SYNONYMS.get(norm, []):
            query_terms.add(syn.lower())

    term_list = [t for t in query_terms if t]
    try:
        cursor = ingredients_col.find(
            {
                '$or': [
                    {'normalized_name': {'$in': term_list}},
                    {'verified_synonyms': {'$in': term_list}},
                ]
            },
            PUBLIC_INGREDIENT_PROJECTION,
        )
        docs = [doc async for doc in cursor]
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to query ingredient details for product comparison.',
        ) from exc

    by_norm: dict[str, dict[str, Any]] = {}
    by_syn: dict[str, dict[str, Any]] = {}
    for doc in docs:
        d_norm = normalize_ingredient_name(doc.get('normalized_name'))
        if d_norm:
            by_norm[d_norm] = doc
        for syn in doc.get('verified_synonyms') or []:
            s_norm = normalize_ingredient_name(syn)
            if s_norm and s_norm not in by_syn:
                by_syn[s_norm] = doc

    resolved: dict[str, dict[str, Any]] = {}
    for norm in unique_norms:
        if norm in by_norm:
            resolved[norm] = by_norm[norm]
            continue
        dot_var = norm[:-1].strip() if norm.endswith('.') else f'{norm}.'
        if dot_var and dot_var in by_norm:
            resolved[norm] = by_norm[dot_var]
            continue
        if norm in by_syn:
            resolved[norm] = by_syn[norm]
            continue
        for syn in VERIFIED_EXACT_SYNONYMS.get(norm, []):
            syn_key = syn.lower()
            if syn_key in by_norm:
                resolved[norm] = by_norm[syn_key]
                break

    return resolved


def _build_ingredient_entry(
    norm: str,
    ing_doc: dict[str, Any] | None,
    ml_cache: dict[str, list[str]],
    classifier: IngredientClassifierService,
    positions_by_product: list[IngredientPositionInfo],
    markers_lookup: dict[str, str],
) -> ComparedIngredientEntry:
    db_functions = [str(f) for f in (ing_doc.get('functions') or []) if f] if ing_doc else []
    if ing_doc is None:
        lookup_status = 'not_in_database'
    elif db_functions:
        lookup_status = 'database_matched_with_functions'
    else:
        lookup_status = 'database_matched_no_functions'

    ml_functions: list[str] = []
    ml_label: str | None = None
    if lookup_status != 'database_matched_with_functions':
        if norm not in ml_cache:
            query_name = (ing_doc.get('inci_name') if ing_doc else None) or norm
            try:
                pred = classifier.predict_ingredient(str(query_name))
                ml_cache[norm] = [str(f) for f in (pred.get('predicted_functions') or []) if f]
            except FileNotFoundError:
                ml_cache[norm] = []
        ml_functions = ml_cache[norm]
        ml_label = ML_ESTIMATION_LABEL

    annexes = sorted(
        {
            str(ref['annex'])
            for ref in ((ing_doc.get('historical_regulatory_refs') or []) if ing_doc else [])
            if isinstance(ref, dict) and ref.get('annex')
        }
    )
    cscp = ing_doc.get('cscp_hazard_reference') if ing_doc else None
    reported_cscp = bool(isinstance(cscp, dict) and cscp.get('reported_in_cscp'))

    marker_kind = markers_lookup.get(norm)
    is_fragrance = (marker_kind == 'fragrance') or ('PERFUMING' in db_functions)
    alcohol_type = None
    if marker_kind in {'simple_drying_alcohol', 'fatty_alcohol'}:
        alcohol_type = marker_kind  # type: ignore[assignment]

    return ComparedIngredientEntry(
        normalized_name=norm,
        lookup_status=lookup_status,
        verified_functions=db_functions,
        ml_estimated_functions=ml_functions,
        ml_estimation_label=ml_label,
        positions_by_product=positions_by_product,
        historical_annexes=annexes,
        reported_in_cscp=reported_cscp,
        is_fragrance_marker=is_fragrance,
        alcohol_type=alcohol_type,
    )


def _compute_position_map(doc: dict[str, Any]) -> list[str]:
    raw_positions = doc.get('ingredient_positions') or doc.get('parsed_ingredients') or []
    ordered: list[str] = []
    for tok in raw_positions:
        norm = normalize_ingredient_name(str(tok))
        if norm:
            ordered.append(norm)
    return ordered


async def compare_products(
    payload: ProductCompareRequest,
    x_profile_token: str | None = None,
    *,
    products_collection: AsyncCollection | None = None,
    ingredients_collection: AsyncCollection | None = None,
    classifier: IngredientClassifierService | None = None,
    get_profile_fn: Any = None,
) -> ProductCompareResponse:
    """
    Compare 2 to 4 real catalog products side-by-side: shared & unique INCI ingredients,
    1-based listing positions, verified CosIng vs ML functions, unknown ratios,
    alcohol/fragrance markers, 2016-02-15 Annex refs, CSCP notices, and optional
    authorized Skin Profile compatibility via recommendation_service.score_product_for_profile.
    """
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

    products_col = products_collection if products_collection is not None else _get_products_collection()
    try:
        cursor = products_col.find(
            {'product_id': {'$in': payload.product_ids}},
            PUBLIC_PRODUCT_PROJECTION,
        )
        found_docs = [doc async for doc in cursor]
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve products for comparison from database.',
        ) from exc

    docs_by_id = {str(doc['product_id']): doc for doc in found_docs}
    missing_ids = [pid for pid in payload.product_ids if pid not in docs_by_id]
    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product(s) not found: {', '.join(missing_ids)}.",
        )

    ordered_docs = [docs_by_id[pid] for pid in payload.product_ids]

    # Pre-index positions and markers per product
    product_parsed: dict[str, list[str]] = {}
    product_ordered_list: dict[str, list[str]] = {}
    first_pos_by_prod: dict[str, dict[str, int]] = {}
    markers_by_prod: dict[str, dict[str, Any]] = {}
    global_marker_kind: dict[str, str] = {}
    all_unique_norms: list[str] = []
    seen_global: set[str] = set()

    for doc in ordered_docs:
        pid = str(doc['product_id'])
        ordered_list = _compute_position_map(doc)
        product_ordered_list[pid] = ordered_list

        pos_map: dict[str, int] = {}
        for idx, norm in enumerate(ordered_list, start=1):
            if norm not in pos_map:
                pos_map[norm] = idx
        first_pos_by_prod[pid] = pos_map

        parsed = [
            normalize_ingredient_name(str(x))
            for x in (doc.get('parsed_ingredients') or [])
            if normalize_ingredient_name(str(x))
        ] or list(pos_map.keys())
        product_parsed[pid] = parsed

        markers = _detect_ingredient_markers(doc)
        markers_by_prod[pid] = markers
        for tok in markers['simple_hits']:
            global_marker_kind[tok] = 'simple_drying_alcohol'
        for tok in markers['fatty_hits']:
            global_marker_kind.setdefault(tok, 'fatty_alcohol')
        for tok in markers['fragrance_hits']:
            global_marker_kind.setdefault(tok, 'fragrance')

        for norm in parsed:
            if norm not in seen_global:
                seen_global.add(norm)
                all_unique_norms.append(norm)

    ingredients_col = (
        ingredients_collection
        if ingredients_collection is not None
        else _get_ingredients_collection()
    )
    ing_docs_map = await _batch_lookup_ingredients(ingredients_col, all_unique_norms)
    ml_service = classifier if classifier is not None else get_classifier_service()
    ml_cache: dict[str, list[str]] = {}

    # Compute membership counts across the N selected products
    membership: dict[str, list[dict[str, Any]]] = {norm: [] for norm in all_unique_norms}
    for doc in ordered_docs:
        pid = str(doc['product_id'])
        for norm in set(product_parsed[pid]):
            membership[norm].append(doc)

    total_products = len(ordered_docs)
    shared_all_entries: list[ComparedIngredientEntry] = []
    shared_partial_entries: list[ComparedIngredientEntry] = []

    def _positions_for_norm(norm: str, docs_subset: list[dict[str, Any]]) -> list[IngredientPositionInfo]:
        out: list[IngredientPositionInfo] = []
        for d in docs_subset:
            p_id = str(d['product_id'])
            pos = first_pos_by_prod[p_id].get(norm)
            if pos is not None:
                out.append(
                    IngredientPositionInfo(
                        product_id=p_id,
                        product_name=str(d['product_name']),
                        position=pos,
                    )
                )
        return out

    for norm in all_unique_norms:
        holding_docs = membership[norm]
        if len(holding_docs) == total_products:
            shared_all_entries.append(
                _build_ingredient_entry(
                    norm=norm,
                    ing_doc=ing_docs_map.get(norm),
                    ml_cache=ml_cache,
                    classifier=ml_service,
                    positions_by_product=_positions_for_norm(norm, ordered_docs),
                    markers_lookup=global_marker_kind,
                )
            )
        elif len(holding_docs) >= 2:
            shared_partial_entries.append(
                _build_ingredient_entry(
                    norm=norm,
                    ing_doc=ing_docs_map.get(norm),
                    ml_cache=ml_cache,
                    classifier=ml_service,
                    positions_by_product=_positions_for_norm(norm, holding_docs),
                    markers_lookup=global_marker_kind,
                )
            )

    # Optional authorized profile compatibility using the single existing scorer
    compat_by_id: dict[str, RecommendedProductItem] = {}
    if profile is not None:
        scored_list = [score_product_for_profile(doc, profile) for doc in ordered_docs]
        sorted_for_rank = sorted(
            scored_list,
            key=lambda item: (
                _tier_sort_priority(item.compatibility_tier),
                -item.compatibility_score,
                item.data_quality.unknown_ratio,
                item.product_name.lower(),
            ),
        )
        rank_by_id = {item.product_id: idx for idx, item in enumerate(sorted_for_rank, start=1)}
        for item in scored_list:
            compat_by_id[item.product_id] = item.model_copy(update={'rank': rank_by_id[item.product_id]})

    compared_items: list[ComparedProductItem] = []
    unique_counts_by_product: dict[str, int] = {}

    for doc in ordered_docs:
        pid = str(doc['product_id'])
        parsed = product_parsed[pid]
        markers = markers_by_prod[pid]

        unique_entries: list[ComparedIngredientEntry] = []
        for norm in parsed:
            if len(membership[norm]) == 1:
                unique_entries.append(
                    _build_ingredient_entry(
                        norm=norm,
                        ing_doc=ing_docs_map.get(norm),
                        ml_cache=ml_cache,
                        classifier=ml_service,
                        positions_by_product=_positions_for_norm(norm, [doc]),
                        markers_lookup=global_marker_kind,
                    )
                )

        unique_counts_by_product[pid] = len(unique_entries)
        unknown_list = [norm for norm in parsed if norm not in ing_docs_map]

        has_annex = bool(doc.get('has_historical_annex_refs', False))
        annex_summary = [str(a) for a in (doc.get('annex_summary') or [])]
        hist_notice = (
            f"Historical Annex reference(s): {', '.join(annex_summary)}. {HISTORICAL_COSING_NOTICE}"
            if has_annex
            else f'No historical CosIng Annex II-VI references matched in product records. {HISTORICAL_COSING_NOTICE}'
        )

        has_cscp = bool(doc.get('has_cscp_reports', False))
        cscp_text = PRODUCT_CSCP_REPORTED_NOTICE if has_cscp else PRODUCT_CSCP_NOT_REPORTED_NOTICE

        verified_fns = [str(f).upper() for f in (doc.get('verified_functions_present') or []) if f]
        ml_fns = [str(f).upper() for f in (doc.get('ml_estimated_functions_present') or []) if f]
        ing_count = int(doc.get('ingredient_count') or len(parsed))

        compared_items.append(
            ComparedProductItem(
                product_id=pid,
                product_name=str(doc['product_name']),
                brand=str(doc['brand']),
                category=doc['category'],
                lang=doc.get('lang'),
                ingredient_count=ing_count,
                has_complete_inci=bool(doc.get('has_complete_inci', False)),
                ingredient_list_ordered=product_ordered_list[pid],
                unique_ingredients=unique_entries,
                unknown_ingredients=unknown_list,
                verified_ingredient_count=int(doc.get('verified_ingredient_count', 0)),
                ml_fallback_count=int(doc.get('ml_fallback_count', 0)),
                unknown_ingredient_count=int(doc.get('unknown_ingredient_count', len(unknown_list))),
                unknown_ratio=float(doc.get('unknown_ratio', 0.0)),
                data_quality_flags=[str(f) for f in (doc.get('data_quality_flags') or [])],
                verified_functions_present=verified_fns,
                ml_estimated_functions_present=ml_fns,
                ml_estimation_label=ML_ESTIMATION_LABEL,
                contains_fragrance_markers=markers['has_fragrance'],
                contains_simple_alcohol=markers['has_simple'],
                contains_fatty_alcohol=markers['has_fatty'],
                simple_alcohols_detected=markers['simple_hits'],
                fatty_alcohols_detected=markers['fatty_hits'],
                fragrance_markers_detected=markers['fragrance_hits'],
                has_historical_annex_refs=has_annex,
                annex_summary=annex_summary,
                historical_snapshot_date='2016-02-15',
                historical_notice=hist_notice,
                has_cscp_reports=has_cscp,
                cscp_notice=cscp_text,
                attribution=_build_attribution(doc),
                profile_compatibility=compat_by_id.get(pid),
            )
        )

    # Function overlaps strictly separated
    verified_sets = [set(item.verified_functions_present) for item in compared_items]
    ml_sets = [set(item.ml_estimated_functions_present) for item in compared_items]
    verified_fn_overlap = sorted(set.intersection(*verified_sets)) if verified_sets else []
    ml_fn_overlap = sorted(set.intersection(*ml_sets)) if ml_sets else []

    profile_summary = (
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

    base_disc = build_disclaimers()
    disclaimers = ComparisonDisclaimers(
        **base_disc.model_dump(),
        inci_order_disclaimer=INCI_ORDER_DISCLAIMER,
    )

    return ProductCompareResponse(
        compared_count=len(compared_items),
        requested_product_ids=payload.product_ids,
        profile_context=profile_summary,
        products=compared_items,
        overlap_summary=ComparisonOverlapSummary(
            shared_all_count=len(shared_all_entries),
            shared_all_ingredients=shared_all_entries,
            shared_partial_count=len(shared_partial_entries),
            shared_partial_ingredients=shared_partial_entries,
            unique_counts_by_product=unique_counts_by_product,
            verified_functions_overlap=verified_fn_overlap,
            ml_estimated_functions_overlap=ml_fn_overlap,
        ),
        disclaimers=disclaimers,
    )
