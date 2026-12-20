"""Pydantic request and response schemas for Stage E.1 Product Comparison API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ingredient import ProfileContextSummary
from app.schemas.product_document import ProductAttribution, ProductCategory
from app.schemas.recommendation import RecommendationDisclaimers, RecommendedProductItem


class ProductCompareRequest(BaseModel):
    """Validated payload for POST /api/products/compare (2 to 4 real catalog products)."""

    model_config = ConfigDict(extra='forbid')

    product_ids: list[str] = Field(min_length=2, max_length=4)
    profile_id: str | None = Field(default=None, max_length=100)

    @field_validator('product_ids', mode='before')
    @classmethod
    def validate_product_ids(cls, value: object) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('product_ids must be a list of product ID strings.')

        seen: set[str] = set()
        cleaned: list[str] = []
        for raw in value:
            pid = raw.strip()
            if not pid:
                continue
            if pid not in seen:
                seen.add(pid)
                cleaned.append(pid)

        if len(cleaned) < 2:
            raise ValueError('Provide at least 2 distinct product IDs to compare.')
        if len(cleaned) > 4:
            raise ValueError('A maximum of 4 distinct products can be compared at once.')
        return cleaned

    @field_validator('profile_id', mode='before')
    @classmethod
    def validate_profile_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError('profile_id must be a string.')
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('profile_id cannot be blank when provided.')
        return cleaned


class IngredientPositionInfo(BaseModel):
    """1-based INCI listing position within a single product (order only, not percentage)."""

    product_id: str
    product_name: str
    position: int = Field(ge=1)


class ComparedIngredientEntry(BaseModel):
    """Ingredient comparison record keeping verified DB facts separate from ML estimates."""

    normalized_name: str
    lookup_status: Literal[
        'database_matched_with_functions',
        'database_matched_no_functions',
        'not_in_database',
    ]
    verified_functions: list[str] = Field(default_factory=list)
    ml_estimated_functions: list[str] = Field(default_factory=list)
    ml_estimation_label: str | None = None
    positions_by_product: list[IngredientPositionInfo] = Field(default_factory=list)
    historical_annexes: list[str] = Field(default_factory=list)
    reported_in_cscp: bool = False
    is_fragrance_marker: bool = False
    alcohol_type: Literal['simple_drying_alcohol', 'fatty_alcohol'] | None = None


class ComparedProductItem(BaseModel):
    """Single catalog product column within a side-by-side comparison."""

    product_id: str
    product_name: str
    brand: str
    category: ProductCategory
    lang: str | None = None
    ingredient_count: int
    has_complete_inci: bool
    ingredient_list_ordered: list[str] = Field(default_factory=list)
    unique_ingredients: list[ComparedIngredientEntry] = Field(default_factory=list)
    unknown_ingredients: list[str] = Field(default_factory=list)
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
    simple_alcohols_detected: list[str] = Field(default_factory=list)
    fatty_alcohols_detected: list[str] = Field(default_factory=list)
    fragrance_markers_detected: list[str] = Field(default_factory=list)
    has_historical_annex_refs: bool
    annex_summary: list[str] = Field(default_factory=list)
    historical_snapshot_date: str = '2016-02-15'
    historical_notice: str
    has_cscp_reports: bool
    cscp_notice: str
    attribution: ProductAttribution
    profile_compatibility: RecommendedProductItem | None = None


class ComparisonOverlapSummary(BaseModel):
    """Cross-product INCI overlap and role intersection summary."""

    shared_all_count: int
    shared_all_ingredients: list[ComparedIngredientEntry] = Field(default_factory=list)
    shared_partial_count: int = 0
    shared_partial_ingredients: list[ComparedIngredientEntry] = Field(default_factory=list)
    unique_counts_by_product: dict[str, int] = Field(default_factory=dict)
    verified_functions_overlap: list[str] = Field(default_factory=list)
    ml_estimated_functions_overlap: list[str] = Field(default_factory=list)


class ComparisonDisclaimers(RecommendationDisclaimers):
    """Comparison transparency disclaimers including INCI order clarification."""

    inci_order_disclaimer: str


class ProductCompareResponse(BaseModel):
    """Top-level response for POST /api/products/compare."""

    compared_count: int
    requested_product_ids: list[str]
    profile_context: ProfileContextSummary | None = None
    products: list[ComparedProductItem]
    overlap_summary: ComparisonOverlapSummary
    disclaimers: ComparisonDisclaimers
