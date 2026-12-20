"""Pydantic request and response schemas for Stage E.2 Recommendation & Analysis History."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.product_document import ProductCategory
from app.schemas.recommendation import CompatibilityTier

HistoryEntryType = Literal[
    'ingredient_analysis',
    'recommendation',
    'product_comparison',
]


class VerifiedIngredientSnapshot(BaseModel):
    """Verified CosIng ingredient snapshot entry (kept distinct from ML predictions)."""

    model_config = ConfigDict(extra='forbid')

    normalized_name: str = Field(min_length=1, max_length=150)
    functions: list[str] = Field(default_factory=list, max_length=25)
    historical_annexes: list[str] = Field(default_factory=list, max_length=10)
    reported_in_cscp: bool = False


class MlEstimatedIngredientSnapshot(BaseModel):
    """Uncalibrated ML pattern prediction snapshot entry (not verified DB facts)."""

    model_config = ConfigDict(extra='forbid')

    normalized_name: str = Field(min_length=1, max_length=150)
    triggered_reason: Literal[
        'not_found_in_database',
        'database_record_missing_functions',
    ]
    predicted_functions: list[str] = Field(default_factory=list, max_length=25)


class ProfileAlertSnapshot(BaseModel):
    """Sanitized rule-based alert summary (without exposing access tokens)."""

    model_config = ConfigDict(extra='forbid')

    ingredient: str = Field(min_length=1, max_length=150)
    position: int = Field(ge=1, le=200)
    category: str = Field(min_length=1, max_length=60)
    severity: Literal['alert', 'caution', 'info']
    title: str = Field(min_length=1, max_length=200)


class IngredientAnalysisHistorySummary(BaseModel):
    """Bounded summary payload for a saved ingredient analysis run."""

    model_config = ConfigDict(extra='forbid')

    product_name: str | None = Field(default=None, max_length=150)
    category: str | None = Field(default=None, max_length=80)
    total_submitted: int = Field(ge=1, le=200)
    unique_ingredients: int = Field(ge=1, le=200)
    database_matched: int = Field(ge=0, le=200)
    database_with_verified_functions: int = Field(ge=0, le=200)
    ml_fallback_used: int = Field(ge=0, le=200)
    unknown_ingredients_count: int = Field(ge=0, le=200)
    historical_annex_matches: int = Field(ge=0, le=200)
    cscp_reported_matches: int = Field(ge=0, le=200)
    profile_alert_count: int = Field(ge=0, le=200)
    allergy_alert_count: int = Field(ge=0, le=200)
    ingredient_preview: list[str] = Field(default_factory=list, max_length=25)
    unknown_ingredients: list[str] = Field(default_factory=list, max_length=25)
    verified_ingredients: list[VerifiedIngredientSnapshot] = Field(
        default_factory=list,
        max_length=25,
    )
    ml_estimated_ingredients: list[MlEstimatedIngredientSnapshot] = Field(
        default_factory=list,
        max_length=25,
    )
    profile_alerts: list[ProfileAlertSnapshot] = Field(
        default_factory=list,
        max_length=20,
    )


class RecommendedProductSnapshot(BaseModel):
    """Compact ranked recommendation item stored in history."""

    model_config = ConfigDict(extra='forbid')

    rank: int = Field(ge=1, le=20)
    product_id: str = Field(min_length=1, max_length=120)
    product_name: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=150)
    category: ProductCategory
    compatibility_tier: CompatibilityTier
    compatibility_score: float = Field(ge=0.0, le=100.0)
    verified_ingredient_count: int = Field(ge=0)
    ml_estimated_ingredient_count: int = Field(ge=0)
    unknown_ingredient_count: int = Field(ge=0)
    unknown_ratio: float = Field(ge=0.0, le=1.0)
    verified_functions_sample: list[str] = Field(default_factory=list, max_length=12)
    ml_estimated_functions_sample: list[str] = Field(default_factory=list, max_length=12)
    positive_reasons: list[str] = Field(default_factory=list, max_length=6)
    caution_reasons: list[str] = Field(default_factory=list, max_length=6)
    allergy_alerts: list[str] = Field(default_factory=list, max_length=6)
    has_historical_annex_refs: bool = False
    annex_summary: list[str] = Field(default_factory=list, max_length=10)
    has_cscp_reports: bool = False


class RecommendationHistorySummary(BaseModel):
    """Bounded summary payload for a saved personalized recommendation run."""

    model_config = ConfigDict(extra='forbid')

    category_filter: ProductCategory | None = None
    search_query: str | None = Field(default=None, max_length=120)
    limit: int = Field(ge=1, le=20)
    include_caution: bool = True
    include_not_recommended: bool = False
    total_products_evaluated: int = Field(ge=0)
    matching_candidates_count: int = Field(ge=0)
    tier_counts: dict[CompatibilityTier, int]
    top_products: list[RecommendedProductSnapshot] = Field(
        default_factory=list,
        max_length=10,
    )


class ComparedProductSnapshot(BaseModel):
    """Compact side-by-side product summary saved in comparison history."""

    model_config = ConfigDict(extra='forbid')

    product_id: str = Field(min_length=1, max_length=120)
    product_name: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=150)
    category: ProductCategory
    ingredient_count: int = Field(ge=1, le=200)
    verified_ingredient_count: int = Field(ge=0)
    ml_fallback_count: int = Field(ge=0)
    unknown_ingredient_count: int = Field(ge=0)
    unknown_ratio: float = Field(ge=0.0, le=1.0)
    contains_fragrance_markers: bool = False
    contains_simple_alcohol: bool = False
    contains_fatty_alcohol: bool = False
    has_historical_annex_refs: bool = False
    annex_summary: list[str] = Field(default_factory=list, max_length=10)
    has_cscp_reports: bool = False
    verified_functions_present: list[str] = Field(default_factory=list, max_length=15)
    ml_estimated_functions_present: list[str] = Field(default_factory=list, max_length=15)
    compatibility_tier: CompatibilityTier | None = None
    compatibility_score: float | None = Field(default=None, ge=0.0, le=100.0)


class ComparisonHistorySummary(BaseModel):
    """Bounded summary payload for a saved authorized product comparison."""

    model_config = ConfigDict(extra='forbid')

    compared_count: int = Field(ge=2, le=4)
    product_ids: list[str] = Field(min_length=2, max_length=4)
    shared_all_count: int = Field(ge=0)
    shared_partial_count: int = Field(default=0, ge=0)
    shared_ingredient_names: list[str] = Field(default_factory=list, max_length=30)
    products: list[ComparedProductSnapshot] = Field(min_length=2, max_length=4)


class HistoryProvenance(BaseModel):
    """Source datasets, snapshot date, and ML model identity for historical context."""

    cosing_snapshot_date: str = '2016-02-15'
    cosing_historical_notice: str
    cscp_notice: str
    ml_model_name: str
    ml_model_version: str
    ml_prediction_notice: str
    medical_disclaimer: str


class HistoryCreateRequest(BaseModel):
    """Strictly validated request to persist a completed profile history snapshot."""

    model_config = ConfigDict(extra='forbid')

    profile_id: str = Field(min_length=1, max_length=100)
    entry_type: HistoryEntryType
    title: str = Field(min_length=1, max_length=180)
    ingredient_analysis: IngredientAnalysisHistorySummary | None = None
    recommendation: RecommendationHistorySummary | None = None
    product_comparison: ComparisonHistorySummary | None = None

    @field_validator('profile_id', 'title', mode='before')
    @classmethod
    def validate_required_text(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError('Field is required and cannot be blank.')
        return ' '.join(value.strip().split())

    @model_validator(mode='after')
    def require_matching_typed_payload(self) -> 'HistoryCreateRequest':
        mapping: dict[HistoryEntryType, Any] = {
            'ingredient_analysis': self.ingredient_analysis,
            'recommendation': self.recommendation,
            'product_comparison': self.product_comparison,
        }
        expected = mapping.get(self.entry_type)
        if expected is None:
            raise ValueError(
                f'{self.entry_type} payload block is required for entry_type="{self.entry_type}".'
            )
        for key, val in mapping.items():
            if key != self.entry_type and val is not None:
                raise ValueError(
                    f'Unexpected payload "{key}" for entry_type="{self.entry_type}".'
                )
        return self


class HistoryEntryResponse(BaseModel):
    """Safe serialized history record returned to the owning profile (excludes secrets & _id)."""

    history_id: str
    profile_id: str
    entry_type: HistoryEntryType
    title: str
    summary_text: str
    created_at: datetime
    expires_at: datetime
    retention_days: int
    ingredient_analysis: IngredientAnalysisHistorySummary | None = None
    recommendation: RecommendationHistorySummary | None = None
    product_comparison: ComparisonHistorySummary | None = None
    provenance: HistoryProvenance


class HistoryListItem(BaseModel):
    """Compact summary item returned in GET /api/history listing."""

    history_id: str
    profile_id: str
    entry_type: HistoryEntryType
    title: str
    summary_text: str
    created_at: datetime
    expires_at: datetime
    provenance: HistoryProvenance


class HistoryListResponse(BaseModel):
    """Paginated profile history listing response."""

    profile_id: str
    total_count: int
    count: int
    limit: int
    offset: int
    max_records_per_profile: int
    retention_days: int
    items: list[HistoryListItem]


class HistoryDeleteResponse(BaseModel):
    """Confirmation payload after deleting a single or all profile history entries."""

    message: str
    profile_id: str
    history_id: str | None = None
    deleted_count: int = Field(ge=0)
