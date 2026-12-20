"""API route for side-by-side COSMOSENSE product comparison."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header

from app.schemas.comparison import ProductCompareRequest, ProductCompareResponse
from app.services import comparison_service
from app.services.rate_limiter import limit_recommend_requests

router = APIRouter(prefix='/api/products', tags=['Product Comparison'])


@router.post(
    '/compare',
    response_model=ProductCompareResponse,
    dependencies=[Depends(limit_recommend_requests)],
)
async def compare_products_endpoint(
    payload: ProductCompareRequest,
    x_profile_token: str | None = Header(default=None, alias='X-Profile-Token'),
) -> ProductCompareResponse:
    """
    Compare 2 to 4 stored catalog products side-by-side on shared/unique ingredients,
    INCI listing positions, verified CosIng vs ML-estimated roles, alcohol/fragrance flags,
    and optional authorized Skin Profile compatibility.
    """
    return await comparison_service.compare_products(
        payload=payload,
        x_profile_token=x_profile_token,
    )
