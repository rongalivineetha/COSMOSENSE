"""Pydantic request and response schemas for Stage E.3 Grounded AI Skincare Assistant."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ingredient import ProfileContextSummary

EvidenceType = Literal[
    'verified_database',
    'ml_estimate',
    'historical_notice',
    'product_data',
]

AssistantIntent = Literal[
    'ingredient_lookup',
    'ingredient_analysis_help',
    'product_lookup',
    'product_comparison',
    'recommendation_guidance',
    'profile_guidance',
    'regulatory_or_cscp_info',
    'medical_safety_refusal',
    'out_of_scope_refusal',
    'insufficient_evidence',
]


class AssistantConversationTurn(BaseModel):
    """Single bounded conversation turn retained strictly for session context."""

    model_config = ConfigDict(extra='forbid')

    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=1500)

    @field_validator('content', mode='before')
    @classmethod
    def strip_content(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError('Conversation turn content cannot be blank.')
        return ' '.join(value.strip().split())


class AssistantChatRequest(BaseModel):
    """Validated request payload for POST /api/assistant/chat."""

    model_config = ConfigDict(extra='forbid')

    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=100)
    profile_id: str | None = Field(default=None, max_length=100)
    product_ids: list[str] = Field(default_factory=list, max_length=4)
    conversation_history: list[AssistantConversationTurn] = Field(
        default_factory=list,
        max_length=10,
    )

    @field_validator('message', mode='before')
    @classmethod
    def validate_message(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError('message is required and cannot be blank.')
        return ' '.join(value.strip().split())

    @field_validator('session_id', 'profile_id', mode='before')
    @classmethod
    def strip_optional_id(cls, value: object, info) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f'{info.field_name} must be a string.')
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f'{info.field_name} cannot be blank when provided.')
        return cleaned

    @field_validator('product_ids', mode='before')
    @classmethod
    def normalize_product_ids(cls, value: object) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError('product_ids must be a list of product ID strings.')
        seen: set[str] = set()
        out: list[str] = []
        for raw in value:
            pid = raw.strip()
            if pid and pid not in seen:
                seen.add(pid)
                out.append(pid)
        return out


class AssistantEvidenceItem(BaseModel):
    """Single source-grounded evidence card backing the assistant response."""

    evidence_type: EvidenceType
    title: str
    source_id: str | None = None
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
    is_verified_fact: bool


class AssistantDisclaimers(BaseModel):
    """Mandatory transparency, historical dataset, ML, and medical boundaries."""

    medical_disclaimer: str
    cosing_historical_notice: str
    cscp_notice: str
    ml_prediction_notice: str
    assistant_scope_notice: str


class AssistantChatResponse(BaseModel):
    """Structured response payload for POST /api/assistant/chat."""

    session_id: str
    intent: AssistantIntent
    answer: str
    evidence_items: list[AssistantEvidenceItem] = Field(default_factory=list)
    verified_facts_present: bool
    ml_estimates_present: bool
    uncertainty_explanation: str
    profile_used: bool
    profile_context: ProfileContextSummary | None = None
    suggested_followups: list[str] = Field(default_factory=list, max_length=4)
    disclaimers: AssistantDisclaimers
