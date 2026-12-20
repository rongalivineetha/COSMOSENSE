"""Pydantic request and response schemas for the Phase 2.4 Ingredient Intelligence API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class IngredientAnalyzeRequest(BaseModel):
    """Validated payload for analyzing a cosmetic ingredient list."""

    model_config = ConfigDict(extra='forbid')

    product_name: str | None = Field(default=None, max_length=150)
    category: str | None = Field(default=None, max_length=80)
    ingredients_text: str | None = Field(default=None, max_length=20000)
    ingredients: list[str] | None = Field(default=None, max_length=200)
    profile_id: str | None = Field(default=None, max_length=100)

    @field_validator('product_name', 'category', mode='before')
    @classmethod
    def strip_optional_text(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError('Field must be a text string.')
        cleaned = value.strip()
        return cleaned or None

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

    @field_validator('ingredients', mode='before')
    @classmethod
    def validate_ingredients_list(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError('ingredients must be a list of text strings.')
        return value

    @model_validator(mode='after')
    def require_some_ingredient_input(self) -> 'IngredientAnalyzeRequest':
        has_text = bool(self.ingredients_text and self.ingredients_text.strip())
        has_list = bool(self.ingredients and any(item.strip() for item in self.ingredients))
        if not has_text and not has_list:
            raise ValueError(
                'Provide at least one cosmetic ingredient in ingredients_text or ingredients.'
            )
        return self


class ProductInfo(BaseModel):
    """Normalized product metadata echoed in analysis results."""

    product_name: str | None = None
    category: str | None = None


class VerifiedFunctionInfo(BaseModel):
    """Functions retrieved strictly from MongoDB CosIng records."""

    source: Literal['database_verified'] = 'database_verified'
    functions: list[str]
    sources: list[str]
    snapshot_date: str | None = None
    note: str


class MlFeatureContribution(BaseModel):
    """Positive TF-IDF n-gram contribution for a predicted label."""

    feature: str
    contribution: float


class MlPredictedFunctionDetail(BaseModel):
    """Single ML-estimated function with uncalibrated decision score and explanation."""

    function: str
    decision_score: float
    threshold: float
    above_threshold: bool
    score_interpretation: str
    top_contributing_features: list[MlFeatureContribution] = Field(default_factory=list)


class MlBelowThresholdCandidate(BaseModel):
    """Runner-up label scored below its validation-tuned decision threshold."""

    function: str
    decision_score: float
    threshold: float


class MlPredictionInfo(BaseModel):
    """Fallback ML prediction payload kept strictly separate from database facts."""

    prediction_source: Literal['estimated_ml_prediction'] = 'estimated_ml_prediction'
    model_name: str
    model_version: str
    triggered_reason: Literal['not_found_in_database', 'database_record_missing_functions']
    predicted_functions: list[str]
    function_details: list[MlPredictedFunctionDetail] = Field(default_factory=list)
    below_threshold_candidates: list[MlBelowThresholdCandidate] = Field(default_factory=list)
    score_explanation: str
    model_limitations: str
    disclaimer: str


class HistoricalRegulatoryRefItem(BaseModel):
    """Single historical EU CosIng Annex entry."""

    annex: str
    annex_description: str | None = None
    reference_number: str | None = None
    chemical_name: str | None = None
    glossary_name: str | None = None
    max_concentration: str | None = None
    conditions_and_warnings: str | None = None
    product_type_body_parts: str | None = None
    regulation: str | None = None
    cmr: str | None = None
    is_historical_snapshot: bool = True
    snapshot_date: str | None = None


class HistoricalRegulatorySection(BaseModel):
    """Historical CosIng regulatory container with mandatory snapshot notice."""

    snapshot_date: str = '2016-02-15'
    notice: str
    restrictions: list[str] = Field(default_factory=list)
    annex_references: list[HistoricalRegulatoryRefItem] = Field(default_factory=list)


class CscpNoticeInfo(BaseModel):
    """Separate California Safe Cosmetics Program informational notice."""

    reported_in_cscp: bool
    reported_chemical_name: str | None = None
    report_count: int | None = None
    active_report_count: int | None = None
    primary_categories: list[str] = Field(default_factory=list)
    source_citation: str
    notice: str
    absence_disclaimer: str


class RelatedIngredientTerm(BaseModel):
    """Documented related chemical/umbrella relationship without merging substances."""

    term: str
    relationship: str
    note: str


class ProfileMatchAlert(BaseModel):
    """Rule-based cosmetic match against an authorized skin profile."""

    category: Literal[
        'allergy_match',
        'fragrance_preference',
        'alcohol_preference',
        'skin_type_note',
        'skin_concern_note',
    ]
    severity: Literal['alert', 'caution', 'info']
    title: str
    explanation: str
    matched_terms: list[str] = Field(default_factory=list)
    method: Literal['rule_based_profile_matching'] = 'rule_based_profile_matching'


class IngredientAnalysisItem(BaseModel):
    """Complete intelligence breakdown for a single parsed ingredient occurrence."""

    position: int
    original_name: str
    normalized_name: str
    is_duplicate: bool
    duplicate_of_position: int | None = None
    occurrence_count: int
    lookup_status: Literal[
        'database_matched_with_functions',
        'database_matched_no_functions',
        'not_in_database',
    ]
    matched_by: Literal[
        'exact_normalized_name',
        'verified_synonym',
        'abbreviation_dot_variant',
    ] | None = None
    matched_inci_name: str | None = None
    matched_normalized_name: str | None = None
    verified_synonyms: list[str] = Field(default_factory=list)
    related_terms: list[RelatedIngredientTerm] = Field(default_factory=list)
    cas_numbers: list[str] = Field(default_factory=list)
    verified_functions: VerifiedFunctionInfo | None = None
    ml_prediction: MlPredictionInfo | None = None
    historical_cosing_regulatory: HistoricalRegulatorySection | None = None
    cscp_notice: CscpNoticeInfo
    profile_matches: list[ProfileMatchAlert] = Field(default_factory=list)
    explanation: str


class ProfileContextSummary(BaseModel):
    """Non-secret profile fields used during authorized rule-based matching."""

    profile_id: str
    skin_type: str
    skin_concerns: list[str]
    allergies: list[str]
    fragrance_free: bool
    alcohol_free: bool
    verification_status: Literal['verified'] = 'verified'


class AnalysisSummaryCounts(BaseModel):
    """Aggregate counts across the parsed ingredient list."""

    total_submitted: int
    unique_ingredients: int
    duplicate_mentions: int
    database_matched: int
    database_with_verified_functions: int
    ml_fallback_used: int
    unknown_ingredients: int
    historical_annex_matches: int
    cscp_reported_matches: int
    profile_alert_count: int
    allergy_alert_count: int
    preference_alert_count: int


class AnalysisDisclaimers(BaseModel):
    """Global transparency and scientific limitation statements."""

    cosing_historical_notice: str
    cscp_notice: str
    ml_prediction_notice: str
    medical_disclaimer: str


class IngredientAnalyzeResponse(BaseModel):
    """Top-level response for POST /api/ingredients/analyze."""

    product: ProductInfo
    summary: AnalysisSummaryCounts
    profile_context: ProfileContextSummary | None = None
    profile_alerts: list[dict[str, Any]] = Field(default_factory=list)
    unknown_ingredients: list[str] = Field(default_factory=list)
    ingredients: list[IngredientAnalysisItem]
    disclaimers: AnalysisDisclaimers


class PublicIngredientRecord(BaseModel):
    """Approved public ingredient fields returned by GET /api/ingredients/search."""

    normalized_name: str
    inci_name: str | None = None
    verified_synonyms: list[str] = Field(default_factory=list)
    related_terms: list[RelatedIngredientTerm] = Field(default_factory=list)
    cas_numbers: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    descriptions: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    historical_regulatory_refs: list[HistoricalRegulatoryRefItem] = Field(
        default_factory=list
    )
    cscp_hazard_reference: dict[str, Any] | None = None
    sources: list[str] = Field(default_factory=list)
    cosing_snapshot_date: str | None = None
    cosing_disclaimer: str


class IngredientSearchResponse(BaseModel):
    """Response payload for GET /api/ingredients/search."""

    query: str
    normalized_query: str
    count: int
    results: list[PublicIngredientRecord]
    cosing_historical_notice: str
    cscp_absence_disclaimer: str
