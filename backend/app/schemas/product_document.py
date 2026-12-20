"""Canonical Pydantic schema for validated Open Beauty Facts skincare products."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProductCategory = Literal[
    'Moisturizer',
    'Face Wash',
    'Sunscreen',
    'Serum',
    'Toner',
    'Exfoliant',
    'Eye Cream',
    'Mask',
    'Other',
]


class ProductAttribution(BaseModel):
    """Provenance and ODbL / DbCL licensing metadata."""

    model_config = ConfigDict(extra='forbid')

    dataset_id: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    license: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    attribution_text: str = Field(min_length=1)
    retrieval_date_utc: str = Field(min_length=1)


class ProcessedProductDocument(BaseModel):
    """Validated MongoDB document contract for the `products` collection."""

    model_config = ConfigDict(extra='forbid')

    product_id: str = Field(min_length=4, max_length=120)
    source_dataset_id: str = Field(min_length=1)
    source_code: str = Field(min_length=1, max_length=80)
    product_name: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=150)
    category: ProductCategory
    raw_categories: list[str] = Field(default_factory=list)
    lang: str | None = None
    raw_ingredients_text: str = Field(min_length=1, max_length=10000)
    parsed_ingredients: list[str] = Field(min_length=3, max_length=150)
    ingredient_positions: list[str] = Field(min_length=3, max_length=200)
    ingredient_count: int = Field(ge=3, le=150)
    has_complete_inci: bool
    data_quality_flags: list[str] = Field(default_factory=list)
    verified_ingredient_count: int = Field(ge=0)
    ml_fallback_count: int = Field(ge=0)
    unknown_ingredient_count: int = Field(ge=0)
    unknown_ratio: float = Field(ge=0.0, le=1.0)
    verified_functions_present: list[str] = Field(default_factory=list)
    top_position_verified_functions: list[str] = Field(default_factory=list)
    ml_estimated_functions_present: list[str] = Field(default_factory=list)
    has_historical_annex_refs: bool
    annex_summary: list[str] = Field(default_factory=list)
    has_cscp_reports: bool
    contains_fragrance_markers: bool
    contains_simple_alcohol: bool
    contains_fatty_alcohol: bool
    attribution: ProductAttribution

    @field_validator('ingredient_count')
    @classmethod
    def check_counts_consistency(cls, value: int, info) -> int:
        parsed = info.data.get('parsed_ingredients')
        if parsed is not None and value != len(parsed):
            raise ValueError('ingredient_count must match len(parsed_ingredients).')
        return value
