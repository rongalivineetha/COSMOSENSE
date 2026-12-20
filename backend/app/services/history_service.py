"""
COSMOSENSE Week 4 - Stage E.2:
Profile History service (`profile_history` collection).

Enforces strict `profile_id` + `X-Profile-Token` ownership verification,
bounded 50-record cap per profile, 90-day TTL expiration metadata,
verified-vs-ML/historical-date provenance, and zero secret storage.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.database import get_database
from app.schemas.history import (
    ComparisonHistorySummary,
    HistoryCreateRequest,
    HistoryDeleteResponse,
    HistoryEntryResponse,
    HistoryEntryType,
    HistoryListItem,
    HistoryListResponse,
    HistoryProvenance,
    IngredientAnalysisHistorySummary,
    RecommendationHistorySummary,
)
from app.schemas.profile import SkinProfileResponse
from app.services import profile_service
from app.services.ingredient_intelligence_service import (
    CSCP_ABSENCE_DISCLAIMER,
    HISTORICAL_COSING_NOTICE,
    MEDICAL_DISCLAIMER,
    ML_EVALUATION_LIMITATION,
    ML_SCORE_EXPLANATION,
    get_model_identity,
)

HISTORY_COLLECTION = 'profile_history'
MAX_HISTORY_RECORDS_PER_PROFILE = 50
RETENTION_DAYS = 90


def _get_history_collection() -> AsyncCollection:
    """Return MongoDB `profile_history` collection or raise HTTP 503 if unavailable."""
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Database connection is not available.',
        )
    return db[HISTORY_COLLECTION]


def _build_provenance() -> dict[str, str]:
    model_name, model_version = get_model_identity()
    return HistoryProvenance(
        cosing_snapshot_date='2016-02-15',
        cosing_historical_notice=HISTORICAL_COSING_NOTICE,
        cscp_notice=CSCP_ABSENCE_DISCLAIMER,
        ml_model_name=model_name,
        ml_model_version=model_version,
        ml_prediction_notice=f'{ML_SCORE_EXPLANATION} {ML_EVALUATION_LIMITATION}',
        medical_disclaimer=MEDICAL_DISCLAIMER,
    ).model_dump()


def _build_summary_text(payload: HistoryCreateRequest) -> str:
    if payload.entry_type == 'ingredient_analysis' and payload.ingredient_analysis is not None:
        s = payload.ingredient_analysis
        return (
            f'{s.total_submitted} ingredient(s) checked: {s.database_with_verified_functions} '
            f'CosIng verified, {s.ml_fallback_used} ML fallback, {s.unknown_ingredients_count} unknown, '
            f'{s.profile_alert_count} profile alert(s).'
        )
    if payload.entry_type == 'recommendation' and payload.recommendation is not None:
        r = payload.recommendation
        cat = r.category_filter or 'All Categories'
        aligned = r.tier_counts.get('aligned_with_profile', 0)
        return (
            f'{r.total_products_evaluated} product(s) evaluated ({cat}): '
            f'{aligned} aligned with profile, top {len(r.top_products)} saved.'
        )
    if payload.entry_type == 'product_comparison' and payload.product_comparison is not None:
        c = payload.product_comparison
        return (
            f'Compared {c.compared_count} products: {c.shared_all_count} shared '
            f'ingredient(s) across all items.'
        )
    return 'Saved formulation snapshot.'


def _require_non_blank_profile_id(profile_id: str) -> str:
    cleaned = profile_id.strip() if isinstance(profile_id, str) else ''
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='profile_id is required and cannot be blank.',
        )
    return cleaned


async def _verify_profile_owner(
    profile_id: str,
    x_profile_token: str | None,
    get_profile_fn: Any = None,
) -> SkinProfileResponse:
    clean_id = _require_non_blank_profile_id(profile_id)
    fetch_profile = get_profile_fn or profile_service.get_profile
    return await fetch_profile(clean_id, x_profile_token)


async def _enforce_profile_cap(
    collection: AsyncCollection,
    profile_id: str,
    max_records: int = MAX_HISTORY_RECORDS_PER_PROFILE,
) -> int:
    """
    Keep at most `max_records` newest records per profile using descending skip eviction
    so concurrent inserts do not leave surplus old snapshots behind.
    """
    overflow_cursor = (
        collection.find({'profile_id': profile_id}, {'_id': 0, 'history_id': 1})
        .sort([('created_at', -1), ('_id', -1)])
        .skip(max_records)
    )
    overflow_ids = [
        str(doc['history_id'])
        async for doc in overflow_cursor
        if doc.get('history_id')
    ]
    if not overflow_ids:
        return 0
    result = await collection.delete_many(
        {
            'profile_id': profile_id,
            'history_id': {'$in': overflow_ids},
        }
    )
    return int(result.deleted_count)


def _to_entry_response(doc: dict[str, Any]) -> HistoryEntryResponse:
    ing_block = doc.get('ingredient_analysis')
    rec_block = doc.get('recommendation')
    cmp_block = doc.get('product_comparison')
    prov_block = doc.get('provenance') or _build_provenance()

    return HistoryEntryResponse(
        history_id=str(doc['history_id']),
        profile_id=str(doc['profile_id']),
        entry_type=doc['entry_type'],
        title=str(doc['title']),
        summary_text=str(doc.get('summary_text') or ''),
        created_at=doc['created_at'],
        expires_at=doc['expires_at'],
        retention_days=RETENTION_DAYS,
        ingredient_analysis=(
            IngredientAnalysisHistorySummary.model_validate(ing_block)
            if ing_block is not None
            else None
        ),
        recommendation=(
            RecommendationHistorySummary.model_validate(rec_block)
            if rec_block is not None
            else None
        ),
        product_comparison=(
            ComparisonHistorySummary.model_validate(cmp_block)
            if cmp_block is not None
            else None
        ),
        provenance=HistoryProvenance.model_validate(prov_block),
    )


def _to_list_item(doc: dict[str, Any]) -> HistoryListItem:
    prov_block = doc.get('provenance') or _build_provenance()
    return HistoryListItem(
        history_id=str(doc['history_id']),
        profile_id=str(doc['profile_id']),
        entry_type=doc['entry_type'],
        title=str(doc['title']),
        summary_text=str(doc.get('summary_text') or ''),
        created_at=doc['created_at'],
        expires_at=doc['expires_at'],
        provenance=HistoryProvenance.model_validate(prov_block),
    )


async def create_history_entry(
    payload: HistoryCreateRequest,
    x_profile_token: str | None,
    *,
    history_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
    max_records_per_profile: int = MAX_HISTORY_RECORDS_PER_PROFILE,
) -> HistoryEntryResponse:
    """Authenticate profile ownership and persist a strictly validated snapshot."""
    verified_profile = await _verify_profile_owner(
        payload.profile_id,
        x_profile_token,
        get_profile_fn=get_profile_fn,
    )
    collection = (
        history_collection
        if history_collection is not None
        else _get_history_collection()
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=RETENTION_DAYS)
    history_id = f'hist_{uuid4().hex}'
    provenance = _build_provenance()
    summary_text = _build_summary_text(payload)

    document: dict[str, Any] = {
        'history_id': history_id,
        'profile_id': verified_profile.profile_id,
        'entry_type': payload.entry_type,
        'title': payload.title,
        'summary_text': summary_text,
        'created_at': now,
        'expires_at': expires_at,
        'ingredient_analysis': (
            payload.ingredient_analysis.model_dump()
            if payload.ingredient_analysis is not None
            else None
        ),
        'recommendation': (
            payload.recommendation.model_dump()
            if payload.recommendation is not None
            else None
        ),
        'product_comparison': (
            payload.product_comparison.model_dump()
            if payload.product_comparison is not None
            else None
        ),
        'provenance': provenance,
    }

    try:
        await collection.insert_one(document)
        await _enforce_profile_cap(
            collection,
            verified_profile.profile_id,
            max_records=max_records_per_profile,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='History identifier conflict. Please retry.',
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to save profile history snapshot to database.',
        ) from exc

    return _to_entry_response(document)


async def list_history_entries(
    profile_id: str,
    x_profile_token: str | None,
    *,
    entry_type: HistoryEntryType | None = None,
    limit: int = 20,
    offset: int = 0,
    history_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
) -> HistoryListResponse:
    """List paginated history records owned by the authenticated profile, newest first."""
    verified_profile = await _verify_profile_owner(
        profile_id,
        x_profile_token,
        get_profile_fn=get_profile_fn,
    )
    collection = (
        history_collection
        if history_collection is not None
        else _get_history_collection()
    )

    mongo_filter: dict[str, Any] = {'profile_id': verified_profile.profile_id}
    if entry_type is not None:
        mongo_filter['entry_type'] = entry_type

    projection: dict[str, int] = {
        '_id': 0,
        'history_id': 1,
        'profile_id': 1,
        'entry_type': 1,
        'title': 1,
        'summary_text': 1,
        'created_at': 1,
        'expires_at': 1,
        'provenance': 1,
    }

    try:
        total_count = await collection.count_documents(mongo_filter)
        cursor = (
            collection.find(mongo_filter, projection)
            .sort([('created_at', -1), ('_id', -1)])
            .skip(offset)
            .limit(limit)
        )
        docs = [doc async for doc in cursor]
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve profile history from database.',
        ) from exc

    items = [_to_list_item(doc) for doc in docs]
    return HistoryListResponse(
        profile_id=verified_profile.profile_id,
        total_count=int(total_count),
        count=len(items),
        limit=limit,
        offset=offset,
        max_records_per_profile=MAX_HISTORY_RECORDS_PER_PROFILE,
        retention_days=RETENTION_DAYS,
        items=items,
    )


async def get_history_entry(
    history_id: str,
    profile_id: str,
    x_profile_token: str | None,
    *,
    history_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
) -> HistoryEntryResponse:
    """Fetch a single history entry owned strictly by the verified profile."""
    verified_profile = await _verify_profile_owner(
        profile_id,
        x_profile_token,
        get_profile_fn=get_profile_fn,
    )
    collection = (
        history_collection
        if history_collection is not None
        else _get_history_collection()
    )

    try:
        doc = await collection.find_one(
            {
                'history_id': history_id.strip(),
                'profile_id': verified_profile.profile_id,
            },
            {'_id': 0},
        )
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve history entry from database.',
        ) from exc

    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='History record not found for this profile.',
        )

    return _to_entry_response(doc)


async def delete_history_entry(
    history_id: str,
    profile_id: str,
    x_profile_token: str | None,
    *,
    history_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
) -> HistoryDeleteResponse:
    """Delete one history record strictly belonging to the verified profile."""
    verified_profile = await _verify_profile_owner(
        profile_id,
        x_profile_token,
        get_profile_fn=get_profile_fn,
    )
    collection = (
        history_collection
        if history_collection is not None
        else _get_history_collection()
    )

    clean_hid = history_id.strip()
    try:
        result = await collection.delete_one(
            {
                'history_id': clean_hid,
                'profile_id': verified_profile.profile_id,
            }
        )
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to delete history entry from database.',
        ) from exc

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='History record not found for this profile.',
        )

    return HistoryDeleteResponse(
        message='History record deleted successfully.',
        profile_id=verified_profile.profile_id,
        history_id=clean_hid,
        deleted_count=int(result.deleted_count),
    )


async def clear_profile_history(
    profile_id: str,
    x_profile_token: str | None,
    *,
    history_collection: AsyncCollection | None = None,
    get_profile_fn: Any = None,
) -> HistoryDeleteResponse:
    """Delete all history records belonging strictly to the verified profile."""
    verified_profile = await _verify_profile_owner(
        profile_id,
        x_profile_token,
        get_profile_fn=get_profile_fn,
    )
    collection = (
        history_collection
        if history_collection is not None
        else _get_history_collection()
    )

    try:
        result = await collection.delete_many(
            {'profile_id': verified_profile.profile_id}
        )
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to clear profile history from database.',
        ) from exc

    return HistoryDeleteResponse(
        message='Profile history cleared successfully.',
        profile_id=verified_profile.profile_id,
        history_id=None,
        deleted_count=int(result.deleted_count),
    )


async def cascade_delete_history_for_profile(profile_id: str) -> int:
    """Internal cleanup hook invoked after authorized profile deletion."""
    db = get_database()
    if db is None:
        return 0
    result = await db[HISTORY_COLLECTION].delete_many({'profile_id': profile_id})
    return int(result.deleted_count)
