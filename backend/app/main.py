from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import close_mongo_connection, connect_to_mongo, ensure_indexes
from app.services.ingredient_classifier_service import log_ml_startup_status
from app.routes.assistant import router as assistant_router
from app.routes.comparison import router as comparison_router
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.ingredients import router as ingredients_router
from app.routes.ocr import router as ocr_router
from app.routes.profiles import router as profiles_router
from app.routes.recommendations import router as recommendations_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log_ml_startup_status()
    await connect_to_mongo()
    await ensure_indexes()
    yield
    await close_mongo_connection()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description='Backend API for COSMOSENSE Web and Android applications.',
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
    allow_headers=['Accept', 'Content-Type', 'X-Profile-Token'],
)

app.include_router(health_router)
app.include_router(profiles_router)
app.include_router(ingredients_router)
app.include_router(ocr_router)
app.include_router(recommendations_router)
app.include_router(comparison_router)
app.include_router(history_router)
app.include_router(assistant_router)


@app.get('/')
async def root() -> dict[str, str]:
    return {
        'message': 'COSMOSENSE FastAPI backend is running.',
        'health_endpoint': '/api/health',
        'docs': '/docs',
    }
