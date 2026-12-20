from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

SkinType = Literal['oily', 'dry', 'combination', 'normal', 'sensitive']


def _normalize_string_list(
    values: list[str] | None,
    *,
    lowercase: bool = True,
    max_item_length: int = 120,
) -> list[str]:
    """Trim whitespace, drop empty items, and deduplicate case-insensitively."""
    if values is None:
        return []

    seen: set[str] = set()
    cleaned: list[str] = []

    for raw in values:
        item = raw.strip()
        if not item:
            continue
        if len(item) > max_item_length:
            raise ValueError(
                f'List items must be at most {max_item_length} characters.'
            )

        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(key if lowercase else item)

    return cleaned


class AdditionalPreferences(BaseModel):
    """Optional non-clinical formulation preferences provided by the user."""

    model_config = ConfigDict(extra='forbid')

    fragrance_free: bool = False
    alcohol_free: bool = False
    notes: str = Field(default='', max_length=500)

    @field_validator('notes', mode='before')
    @classmethod
    def strip_notes(cls, value: object) -> str:
        if value is None:
            return ''
        if not isinstance(value, str):
            raise ValueError('Preferences notes must be text.')
        return value.strip()


class SkinProfileBase(BaseModel):
    """Shared validated payload for creating or updating a skin profile."""

    model_config = ConfigDict(extra='forbid')

    skin_type: SkinType
    skin_concerns: list[str] = Field(min_length=1, max_length=30)
    allergies: list[str] = Field(default_factory=list, max_length=50)
    preferred_products: list[str] = Field(default_factory=list, max_length=50)
    additional_preferences: AdditionalPreferences = Field(
        default_factory=AdditionalPreferences
    )

    @field_validator('skin_type', mode='before')
    @classmethod
    def normalize_skin_type(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError('Skin type must be a string.')
        return value.strip().lower()

    @field_validator('skin_concerns', mode='before')
    @classmethod
    def normalize_concerns(cls, value: object) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('Skin concerns must be a list of text values.')
        cleaned = _normalize_string_list(value, lowercase=True)
        if not cleaned:
            raise ValueError('Provide at least one skin concern.')
        return cleaned

    @field_validator('allergies', mode='before')
    @classmethod
    def normalize_allergies(cls, value: object) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('Allergies must be a list of text values.')
        return _normalize_string_list(value, lowercase=True)

    @field_validator('preferred_products', mode='before')
    @classmethod
    def normalize_preferred_products(cls, value: object) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('Preferred products must be a list of text values.')
        return _normalize_string_list(value, lowercase=False)


class SkinProfileCreate(SkinProfileBase):
    """Payload for creating a new skin profile."""


class SkinProfileUpdate(SkinProfileBase):
    """Payload for updating an existing skin profile."""


class SkinProfileResponse(BaseModel):
    """Public representation of a stored skin profile (excludes token hashes)."""

    profile_id: str
    skin_type: SkinType
    skin_concerns: list[str]
    allergies: list[str]
    preferred_products: list[str]
    additional_preferences: AdditionalPreferences
    created_at: datetime
    updated_at: datetime


class SkinProfileCreatedResponse(SkinProfileResponse):
    """Returned once on creation so the client can store its access token."""

    access_token: str
    token_type: str = 'X-Profile-Token'


class SkinProfileDeleteResponse(BaseModel):
    """Confirmation payload after deleting a skin profile."""

    message: str
    profile_id: str
