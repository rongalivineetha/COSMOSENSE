"""API routes for read-only Ingredient Intelligence analysis and search."""

from fastapi import APIRouter, Depends, Header, Query

from app.schemas.ingredient import (
    IngredientAnalyzeRequest,
    IngredientAnalyzeResponse,
    IngredientSearchResponse,
)
from app.services import ingredient_intelligence_service
from app.services.rate_limiter import limit_analyze_requests

router = APIRouter(prefix='/api/ingredients', tags=['Ingredient Intelligence'])


@router.post(
    '/analyze',
    response_model=IngredientAnalyzeResponse,
    dependencies=[Depends(limit_analyze_requests)],
)
async def analyze_ingredients_endpoint(
    payload: IngredientAnalyzeRequest,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> IngredientAnalyzeResponse:
    """
    Parse and analyze a cosmetic ingredient list against MongoDB CosIng/CSCP data,
    use trained ML fallback when verified functions are absent, and optionally compare
    against an authorized user Skin Profile.
    """
    return await ingredient_intelligence_service.analyze_ingredients(
        payload=payload,
        x_profile_token=x_profile_token,
    )


@router.get('/search', response_model=IngredientSearchResponse)
async def search_ingredients_endpoint(
    q: str = Query(min_length=2, max_length=120, description='Ingredient name or synonym query'),
    limit: int = Query(default=10, ge=1, le=25, description='Maximum matching public records'),
) -> IngredientSearchResponse:
    """Read-only search over approved public ingredient fields."""
    return await ingredient_intelligence_service.search_ingredients(query=q, limit=limit)
