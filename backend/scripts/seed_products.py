"""
COSMOSENSE Week 3 - Phase 3.1 (Stage B):
Idempotent MongoDB Atlas seeder for the `products` collection and
`dataset_metadata` OBF attribution entry. Never alters `ingredients` or `skin_profiles`.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient, UpdateOne

from app.config import settings
from app.schemas.product_document import ProcessedProductDocument

BASE_DIR = Path(__file__).resolve().parents[1]
PROCESSED_PRODUCTS_PATH = BASE_DIR / 'data' / 'processed' / 'products_processed.json'
PROCESSED_REPORT_PATH = BASE_DIR / 'data' / 'processed' / 'products_preprocessing_report.json'
MANIFEST_PATH = BASE_DIR / 'data' / 'manifest.json'
EXPECTED_DB_NAME = 'cosmosense_db'


def ensure_sync_product_indexes(db: Any) -> dict[str, list[str]]:
    """Create indexes on `products` without deleting or modifying existing indexes."""
    products = db['products']
    products.create_index('product_id', unique=True, name='uniq_product_id')
    products.create_index(
        [('category', 1), ('has_complete_inci', 1), ('unknown_ratio', 1)],
        name='idx_product_category_quality',
    )
    products.create_index('parsed_ingredients', name='idx_product_parsed_ingredients')
    products.create_index(
        [('contains_fragrance_markers', 1), ('contains_simple_alcohol', 1)],
        name='idx_product_flags',
    )
    return {
        col: sorted(db[col].index_information().keys())
        for col in ('skin_profiles', 'ingredients', 'dataset_metadata', 'products')
    }


def seed_products_database(
    products_path: Path = PROCESSED_PRODUCTS_PATH,
    report_path: Path = PROCESSED_REPORT_PATH,
    manifest_path: Path = MANIFEST_PATH,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Idempotently bulk-upsert validated skincare products into MongoDB Atlas."""
    if settings.mongodb_db_name != EXPECTED_DB_NAME:
        raise ValueError(
            f'Expected database {EXPECTED_DB_NAME}, found {settings.mongodb_db_name}.'
        )

    raw_products = json.loads(products_path.read_text(encoding='utf-8'))
    products = [
        ProcessedProductDocument.model_validate(item).model_dump()
        for item in raw_products
    ]
    report = json.loads(report_path.read_text(encoding='utf-8'))
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

    expected_plan = {
        'target_database': settings.mongodb_db_name,
        'expected_operations': {
            'products_bulk_upserts': len(products),
            'dataset_metadata_upsert': 'open_beauty_facts_products',
            'indexes_ensured_on_products': [
                'uniq_product_id',
                'idx_product_category_quality',
                'idx_product_parsed_ingredients',
                'idx_product_flags',
            ],
            'preserved_untouched_collections': ['ingredients', 'skin_profiles'],
        },
    }
    print('[Pre-Seeding Operation Summary]', json.dumps(expected_plan, indent=2), flush=True)

    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=10000)
    try:
        db = client[settings.mongodb_db_name]
        before_counts = {
            col: db[col].count_documents({})
            for col in ('skin_profiles', 'ingredients', 'dataset_metadata', 'products')
        }

        indexes = ensure_sync_product_indexes(db)
        products_col = db['products']
        metadata_col = db['dataset_metadata']

        now = datetime.now(timezone.utc)
        upserted_total = 0
        matched_total = 0
        modified_total = 0

        for start in range(0, len(products), batch_size):
            batch = products[start : start + batch_size]
            ops = [
                UpdateOne(
                    {'product_id': doc['product_id']},
                    {
                        '$set': {
                            **doc,
                            'seeded_at_utc': now,
                        }
                    },
                    upsert=True,
                )
                for doc in batch
            ]
            if ops:
                res = products_col.bulk_write(ops, ordered=False)
                upserted_total += res.upserted_count
                matched_total += res.matched_count
                modified_total += res.modified_count

        obf_ds = next(
            (d for d in manifest.get('datasets', []) if d.get('dataset_id') == 'open_beauty_facts_products'),
            None,
        )
        if obf_ds:
            metadata_col.update_one(
                {'dataset_id': obf_ds['dataset_id']},
                {
                    '$set': {
                        **obf_ds,
                        'manifest_version': manifest.get('manifest_version'),
                        'seeded_at_utc': now,
                        'products_preprocessing_summary': {
                            'products_accepted': report.get('products_accepted'),
                            'category_distribution': report.get('category_distribution'),
                            'processed_at_utc': report.get('processed_at_utc'),
                        },
                    }
                },
                upsert=True,
            )

        after_counts = {
            col: db[col].count_documents({})
            for col in ('skin_profiles', 'ingredients', 'dataset_metadata', 'products')
        }
        unique_ids_count = len(products_col.distinct('product_id'))

        assert after_counts['ingredients'] == before_counts['ingredients'], 'ingredients count changed!'
        assert after_counts['skin_profiles'] == before_counts['skin_profiles'], 'skin_profiles count changed!'
        assert unique_ids_count == after_counts['products'], 'Duplicate product_id detected!'

        return {
            'target_database': settings.mongodb_db_name,
            'before_counts': before_counts,
            'after_counts': after_counts,
            'unique_product_ids_count': unique_ids_count,
            'bulk_result': {
                'processed_input_records': len(products),
                'upserted_count': upserted_total,
                'matched_count': matched_total,
                'modified_count': modified_total,
            },
            'indexes': indexes,
        }
    finally:
        client.close()


if __name__ == '__main__':
    summary = seed_products_database()
    print(json.dumps(summary, indent=2))
