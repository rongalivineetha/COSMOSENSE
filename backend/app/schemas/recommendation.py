"""Pydantic request and response schemas for Stage C Product Recommendation & Catalog APIs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ingredient import (
    IngredientAnalyzeResponse,
    ProfileContextSummary,
)
from app.schemas.product_document import ProductAttribution, ProductCategory

CompatibilityTier = Literal[
    'aligned_with_profile',
    'use_with_caution',
    'not_recommended',
    'insufficient_data',
]

_CANONICAL_CATEGORIES: dict[str, str] = {
    'moisturizer': 'Moisturizer',
    'face wash': 'Face Wash',
    'sunscreen': 'Sunscreen',
    'serum': 'Serum',
    'toner': 'Toner',
    'exfoliant': 'Exfoliant',
    'eye cream': 'Eye Cream',
    'mask': 'Mask',
    'other': 'Other',
}


def normalize_product_category(value: object) -> str | None:
    """Normalize optional product category input case-insensitively to ProductCategory."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('category must be a string.')
    cleaned = ' '.join(value.strip().split())
    if not cleaned:
        return None
    canonical = _CANONICAL_CATEGORIES.get(cleaned.lower())
    if canonical is None:
        allowed = ', '.join(_CANONICAL_CATEGORIES.values())
        raise ValueError(f'Unsupported product category "{cleaned}". Allowed values: {allowed}.')
    return canonical


class RecommendationRequest(BaseModel):
    """Validated payload for POST /api/recommendations."""

    model_config = ConfigDict(extra='forbid')

    profile_id: str = Field(min_length=1, max_length=100)
    category: ProductCategory | None = None
    search_query: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=10, ge=1, le=20)
    include_caution: bool = True
    include_not_recommended: bool = False

    @field_validator('profile_id', mode='before')
    @classmethod
    def validate_profile_id(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError('profile_id is required and cannot be blank.')
        return value.strip()

    @field_validator('category', mode='before')
    @classmethod
    def validate_category(cls, value: object) -> str | None:
        return normalize_product_category(value)

    @field_validator('search_query', mode='before')
    @classmethod
    def strip_search_query(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError('search_query must be a string.')
        cleaned = ' '.join(value.strip().split())
        return cleaned or None


class ScoreBreakdownItem(BaseModel):
    """Single interpretable line item contributing to a product compatibility score."""

    component: str
    points: float
    source_basis: Literal[
        'baseline',
        'verified_database',
        'ml_estimated',
        'rule_based_profile',
        'data_quality',
        'regulatory_notice',
    ]
    note: str


class RecommendationScoreBreakdown(BaseModel):
    """Transparent component breakdown for rule-based product compatibility."""

    base_score: float
    skin_type_points: float
    skin_concern_points: float
    preference_points: float
    verification_quality_points: float
    ml_estimated_bonus_points: float
    regulatory_notice_points: float
    allergy_override_applied: bool = False
    tier_cap_applied: str | None = None
    raw_score: float
    final_score: float = Field(ge=0.0, le=100.0)
    components: list[ScoreBreakdownItem] = Field(default_factory=list)


class DataQualityIndicators(BaseModel):
    """Ingredient verification coverage and Open Beauty Facts quality flags."""

    ingredient_count: int
    has_complete_inci: bool
    verified_ingredient_count: int
    ml_fallback_count: int
    unknown_ingredient_count: int
    unknown_ratio: float
    data_quality_flags: list[str] = Field(default_factory=list)
    unknown_cap_applied: bool = False
    insufficient_data_applied: bool = False
    note: str


class RegulatoryAndHazardSummary(BaseModel):
    """Historical CosIng Annex and CSCP informational status for a product."""

    has_historical_annex_refs: bool
    annex_summary: list[str] = Field(default_factory=list)
    historical_snapshot_date: str = '2016-02-15'
    historical_notice: str
    has_cscp_reports: bool
    cscp_notice: str


class RecommendedProductItem(BaseModel):
    """Ranked cosmetic product recommendation with full rule-based explanations."""

    rank: int
    product_id: str
    product_name: str
    brand: str
    category: ProductCategory
    compatibility_tier: CompatibilityTier
    compatibility_score: float = Field(ge=0.0, le=100.0)
    score_breakdown: RecommendationScoreBreakdown
    positive_reasons: list[str] = Field(default_factory=list)
    caution_reasons: list[str] = Field(default_factory=list)
    allergy_alerts: list[str] = Field(default_factory=list)
    verified_ingredient_count: int
    ml_estimated_ingredient_count: int
    unknown_ingredient_count: int
    verified_functions_present: list[str] = Field(default_factory=list)
    ml_estimated_functions_present: list[str] = Field(default_factory=list)
    ml_estimation_label: str
    contains_fragrance_markers: bool
    contains_simple_alcohol: bool
    contains_fatty_alcohol: bool
    fatty_alcohol_note: str | None = None
    data_quality: DataQualityIndicators
    regulatory_notices: RegulatoryAndHazardSummary
    attribution: ProductAttribution


class RecommendationDisclaimers(BaseModel):
    """Global transparency, dataset limitation, and non-medical notices."""

    cosing_historical_notice: str
    cscp_notice: str
    ml_prediction_notice: str
    medical_disclaimer: str
    recommendation_scope_notice: str


class RecommendationResponse(BaseModel):
    """Top-level response for POST /api/recommendations."""

    profile_context: ProfileContextSummary
    total_products_evaluated: int
    matching_candidates_count: int
    tier_counts: dict[CompatibilityTier, int]
    recommendations: list[RecommendedProductItem]
    disclaimers: RecommendationDisclaimers


class PublicProductSummary(BaseModel):
    """Public non-personalized product record returned by GET /api/products/search."""

    product_id: str
    product_name: str
    brand: str
    category: ProductCategory
    lang: str | None = None
    ingredient_count: int
    has_complete_inci: bool
    verified_ingredient_count: int
    ml_fallback_count: int
    unknown_ingredient_count: int
    unknown_ratio: float
    data_quality_flags: list[str] = Field(default_factory=list)
    verified_functions_present: list[str] = Field(default_factory=list)
    ml_estimated_functions_present: list[str] = Field(default_factory=list)
    ml_estimation_label: str
    contains_fragrance_markers: bool
    contains_simple_alcohol: bool
    contains_fatty_alcohol: bool
    has_historical_annex_refs: bool
    annex_summary: list[str] = Field(default_factory=list)
    has_cscp_reports: bool
    attribution: ProductAttribution


class ProductSearchResponse(BaseModel):
    """Public response payload for GET /api/products/search (no personalized scoring)."""

    query: str | None = None
    brand: str | None = None
    category: ProductCategory | None = None
    total_matching: int
    count: int
    results: list[PublicProductSummary]
    disclaimers: RecommendationDisclaimers


class ProductAnalysisResponse(BaseModel):
    """Detailed ingredient-level product analysis with optional authorized profile compatibility."""

    product: PublicProductSummary
    raw_ingredients_text: str
    ingredient_analysis: IngredientAnalyzeResponse
    compatibility_assessment: RecommendedProductItem | None = None
