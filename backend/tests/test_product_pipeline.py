"""Tests for Stage B Open Beauty Facts product preprocessing and Atlas seeding."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from pymongo import MongoClient
import pytest

from app.config import settings
from app.schemas.product_document import ProcessedProductDocument
from scripts.preprocess_products import (
    map_obf_category,
    parse_obf_ingredients,
    preprocess_open_beauty_facts,
    verify_raw_archive,
)


class _DummyClassifier:
    def load(self) -> dict:
        return {}

    def predict_ingredient(self, raw_name: str) -> dict:
        return {
            'normalized_name': raw_name,
            'predicted_functions': ['SKIN CONDITIONING'],
        }


def test_category_mapping_and_ingredient_parsing() -> None:
    assert map_obf_category(['en:facial-creams', 'en:moisturizers']) == 'Moisturizer'
    assert map_obf_category(['en:facial-sunscreens']) == 'Sunscreen'
    assert map_obf_category(['en:hair-masks', 'en:hair-care']) is None
    assert map_obf_category(['en:toothpastes']) is None

    parsed = parse_obf_ingredients(
        'INGREDIENTS: Aqua (Water/Eau), 1,2-Hexanediol; Glycerin, Unknown Ester'
    )
    assert [p['normalized_name'] for p in parsed] == [
        'aqua',
        '1,2-hexanediol',
        'glycerin',
        'unknown ester',
    ]


def test_stream_preprocessing_preserves_order_flags_and_validates_schema(tmp_path: Path) -> None:
    raw_dump = tmp_path / 'obf.jsonl.gz'
    ing_path = tmp_path / 'ingredients.json'
    manifest_path = tmp_path / 'manifest.json'
    out_products = tmp_path / 'products.json'
    out_report = tmp_path / 'report.json'

    ing_records = [
        {
            'normalized_name': 'aqua',
            'verified_synonyms': ['water'],
            'functions': ['SOLVENT'],
            'historical_regulatory_refs': [],
            'cscp_hazard_reference': None,
        },
        {
            'normalized_name': 'glycerin',
            'verified_synonyms': ['glycerol'],
            'functions': ['HUMECTANT'],
            'historical_regulatory_refs': [],
            'cscp_hazard_reference': None,
        },
        {
            'normalized_name': 'phenoxyethanol',
            'verified_synonyms': [],
            'functions': ['PRESERVATIVE'],
            'historical_regulatory_refs': [{'annex': 'Annex V'}],
            'cscp_hazard_reference': None,
        },
        {
            'normalized_name': 'cetyl alcohol',
            'verified_synonyms': [],
            'functions': ['EMOLLIENT'],
            'historical_regulatory_refs': [],
            'cscp_hazard_reference': None,
        },
    ]
    ing_path.write_text(json.dumps(ing_records), encoding='utf-8')

    obf_rows = [
        # Valid moisturizer
        {
            'code': '1001',
            'product_name_en': 'Barrier Cream',
            'brands': 'DermaTest',
            'lang': 'en',
            'categories_tags': ['en:facial-creams'],
            'ingredients_text_en': 'Aqua (Water), Glycerin, Cetyl Alcohol, Phenoxyethanol, NovelPeptide99',
        },
        # Duplicate code (must be skipped)
        {
            'code': '1001',
            'product_name_en': 'Barrier Cream',
            'brands': 'DermaTest',
            'lang': 'en',
            'categories_tags': ['en:facial-creams'],
            'ingredients_text_en': 'Aqua, Glycerin, Cetyl Alcohol, Phenoxyethanol',
        },
        # Too few ingredients (< 3) -> must be rejected
        {
            'code': '1002',
            'product_name_en': 'Incomplete Toner',
            'brands': 'DermaTest',
            'lang': 'en',
            'categories_tags': ['en:facial-toners'],
            'ingredients_text_en': 'Aqua, Glycerin',
        },
        # Non-skincare hair shampoo -> must be rejected
        {
            'code': '1003',
            'product_name_en': 'Daily Shampoo',
            'brands': 'HairBrand',
            'lang': 'en',
            'categories_tags': ['en:shampoos'],
            'ingredients_text_en': 'Aqua, Glycerin, Phenoxyethanol, Cetyl Alcohol',
        },
    ]
    with gzip.open(raw_dump, 'wt', encoding='utf-8') as gz:
        for row in obf_rows:
            gz.write(json.dumps(row) + '\n')

    digest = hashlib.sha256(raw_dump.read_bytes()).hexdigest()
    manifest_path.write_text(
        json.dumps(
            {
                'manifest_version': '1.0.0',
                'datasets': [
                    {
                        'dataset_id': 'open_beauty_facts_products',
                        'retrieval_date_utc': '2026-12-07T00:00:00Z',
                        'files': [{'sha256': digest}],
                    }
                ],
            }
        ),
        encoding='utf-8',
    )

    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        verify_raw_archive(raw_dump, expected_sha256='0' * 64)

    report = preprocess_open_beauty_facts(
        raw_dump_path=raw_dump,
        processed_ing_path=ing_path,
        manifest_path=manifest_path,
        output_products_path=out_products,
        output_report_path=out_report,
        classifier=_DummyClassifier(),
    )

    assert report['records_processed'] == 4
    assert report['products_accepted'] == 1
    assert report['duplicate_products_skipped'] == 1
    assert report['schema_validated_all_records'] is True

    products = json.loads(out_products.read_text(encoding='utf-8'))
    assert len(products) == 1
    validated = ProcessedProductDocument.model_validate(products[0])
    assert validated.product_id == 'obf_1001'
    assert validated.category == 'Moisturizer'
    assert validated.verified_ingredient_count == 4
    assert validated.ml_fallback_count == 1
    assert validated.unknown_ingredient_count == 1
    assert 'SKIN CONDITIONING' in validated.ml_estimated_functions_present
    assert 'SKIN CONDITIONING' not in validated.verified_functions_present
    assert validated.contains_fatty_alcohol is True
    assert validated.contains_simple_alcohol is False
    assert validated.has_historical_annex_refs is True


def test_seeded_products_atlas_collection_and_indexes() -> None:
    report_path = Path('data/processed/products_preprocessing_report.json')
    if not report_path.exists():
        pytest.skip('Run preprocess_products.py and seed_products.py first.')

    report = json.loads(report_path.read_text(encoding='utf-8'))
    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=10000)
    try:
        db = client[settings.mongodb_db_name]
        prod_count = db['products'].count_documents({})
        if prod_count == 0:
            pytest.skip('Products collection not seeded yet.')

        assert prod_count == report['products_accepted']
        assert len(db['products'].distinct('product_id')) == prod_count

        prod_indexes = set(db['products'].index_information().keys())
        assert {
            '_id_',
            'uniq_product_id',
            'idx_product_category_quality',
            'idx_product_parsed_ingredients',
            'idx_product_flags',
        } <= prod_indexes

        # Confirm ingredients, dataset_metadata, and skin_profiles remain intact
        assert db['ingredients'].count_documents({}) == 25379
        assert db['dataset_metadata'].find_one({'dataset_id': 'open_beauty_facts_products'}) is not None
        assert 'uniq_profile_id' in db['skin_profiles'].index_information()
    finally:
        client.close()
