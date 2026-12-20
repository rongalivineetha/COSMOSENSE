from fastapi import APIRouter
from app.config import settings
from app.database import check_mongo_health
from app.services.ingredient_classifier_service import check_ml_health

router = APIRouter(prefix='/api', tags=['Health'])


@router.get('/health')
async def health_check() -> dict:
    """Check FastAPI availability, MongoDB connection status, and ML bundle readiness."""
    db_status = await check_mongo_health()
    ml_status = check_ml_health()
    return {
        'status': 'ok',
        'service': settings.app_name,
        'version': settings.app_version,
        'database': db_status,
        'ml_model': ml_status,
    }
