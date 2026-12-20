from fastapi import APIRouter, Depends, Header, status

from app.schemas.profile import (
    SkinProfileCreate,
    SkinProfileCreatedResponse,
    SkinProfileDeleteResponse,
    SkinProfileResponse,
    SkinProfileUpdate,
)
from app.services import profile_service
from app.services.rate_limiter import limit_profile_create_requests

router = APIRouter(prefix='/api/profiles', tags=['Skin Profiles'])


@router.post(
    '',
    response_model=SkinProfileCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_profile_create_requests)],
)
async def create_skin_profile(
    payload: SkinProfileCreate,
) -> SkinProfileCreatedResponse:
    """Create a new skin profile and return a one-time profile access token."""
    return await profile_service.create_profile(payload)


@router.get('/{profile_id}', response_model=SkinProfileResponse)
async def get_skin_profile(
    profile_id: str,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> SkinProfileResponse:
    """Retrieve a saved skin profile (requires X-Profile-Token ownership header)."""
    return await profile_service.get_profile(profile_id, x_profile_token)


@router.put('/{profile_id}', response_model=SkinProfileResponse)
async def update_skin_profile(
    profile_id: str,
    payload: SkinProfileUpdate,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> SkinProfileResponse:
    """Update a saved skin profile (requires X-Profile-Token ownership header)."""
    return await profile_service.update_profile(profile_id, payload, x_profile_token)


@router.delete('/{profile_id}', response_model=SkinProfileDeleteResponse)
async def delete_skin_profile(
    profile_id: str,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> SkinProfileDeleteResponse:
    """Delete a saved skin profile (requires X-Profile-Token ownership header)."""
    return await profile_service.delete_profile(profile_id, x_profile_token)
