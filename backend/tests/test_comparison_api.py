"""
Tests for Stage E.1 Product Comparison API (`POST /api/products/compare`).

Covers 2-product & 4-product comparison, <2 and >4 rejection, missing product IDs,
shared/partial/unique ingredient & 1-based position checks, Cetyl Alcohol vs
Alcohol Denat. distinction, verified vs ML separation, public vs authorized
profile authentication (401/403/404/422), zero secret exposure, and live Atlas verification.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from fastapi.testclient import TestClient
import pytest

from app import main as app_main
from app.main import app
from app.schemas.product_document import ProductAttribution
from app.schemas.profile import AdditionalPreferences, SkinProfileResponse
from app.services import comparison_service as cmp_svc

SAMPLE_ATTRIBUTION = ProductAttribution(
    dataset_id='open_beauty_facts_products',
    source_name='Open Beauty Facts',
    license='ODbL v1.0 / DbCL v1.0',
    source_url='https://static.openbeautyfacts.org/data/openbeautyfacts-products.jsonl.gz',
    attribution_text='Open Beauty Facts ODbL',
    retrieval_date_utc='2026-12-07T04:35:28.394738+00:00',
).model_dump()


def _matches_mongo_query(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    if '$or' in query:
        return any(_matches_mongo_query(doc, sub) for sub in query['$or'])
    for field, cond in query.items():
        val = doc.get(field)
        if isinstance(cond, dict) and '$in' in cond:
            candidates = set(cond['$in'])
            if isinstance(val, list):
                if not (set(val) & candidates):
                    return False
            elif val not in candidates:
                return False
        elif isinstance(val, list):
            if cond not in val:
                return False
        elif val != cond:
            return False
    return True


def _project_doc(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    if not projection:
        return dict(doc)
    keys = {k for k, v in projection.items() if v == 1}
    return {k: v for k, v in doc.items() if k in keys}


class _FakeAsyncCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._idx = 0

    def __aiter__(self) -> '_FakeAsyncCursor':
        self._idx = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._idx >= len(self._docs):
            raise StopAsyncIteration
        item = self._docs[self._idx]
        self._idx += 1
        return item


class FakeCollection:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> _FakeAsyncCursor:
        matched = [
            _project_doc(d, projection)
            for d in self._docs
            if _matches_mongo_query(d, query)
        ]
        return _FakeAsyncCursor(matched)


class DummyClassifier:
    def predict_ingredient(self, raw_name: str) -> dict[str, Any]:
        return {
            'predicted_functions': ['EMOLLIENT'],
        }


SAMPLE_INGREDIENTS: list[dict[str, Any]] = [
    {
        '_id': 'ing-secret-1',
        'normalized_name': 'aqua',
        'inci_name': 'AQUA',
        'verified_synonyms': ['water'],
        'functions': ['SOLVENT'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
    {
        '_id': 'ing-secret-2',
        'normalized_name': 'glycerin',
        'inci_name': 'GLYCERIN',
        'verified_synonyms': ['glycerol'],
        'functions': ['HUMECTANT', 'SKIN PROTECTING'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
    {
        '_id': 'ing-secret-3',
        'normalized_name': 'cetyl alcohol',
        'inci_name': 'CETYL ALCOHOL',
        'verified_synonyms': [],
        'functions': ['EMOLLIENT', 'EMULSIFYING'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
    {
        '_id': 'ing-secret-4',
        'normalized_name': 'alcohol denat.',
        'inci_name': 'ALCOHOL DENAT.',
        'verified_synonyms': [],
        'functions': ['ASTRINGENT', 'SOLVENT'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
    {
        '_id': 'ing-secret-5',
        'normalized_name': 'niacinamide',
        'inci_name': 'NIACINAMIDE',
        'verified_synonyms': [],
        'functions': ['SKIN CONDITIONING', 'SOOTHING'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
    {
        '_id': 'ing-secret-6',
        'normalized_name': 'parfum',
        'inci_name': 'PARFUM',
        'verified_synonyms': ['fragrance'],
        'functions': ['PERFUMING'],
        'historical_regulatory_refs': [{'annex': 'Annex III'}],
        'cscp_hazard_reference': {'reported_in_cscp': True},
    },
    {
        '_id': 'ing-secret-7',
        'normalized_name': 'panthenol',
        'inci_name': 'PANTHENOL',
        'verified_synonyms': [],
        'functions': ['HUMECTANT', 'SOOTHING'],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
    },
]


def _make_sample_products() -> list[dict[str, Any]]:
    return [
        {
            '_id': 'prod-mongo-id-1',
            'product_id': 'cmp_prod_1',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '9001',
            'product_name': 'Barrier Calm Cream',
            'brand': 'PureDerma',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Glycerin, Cetyl Alcohol, Panthenol',
            'parsed_ingredients': ['aqua', 'glycerin', 'cetyl alcohol', 'panthenol'],
            'ingredient_positions': ['aqua', 'glycerin', 'cetyl alcohol', 'panthenol'],
            'ingredient_count': 4,
            'has_complete_inci': True,
            'data_quality_flags': ['short_ingredient_list'],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 0,
            'unknown_ingredient_count': 0,
            'unknown_ratio': 0.0,
            'verified_functions_present': ['SOLVENT', 'HUMECTANT', 'SKIN PROTECTING', 'EMOLLIENT', 'SOOTHING'],
            'top_position_verified_functions': ['SOLVENT', 'HUMECTANT', 'EMOLLIENT'],
            'ml_estimated_functions_present': [],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': True,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        {
            '_id': 'prod-mongo-id-2',
            'product_id': 'cmp_prod_2',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '9002',
            'product_name': 'Matte Quick Gel',
            'brand': 'ClearLab',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Alcohol Denat., Niacinamide, Glycerin, NovelLipid99',
            'parsed_ingredients': ['aqua', 'alcohol denat.', 'niacinamide', 'glycerin', 'novellipid99'],
            'ingredient_positions': ['aqua', 'alcohol denat.', 'niacinamide', 'glycerin', 'novellipid99'],
            'ingredient_count': 5,
            'has_complete_inci': True,
            'data_quality_flags': [],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 1,
            'unknown_ingredient_count': 1,
            'unknown_ratio': 0.2,
            'verified_functions_present': ['SOLVENT', 'ASTRINGENT', 'HUMECTANT', 'SKIN CONDITIONING'],
            'top_position_verified_functions': ['SOLVENT', 'ASTRINGENT'],
            'ml_estimated_functions_present': ['EMOLLIENT'],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': True,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        {
            '_id': 'prod-mongo-id-3',
            'product_id': 'cmp_prod_3',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '9003',
            'product_name': 'Aroma Hydrate Serum',
            'brand': 'FloralLab',
            'category': 'Serum',
            'lang': 'fr',
            'raw_ingredients_text': 'Aqua, Panthenol, Glycerin, Parfum, Limonene',
            'parsed_ingredients': ['aqua', 'panthenol', 'glycerin', 'parfum', 'limonene'],
            'ingredient_positions': ['aqua', 'panthenol', 'glycerin', 'parfum', 'limonene'],
            'ingredient_count': 5,
            'has_complete_inci': True,
            'data_quality_flags': ['non_english_source_text'],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 1,
            'unknown_ingredient_count': 1,
            'unknown_ratio': 0.2,
            'verified_functions_present': ['SOLVENT', 'HUMECTANT', 'SOOTHING', 'PERFUMING'],
            'top_position_verified_functions': ['SOLVENT', 'HUMECTANT'],
            'ml_estimated_functions_present': ['EMOLLIENT'],
            'has_historical_annex_refs': True,
            'annex_summary': ['Annex III'],
            'has_cscp_reports': True,
            'contains_fragrance_markers': True,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        {
            '_id': 'prod-mongo-id-4',
            'product_id': 'cmp_prod_4',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '9004',
            'product_name': 'Minimalist Hydration Drops',
            'brand': 'PureDerma',
            'category': 'Toner',
            'lang': 'en',
            'raw_ingredients_text': 'Glycerin, Aqua, Cetyl Alcohol',
            'parsed_ingredients': ['glycerin', 'aqua', 'cetyl alcohol'],
            'ingredient_positions': ['glycerin', 'aqua', 'cetyl alcohol'],
            'ingredient_count': 3,
            'has_complete_inci': True,
            'data_quality_flags': ['short_ingredient_list'],
            'verified_ingredient_count': 3,
            'ml_fallback_count': 0,
            'unknown_ingredient_count': 0,
            'unknown_ratio': 0.0,
            'verified_functions_present': ['HUMECTANT', 'SOLVENT', 'EMOLLIENT'],
            'top_position_verified_functions': ['HUMECTANT', 'SOLVENT'],
            'ml_estimated_functions_present': [],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': True,
            'attribution': SAMPLE_ATTRIBUTION,
        },
    ]


def _make_profile() -> SkinProfileResponse:
    now = datetime.now(timezone.utc)
    return SkinProfileResponse(
        profile_id='prof-cmp-1',
        skin_type='dry',
        skin_concerns=['dryness', 'redness'],
        allergies=['limonene'],
        preferred_products=[],
        additional_preferences=AdditionalPreferences(
            fragrance_free=True,
            alcohol_free=True,
        ),
        created_at=now,
        updated_at=now,
    )


def _route_client(monkeypatch: pytest.MonkeyPatch, *, token_secret: str = 'cmp-secret-token-888') -> TestClient:
    fake_products = FakeCollection(_make_sample_products())
    fake_ingredients = FakeCollection(SAMPLE_INGREDIENTS)
    profile = _make_profile()

    async def _auth(profile_id: str, x_profile_token: str | None) -> SkinProfileResponse:
        if not x_profile_token or not x_profile_token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Profile access token is required in the X-Profile-Token header.',
            )
        if profile_id != profile.profile_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Skin profile not found.',
            )
        if x_profile_token.strip() != token_secret:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Not authorized to access this skin profile.',
            )
        return profile

    async def _noop() -> None:
        return None

    monkeypatch.setattr(app_main, 'connect_to_mongo', _noop)
    monkeypatch.setattr(app_main, 'ensure_indexes', _noop)
    monkeypatch.setattr(app_main, 'close_mongo_connection', _noop)
    monkeypatch.setattr(cmp_svc, '_get_products_collection', lambda: fake_products)
    monkeypatch.setattr(cmp_svc, '_get_ingredients_collection', lambda: fake_ingredients)
    monkeypatch.setattr(cmp_svc, 'get_classifier_service', lambda: DummyClassifier())
    monkeypatch.setattr(cmp_svc.profile_service, 'get_profile', _auth)

    return TestClient(app)


def test_compare_validation_missing_products_and_public_two_product_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _route_client(monkeypatch)
    with client:
        # < 2 products rejected
        assert client.post('/api/products/compare', json={'product_ids': ['cmp_prod_1']}).status_code == 422
        assert client.post('/api/products/compare', json={'product_ids': ['cmp_prod_1', 'cmp_prod_1']}).status_code == 422

        # > 4 products rejected
        assert client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_2', 'cmp_prod_3', 'cmp_prod_4', 'cmp_prod_5']},
        ).status_code == 422

        # Unknown product ID -> 404
        r_missing = client.post('/api/products/compare', json={'product_ids': ['cmp_prod_1', 'nonexistent_id']})
        assert r_missing.status_code == 404

        # Public 2-product comparison (unauthenticated)
        r_two = client.post('/api/products/compare', json={'product_ids': ['cmp_prod_1', 'cmp_prod_2']})
        assert r_two.status_code == 200
        body = r_two.json()
        assert body['compared_count'] == 2
        assert body['profile_context'] is None
        assert all(p['profile_compatibility'] is None for p in body['products'])
        assert 'prod-mongo-id' not in r_two.text
        assert 'concentration' in body['disclaimers']['inci_order_disclaimer'].lower()

        # Shared vs unique calculations and 1-based positions
        shared_names = {entry['normalized_name']: entry for entry in body['overlap_summary']['shared_all_ingredients']}
        assert set(shared_names.keys()) == {'aqua', 'glycerin'}
        glycerin_pos = {p['product_id']: p['position'] for p in shared_names['glycerin']['positions_by_product']}
        assert glycerin_pos == {'cmp_prod_1': 2, 'cmp_prod_2': 4}

        p1, p2 = body['products']
        # Cetyl Alcohol vs Alcohol Denat. distinction
        assert p1['contains_fatty_alcohol'] is True
        assert p1['contains_simple_alcohol'] is False
        assert p1['fatty_alcohols_detected'] == ['cetyl alcohol']

        assert p2['contains_simple_alcohol'] is True
        assert p2['contains_fatty_alcohol'] is False
        assert p2['simple_alcohols_detected'] == ['alcohol denat.']
        assert p2['unknown_ingredients'] == ['novellipid99']
        assert p2['unknown_ratio'] == 0.2
        assert p2['ml_estimated_functions_present'] == ['EMOLLIENT']
        assert 'NOT verified' in p2['ml_estimation_label']

        p2_unique_by_name = {u['normalized_name']: u for u in p2['unique_ingredients']}
        assert set(p2_unique_by_name.keys()) == {'alcohol denat.', 'niacinamide', 'novellipid99'}
        assert p2_unique_by_name['novellipid99']['lookup_status'] == 'not_in_database'
        assert p2_unique_by_name['novellipid99']['ml_estimated_functions'] == ['EMOLLIENT']


def test_compare_four_products_overlap_and_partial_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _route_client(monkeypatch)
    with client:
        r_four = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_2', 'cmp_prod_3', 'cmp_prod_4']},
        )
        assert r_four.status_code == 200
        body = r_four.json()
        assert body['compared_count'] == 4

        shared_all = {e['normalized_name']: e for e in body['overlap_summary']['shared_all_ingredients']}
        assert set(shared_all.keys()) == {'aqua', 'glycerin'}
        assert {p['product_id']: p['position'] for p in shared_all['aqua']['positions_by_product']} == {
            'cmp_prod_1': 1,
            'cmp_prod_2': 1,
            'cmp_prod_3': 1,
            'cmp_prod_4': 2,
        }

        shared_partial = {e['normalized_name']: e for e in body['overlap_summary']['shared_partial_ingredients']}
        assert {'cetyl alcohol', 'panthenol'} <= set(shared_partial.keys())

        p3 = body['products'][2]
        assert p3['has_historical_annex_refs'] is True
        assert p3['annex_summary'] == ['Annex III']
        assert p3['historical_snapshot_date'] == '2016-02-15'
        assert p3['has_cscp_reports'] is True
        assert 'NOT proof' in p3['cscp_notice']


def test_compare_profile_authentication_and_scoring(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_token = 'cmp-secret-token-888'
    client = _route_client(monkeypatch, token_secret=secret_token)

    with client:
        # Token without profile_id -> 422
        r_422 = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_3']},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_422.status_code == 422

        # profile_id without token -> 401
        r_401 = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_3'], 'profile_id': 'prof-cmp-1'},
        )
        assert r_401.status_code == 401

        # Invalid token -> 403
        r_403 = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_3'], 'profile_id': 'prof-cmp-1'},
            headers={'X-Profile-Token': 'wrong-token'},
        )
        assert r_403.status_code == 403

        # Missing profile -> 404
        r_404 = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_3'], 'profile_id': 'nonexistent-profile'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_404.status_code == 404

        # Authorized personalized comparison -> reuses score_product_for_profile & zero token leakage
        r_ok = client.post(
            '/api/products/compare',
            json={'product_ids': ['cmp_prod_1', 'cmp_prod_2', 'cmp_prod_3'], 'profile_id': 'prof-cmp-1'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_ok.status_code == 200
        assert secret_token not in r_ok.text
        assert 'owner_token_hash' not in r_ok.text

        body = r_ok.json()
        assert body['profile_context']['profile_id'] == 'prof-cmp-1'
        p1, p2, p3 = body['products']

        assert p1['profile_compatibility']['compatibility_tier'] == 'aligned_with_profile'
        assert p1['profile_compatibility']['rank'] == 1
        assert p2['profile_compatibility']['compatibility_tier'] in {'use_with_caution', 'not_recommended'}
        # cmp_prod_3 has Limonene -> mandatory allergy override from score_product_for_profile
        assert p3['profile_compatibility']['compatibility_tier'] == 'not_recommended'
        assert p3['profile_compatibility']['score_breakdown']['allergy_override_applied'] is True


def test_live_atlas_compare_real_products_readonly() -> None:
    """Verify POST /api/products/compare on live MongoDB Atlas catalog and OpenAPI schema."""
    with TestClient(app) as client:
        schema = client.get('/openapi.json').json()
        assert '/api/products/compare' in schema.get('paths', {})

        search_res = client.get('/api/products/search', params={'category': 'Moisturizer', 'limit': 3})
        assert search_res.status_code == 200
        ids = [item['product_id'] for item in search_res.json()['results']]
        assert len(ids) >= 2

        cmp_res = client.post('/api/products/compare', json={'product_ids': ids[:2]})
        assert cmp_res.status_code == 200
        cdata = cmp_res.json()
        assert cdata['compared_count'] == 2
        assert cdata['profile_context'] is None
        assert all(prod['profile_compatibility'] is None for prod in cdata['products'])
        assert cdata['overlap_summary']['shared_all_count'] >= 1
