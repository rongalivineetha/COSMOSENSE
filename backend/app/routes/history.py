"""API routes for authenticated COSMOSENSE Recommendation & Analysis History."""

from __future__ import annotations

from fastapi import APIRouter, Header, Query, status

from app.schemas.history import (
    HistoryCreateRequest,
    HistoryDeleteResponse,
    HistoryEntryResponse,
    HistoryEntryType,
    HistoryListResponse,
)
from app.services import history_service

router = APIRouter(prefix='/api/history', tags=['Profile History'])


@router.get('', response_model=HistoryListResponse)
async def list_history_endpoint(
    profile_id: str = Query(min_length=1, max_length=100, description='Authenticated profile ID'),
    entry_type: HistoryEntryType | None = Query(default=None, description='Optional filter by operation type'),
    limit: int = Query(default=20, ge=1, le=50, description='Maximum records per page'),
    offset: int = Query(default=0, ge=0, le=50, description='Pagination offset'),
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> HistoryListResponse:
    """Retrieve paginated history owned by the authenticated Skin Profile (newest first)."""
    return await history_service.list_history_entries(
        profile_id=profile_id,
        x_profile_token=x_profile_token,
        entry_type=entry_type,
        limit=limit,
        offset=offset,
    )


@router.get('/{history_id}', response_model=HistoryEntryResponse)
async def get_history_entry_endpoint(
    history_id: str,
    profile_id: str = Query(min_length=1, max_length=100, description='Authenticated profile ID'),
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> HistoryEntryResponse:
    """Retrieve one full historical snapshot owned by the authenticated Skin Profile."""
    return await history_service.get_history_entry(
        history_id=history_id,
        profile_id=profile_id,
        x_profile_token=x_profile_token,
    )


@router.post(
    '',
    response_model=HistoryEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_history_entry_endpoint(
    payload: HistoryCreateRequest,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> HistoryEntryResponse:
    """Persist a completed operation snapshot under strict profile ownership and 50-record cap."""
    return await history_service.create_history_entry(
        payload=payload,
        x_profile_token=x_profile_token,
    )


@router.delete('/{history_id}', response_model=HistoryDeleteResponse)
async def delete_history_entry_endpoint(
    history_id: str,
    profile_id: str = Query(min_length=1, max_length=100, description='Authenticated profile ID'),
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> HistoryDeleteResponse:
    """Delete a single historical snapshot owned strictly by the authenticated Skin Profile."""
    return await history_service.delete_history_entry(
        history_id=history_id,
        profile_id=profile_id,
        x_profile_token=x_profile_token,
    )


@router.delete('', response_model=HistoryDeleteResponse)
async def clear_history_endpoint(
    profile_id: str = Query(min_length=1, max_length=100, description='Authenticated profile ID'),
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> HistoryDeleteResponse:
    """Delete all historical snapshots owned strictly by the authenticated Skin Profile."""
    return await history_service.clear_profile_history(
        profile_id=profile_id,
        x_profile_token=x_profile_token,
    )
