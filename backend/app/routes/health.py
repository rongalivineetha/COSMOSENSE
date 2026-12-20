from fastapi import APIRouter
from app.config import settings
from app.database import check_mongo_health

router = APIRouter(prefix='/api', tags=['Health'])


@router.get('/health')
async def health_check() -> dict:
    """Check FastAPI availability and MongoDB connection status."""
    db_status = await check_mongo_health()
    return {
        'status': 'ok',
        'service': settings.app_name,
        'version': settings.app_version,
        'database': db_status,
    }
