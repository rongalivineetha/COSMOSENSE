from datetime import datetime, timezone
import hashlib
import hmac
import secrets
from uuid import uuid4

from fastapi import HTTPException, status
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.database import get_database
from app.schemas.profile import (
    AdditionalPreferences,
    SkinProfileCreate,
    SkinProfileCreatedResponse,
    SkinProfileDeleteResponse,
    SkinProfileResponse,
    SkinProfileUpdate,
)

COLLECTION_NAME = 'skin_profiles'


def hash_access_token(token: str) -> str:
    """Hash a profile access token with SHA-256 before storing or comparing."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def verify_access_token(provided_token: str, stored_hash: str) -> bool:
    """Constant-time verification against the stored SHA-256 token hash."""
    if not provided_token or not stored_hash:
        return False
    return hmac.compare_digest(hash_access_token(provided_token), stored_hash)


def _get_profiles_collection() -> AsyncCollection:
    """Return the skin_profiles collection or raise HTTP 503 if DB is unavailable."""
    db = get_database()
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Database connection is not available.',
        )
    return db[COLLECTION_NAME]


def _require_token_header(profile_token: str | None) -> str:
    """Reject requests lacking X-Profile-Token before querying profile documents."""
    if not profile_token or not profile_token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Profile access token is required in the X-Profile-Token header.',
        )
    return profile_token.strip()


def _verify_ownership(document: dict, profile_token: str) -> None:
    """Verify profile ownership via token hash (extensible to JWT user_id later)."""
    stored_hash = document.get('owner_token_hash', '')
    if not verify_access_token(profile_token, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Not authorized to access this skin profile.',
        )


def _to_response(document: dict) -> SkinProfileResponse:
    """Serialize a MongoDB document safely without internal or secret fields."""
    prefs = document.get('additional_preferences') or {}
    return SkinProfileResponse(
        profile_id=document['profile_id'],
        skin_type=document['skin_type'],
        skin_concerns=document.get('skin_concerns', []),
        allergies=document.get('allergies', []),
        preferred_products=document.get('preferred_products', []),
        additional_preferences=AdditionalPreferences(**prefs),
        created_at=document['created_at'],
        updated_at=document['updated_at'],
    )


async def _find_authorized_document(
    collection: AsyncCollection,
    profile_id: str,
    profile_token: str | None,
) -> dict:
    """Require token, look up profile, and verify ownership safely."""
    token = _require_token_header(profile_token)

    try:
        document = await collection.find_one({'profile_id': profile_id})
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to retrieve skin profile from database.',
        ) from exc

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Skin profile not found.',
        )

    _verify_ownership(document, token)
    return document


async def create_profile(payload: SkinProfileCreate) -> SkinProfileCreatedResponse:
    """Create a new skin profile with a server-generated ID and hashed access token."""
    collection = _get_profiles_collection()
    now = datetime.now(timezone.utc)
    profile_id = str(uuid4())
    raw_token = secrets.token_urlsafe(32)

    document = {
        'profile_id': profile_id,
        'owner_token_hash': hash_access_token(raw_token),
        'user_id': None,  # Reserved for future JWT user authentication
        'skin_type': payload.skin_type,
        'skin_concerns': payload.skin_concerns,
        'allergies': payload.allergies,
        'preferred_products': payload.preferred_products,
        'additional_preferences': payload.additional_preferences.model_dump(),
        'created_at': now,
        'updated_at': now,
    }

    try:
        await collection.insert_one(document)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Profile identifier conflict. Please retry.',
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to save skin profile to database.',
        ) from exc

    base = _to_response(document)
    return SkinProfileCreatedResponse(
        **base.model_dump(),
        access_token=raw_token,
    )


async def get_profile(
    profile_id: str,
    profile_token: str | None,
) -> SkinProfileResponse:
    """Retrieve a skin profile after verifying ownership."""
    collection = _get_profiles_collection()
    document = await _find_authorized_document(collection, profile_id, profile_token)
    return _to_response(document)


async def update_profile(
    profile_id: str,
    payload: SkinProfileUpdate,
    profile_token: str | None,
) -> SkinProfileResponse:
    """Update an existing skin profile after verifying ownership."""
    collection = _get_profiles_collection()
    document = await _find_authorized_document(collection, profile_id, profile_token)

    now = datetime.now(timezone.utc)
    updated_fields = {
        'skin_type': payload.skin_type,
        'skin_concerns': payload.skin_concerns,
        'allergies': payload.allergies,
        'preferred_products': payload.preferred_products,
        'additional_preferences': payload.additional_preferences.model_dump(),
        'updated_at': now,
    }

    try:
        await collection.update_one(
            {'profile_id': profile_id},
            {'$set': updated_fields},
        )
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to update skin profile in database.',
        ) from exc

    document.update(updated_fields)
    return _to_response(document)


async def delete_profile(
    profile_id: str,
    profile_token: str | None,
) -> SkinProfileDeleteResponse:
    """Delete a skin profile after verifying ownership."""
    collection = _get_profiles_collection()
    await _find_authorized_document(collection, profile_id, profile_token)

    try:
        result = await collection.delete_one({'profile_id': profile_id})
        if result.deleted_count > 0:
            db = get_database()
            if db is not None:
                await db['profile_history'].delete_many({'profile_id': profile_id})
    except PyMongoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Unable to delete skin profile from database.',
        ) from exc

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Skin profile not found.',
        )

    return SkinProfileDeleteResponse(
        message='Skin profile deleted successfully.',
        profile_id=profile_id,
    )
