import logging

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError
from app.config import settings

logger = logging.getLogger(__name__)
_client: AsyncMongoClient | None = None


async def connect_to_mongo() -> None:
    """Create the PyMongo AsyncMongoClient when MONGODB_URL is configured."""
    global _client
    if not settings.mongodb_url:
        _client = None
        return

    _client = AsyncMongoClient(
        settings.mongodb_url,
        serverSelectionTimeoutMS=5000,
    )


async def ensure_indexes() -> None:
    """Ensure required MongoDB indexes exist without altering or dropping data."""
    db = get_database()
    if db is None:
        return

    try:
        profiles = db['skin_profiles']
        await profiles.create_index(
            'profile_id',
            unique=True,
            name='uniq_profile_id',
        )
        await profiles.create_index(
            'user_id',
            sparse=True,
            name='idx_profile_user_id',
        )

        ingredients = db['ingredients']
        await ingredients.create_index(
            'normalized_name',
            unique=True,
            name='uniq_ingredient_normalized_name',
        )
        await ingredients.create_index(
            'verified_synonyms',
            name='idx_ingredient_synonyms',
        )
        await ingredients.create_index(
            'cas_numbers',
            name='idx_ingredient_cas_numbers',
        )
        await ingredients.create_index(
            'functions',
            name='idx_ingredient_functions',
        )
        await ingredients.create_index(
            'historical_regulatory_refs.annex',
            name='idx_ingredient_historical_annex',
        )

        dataset_metadata = db['dataset_metadata']
        await dataset_metadata.create_index(
            'dataset_id',
            unique=True,
            name='uniq_dataset_id',
        )

        products = db['products']
        await products.create_index(
            'product_id',
            unique=True,
            name='uniq_product_id',
        )
        await products.create_index(
            [('category', 1), ('has_complete_inci', 1), ('unknown_ratio', 1)],
            name='idx_product_category_quality',
        )
        await products.create_index(
            'parsed_ingredients',
            name='idx_product_parsed_ingredients',
        )
        await products.create_index(
            [('contains_fragrance_markers', 1), ('contains_simple_alcohol', 1)],
            name='idx_product_flags',
        )

        profile_history = db['profile_history']
        await profile_history.create_index(
            'history_id',
            unique=True,
            name='uniq_history_id',
        )
        await profile_history.create_index(
            [('profile_id', 1), ('created_at', -1)],
            name='idx_history_profile_created',
        )
        await profile_history.create_index(
            'expires_at',
            expireAfterSeconds=0,
            name='ttl_history_expires_at',
        )
    except PyMongoError:
        # Health endpoint and request handlers report DB errors safely at request time.
        pass


async def close_mongo_connection() -> None:
    """Close the PyMongo AsyncMongoClient cleanly on shutdown."""
    global _client
    if _client is not None:
        await _client.close()
        _client = None


def get_database() -> AsyncDatabase | None:
    """Return the active MongoDB async database instance, or None if unconfigured."""
    if _client is None:
        return None
    return _client[settings.mongodb_db_name]


async def check_mongo_health() -> dict[str, str]:
    """Ping MongoDB and report status without crashing if not configured yet."""
    if not settings.mongodb_url or _client is None:
        return {
            'status': 'not_configured',
            'detail': 'Set MONGODB_URL in backend/.env to connect MongoDB.',
        }

    try:
        await _client.admin.command('ping')
        return {
            'status': 'connected',
            'database': settings.mongodb_db_name,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            'MongoDB health check failed (%s): %s',
            type(exc).__name__,
            exc,
        )
        return {
            'status': 'error',
            'detail': 'Database connectivity check failed. See server logs for details.',
        }
