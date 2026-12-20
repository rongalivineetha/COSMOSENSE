"""API route for COSMOSENSE Deterministic Retrieval-Grounded Skincare Assistant."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header

from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services import assistant_service
from app.services.rate_limiter import limit_assistant_requests

router = APIRouter(prefix='/api/assistant', tags=['Grounded Skincare Assistant'])


@router.post(
    '/chat',
    response_model=AssistantChatResponse,
    dependencies=[Depends(limit_assistant_requests)],
)
async def assistant_chat_endpoint(
    payload: AssistantChatRequest,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> AssistantChatResponse:
    """
    Answer cosmetic ingredient, product, and optional authorized Skin Profile questions
    using deterministic retrieval over MongoDB Atlas, separated ML fallback predictions,
    and mandatory safety disclaimers.
    """
    return await assistant_service.chat_with_assistant(
        payload=payload,
        x_profile_token=x_profile_token,
    )
