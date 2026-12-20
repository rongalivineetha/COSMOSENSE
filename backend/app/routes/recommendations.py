"""API routes for explainable cosmetic product recommendations and catalog search."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query

from app.schemas.recommendation import (
    ProductAnalysisResponse,
    ProductSearchResponse,
    RecommendationRequest,
    RecommendationResponse,
)
from app.services import recommendation_service
from app.services.rate_limiter import limit_analyze_requests, limit_recommend_requests

router = APIRouter(prefix='/api', tags=['Product Recommendations & Catalog'])


@router.post(
    '/recommendations',
    response_model=RecommendationResponse,
    dependencies=[Depends(limit_recommend_requests)],
)
async def recommend_products_endpoint(
    payload: RecommendationRequest,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> RecommendationResponse:
    """
    Generate transparent, rule-based personalized cosmetic product recommendations
    authenticated via X-Profile-Token.
    """
    return await recommendation_service.generate_recommendations(
        payload=payload,
        x_profile_token=x_profile_token,
    )


@router.get('/products/search', response_model=ProductSearchResponse)
async def search_products_endpoint(
    q: str | None = Query(
        default=None,
        min_length=1,
        max_length=120,
        description='Search product name or brand',
    ),
    brand: str | None = Query(
        default=None,
        min_length=1,
        max_length=100,
        description='Filter by brand substring',
    ),
    category: str | None = Query(
        default=None,
        max_length=60,
        description='Filter by COSMOSENSE skincare category',
    ),
    limit: int = Query(default=12, ge=1, le=50, description='Maximum matching products to return'),
) -> ProductSearchResponse:
    """Public read-only product catalog search (never returns personalized scores)."""
    return await recommendation_service.search_products(
        q=q,
        brand=brand,
        category=category,
        limit=limit,
    )


@router.get(
    '/products/{product_id}/analysis',
    response_model=ProductAnalysisResponse,
    dependencies=[Depends(limit_analyze_requests)],
)
async def analyze_product_endpoint(
    product_id: str,
    profile_id: str | None = Query(
        default=None,
        max_length=100,
        description='Optional profile ID (requires matching X-Profile-Token)',
    ),
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> ProductAnalysisResponse:
    """
    Perform full ingredient-level analysis on a stored catalog product by ID, with
    optional profile compatibility scoring when authorized with profile_id and X-Profile-Token.
    """
    return await recommendation_service.analyze_product_by_id(
        product_id=product_id,
        profile_id=profile_id,
        x_profile_token=x_profile_token,
    )
