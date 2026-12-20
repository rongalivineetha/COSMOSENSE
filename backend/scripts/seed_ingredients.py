"""
Phase 2.2: Idempotent MongoDB Atlas seeding script for ingredients and
dataset_metadata. Never modifies or drops skin_profiles.
"""

import json
import os
from datetime import datetime, timezone

from pymongo import ASCENDING, MongoClient, UpdateOne

from app.config import settings

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PROCESSED_PATH = os.path.join(BASE_DIR, 'data', 'processed', 'ingredients_processed.json')
REPORT_PATH = os.path.join(BASE_DIR, 'data', 'processed', 'preprocessing_report.json')
MANIFEST_PATH = os.path.join(BASE_DIR, 'data', 'manifest.json')


def ensure_sync_indexes(db) -> dict[str, list[str]]:
    """Create indexes idempotently without modifying skin_profiles data."""
    ingredients = db['ingredients']
    ingredients.create_index(
        [('normalized_name', ASCENDING)],
        unique=True,
        name='uniq_ingredient_normalized_name',
    )
    ingredients.create_index([('verified_synonyms', ASCENDING)], name='idx_ingredient_synonyms')
    ingredients.create_index([('cas_numbers', ASCENDING)], name='idx_ingredient_cas_numbers')
    ingredients.create_index([('functions', ASCENDING)], name='idx_ingredient_functions')
    ingredients.create_index(
        [('historical_regulatory_refs.annex', ASCENDING)],
        name='idx_ingredient_historical_annex',
    )

    dataset_metadata = db['dataset_metadata']
    dataset_metadata.create_index(
        [('dataset_id', ASCENDING)],
        unique=True,
        name='uniq_dataset_id',
    )

    return {
        'skin_profiles': list(db['skin_profiles'].index_information().keys()),
        'ingredients': list(ingredients.index_information().keys()),
        'dataset_metadata': list(dataset_metadata.index_information().keys()),
    }


def seed_database(
    processed_path: str = PROCESSED_PATH,
    report_path: str = REPORT_PATH,
    manifest_path: str = MANIFEST_PATH,
    batch_size: int = 1000,
) -> dict:
    """Idempotently upsert processed ingredients and dataset provenance metadata."""
    if not settings.mongodb_url:
        raise RuntimeError('MONGODB_URL is not configured in backend/.env.')

    with open(processed_path, 'r', encoding='utf-8') as f:
        records = json.load(f)
    with open(report_path, 'r', encoding='utf-8') as f:
        preprocessing_report = json.load(f)
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)

    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=10000)
    try:
        db = client[settings.mongodb_db_name]

        before_counts = {
            'skin_profiles': db['skin_profiles'].count_documents({}),
            'ingredients': db['ingredients'].count_documents({}),
            'dataset_metadata': db['dataset_metadata'].count_documents({}),
        }

        indexes = ensure_sync_indexes(db)
        ingredients_col = db['ingredients']
        metadata_col = db['dataset_metadata']
        seeded_at = datetime.now(timezone.utc).isoformat()

        upserted_count = 0
        matched_count = 0
        modified_count = 0

        for start in range(0, len(records), batch_size):
            batch = records[start:start + batch_size]
            ops = [
                UpdateOne(
                    {'normalized_name': rec['normalized_name']},
                    {'$set': {**rec, 'seeded_at_utc': seeded_at}},
                    upsert=True,
                )
                for rec in batch
            ]
            result = ingredients_col.bulk_write(ops, ordered=False)
            upserted_count += result.upserted_count
            matched_count += result.matched_count
            modified_count += result.modified_count

        for ds in manifest.get('datasets', []):
            meta_doc = {
                'dataset_id': ds['dataset_id'],
                'name': ds['name'],
                'origin_authority': ds.get('origin_authority'),
                'official_portal': ds.get('official_portal'),
                'retrieval_date_utc': ds.get('retrieval_date_utc'),
                'version': ds.get('version'),
                'licensing': ds.get('licensing'),
                'limitations': ds.get('limitations'),
                'files': [
                    {
                        'filename': fi['filename'],
                        'size_bytes': fi['size_bytes'],
                        'sha256': fi['sha256'],
                        'row_count': fi['row_count'],
                        'columns': fi['columns'],
                    }
                    for fi in ds.get('files', [])
                ],
                'preprocessing_summary': preprocessing_report,
                'seeded_at_utc': seeded_at,
            }
            metadata_col.update_one(
                {'dataset_id': ds['dataset_id']},
                {'$set': meta_doc},
                upsert=True,
            )

        after_counts = {
            'skin_profiles': db['skin_profiles'].count_documents({}),
            'ingredients': db['ingredients'].count_documents({}),
            'dataset_metadata': db['dataset_metadata'].count_documents({}),
        }

        return {
            'before_counts': before_counts,
            'after_counts': after_counts,
            'bulk_result': {
                'processed_input_records': len(records),
                'upserted_count': upserted_count,
                'matched_count': matched_count,
                'modified_count': modified_count,
            },
            'indexes': indexes,
        }
    finally:
        client.close()


if __name__ == '__main__':
    summary = seed_database()
    print(json.dumps(summary, indent=2))
