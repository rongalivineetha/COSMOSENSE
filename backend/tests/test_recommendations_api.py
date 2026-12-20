"""
Tests for Stage C Product Recommendation & Public Catalog Search APIs.

Covers all authentication gates (401/403/404/422), rule-based scoring,
allergy override, fragrance-free and Alcohol Denat. vs Cetyl Alcohol distinctions,
insufficient data & >40% unknown caps, verified vs ML separation, public search,
optional-auth product analysis, zero secret leakage, and live Atlas read-only checks.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from fastapi import HTTPException, status
from fastapi.testclient import TestClient
import pytest

from app import main as app_main
from app.main import app
from app.schemas.product_document import ProductAttribution
from app.schemas.profile import AdditionalPreferences, SkinProfileResponse
from app.services import recommendation_service as rec_svc

SAMPLE_ATTRIBUTION = ProductAttribution(
    dataset_id='open_beauty_facts_products',
    source_name='Open Beauty Facts',
    license='ODbL v1.0 / DbCL v1.0',
    source_url='https://static.openbeautyfacts.org/data/openbeautyfacts-products.jsonl.gz',
    attribution_text='Open Beauty Facts ODbL',
    retrieval_date_utc='2026-12-07T04:35:28.394738+00:00',
).model_dump()


class _FakeProductCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = list(docs)
        self._index = 0

    def sort(self, key_spec: list[tuple[str, int]]) -> '_FakeProductCursor':
        for field, direction in reversed(key_spec):
            self._docs.sort(
                key=lambda d: (d.get(field) is None, str(d.get(field)) if isinstance(d.get(field), str) else d.get(field)),
                reverse=(direction < 0),
            )
        return self

    def limit(self, count: int) -> '_FakeProductCursor':
        self._docs = self._docs[:count]
        return self

    def __aiter__(self) -> '_FakeProductCursor':
        self._index = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._index >= len(self._docs):
            raise StopAsyncIteration
        item = self._docs[self._index]
        self._index += 1
        return item


def _match_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    if not query:
        return True
    if '$or' in query:
        other = {k: v for k, v in query.items() if k != '$or'}
        if other and not _match_filter(doc, other):
            return False
        return any(_match_filter(doc, sub) for sub in query['$or'])

    for field, cond in query.items():
        val = doc.get(field)
        if isinstance(cond, dict) and '$regex' in cond:
            flags = re.IGNORECASE if 'i' in str(cond.get('$options', '')) else 0
            if not isinstance(val, str) or not re.search(cond['$regex'], val, flags):
                return False
        elif val != cond:
            return False
    return True


def _apply_proj(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    if not projection:
        return dict(doc)
    include = {k for k, v in projection.items() if v == 1}
    return {k: v for k, v in doc.items() if k in include}


class FakeAsyncProductCollection:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    async def find_one(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> dict[str, Any] | None:
        for doc in self._docs:
            if _match_filter(doc, query):
                return _apply_proj(doc, projection)
        return None

    async def count_documents(self, query: dict[str, Any]) -> int:
        return sum(1 for doc in self._docs if _match_filter(doc, query))

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> _FakeProductCursor:
        matched = [_apply_proj(doc, projection) for doc in self._docs if _match_filter(doc, query)]
        return _FakeProductCursor(matched)


class FakeAsyncIngredientCollection:
    def __init__(self, docs: dict[str, dict[str, Any]]) -> None:
        self._docs = list(docs.values())

    async def find_one(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> dict[str, Any] | None:
        for doc in self._docs:
            ok = True
            for field, cond in query.items():
                val = doc.get(field)
                if isinstance(cond, dict) and '$in' in cond:
                    if val not in cond['$in']:
                        ok = False
                        break
                elif isinstance(val, list):
                    if cond not in val:
                        ok = False
                        break
                elif val != cond:
                    ok = False
                    break
            if ok:
                return _apply_proj(doc, projection)
        return None


class DummyClassifier:
    def predict_ingredient(self, raw_name: str) -> dict[str, Any]:
        return {
            'predicted_functions': ['HUMECTANT'],
            'function_details': [
                {
                    'function': 'HUMECTANT',
                    'decision_score': 0.42,
                    'threshold': 0.30,
                    'above_threshold': True,
                    'top_contributing_features': [{'feature': 'hydr', 'contribution': 0.25}],
                }
            ],
            'below_threshold_candidates': [],
            'disclaimer': 'Estimated by ML pattern model only.',
        }


SAMPLE_INGREDIENTS: dict[str, dict[str, Any]] = {
    'aqua': {
        'normalized_name': 'aqua',
        'inci_name': 'AQUA',
        'verified_synonyms': ['water'],
        'related_terms': [],
        'cas_numbers': ['7732-18-5'],
        'functions': ['SOLVENT'],
        'descriptions': ['Water'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'glycerin': {
        'normalized_name': 'glycerin',
        'inci_name': 'GLYCERIN',
        'verified_synonyms': ['glycerol'],
        'related_terms': [],
        'cas_numbers': ['56-81-5'],
        'functions': ['HUMECTANT', 'SKIN PROTECTING'],
        'descriptions': ['Glycerol'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'cetyl alcohol': {
        'normalized_name': 'cetyl alcohol',
        'inci_name': 'CETYL ALCOHOL',
        'verified_synonyms': [],
        'related_terms': [],
        'cas_numbers': ['36653-82-4'],
        'functions': ['EMOLLIENT', 'EMULSIFYING'],
        'descriptions': ['Fatty alcohol'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'alcohol denat.': {
        'normalized_name': 'alcohol denat.',
        'inci_name': 'ALCOHOL DENAT.',
        'verified_synonyms': [],
        'related_terms': [],
        'cas_numbers': ['64-17-5'],
        'functions': ['ASTRINGENT', 'SOLVENT'],
        'descriptions': ['Denatured alcohol'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'parfum': {
        'normalized_name': 'parfum',
        'inci_name': 'PARFUM',
        'verified_synonyms': ['fragrance'],
        'related_terms': [],
        'cas_numbers': [],
        'functions': ['PERFUMING'],
        'descriptions': ['Fragrance'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'niacinamide': {
        'normalized_name': 'niacinamide',
        'inci_name': 'NIACINAMIDE',
        'verified_synonyms': [],
        'related_terms': [],
        'cas_numbers': ['98-92-0'],
        'functions': ['SKIN CONDITIONING', 'SOOTHING'],
        'descriptions': ['Vitamin B3'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
}


def _make_sample_products() -> list[dict[str, Any]]:
    return [
        # 1. Great match for dry/sensitive, fragrance-free & alcohol-free, contains Cetyl Alcohol (fatty alcohol)
        {
            '_id': 'internal-mongo-id-1',
            'product_id': 'prod_barrier_cetyl',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10001',
            'product_name': 'Ceramide Fatty-Alcohol Barrier Cream',
            'brand': 'PureDerma',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Glycerin, Cetyl Alcohol, Niacinamide',
            'parsed_ingredients': ['aqua', 'glycerin', 'cetyl alcohol', 'niacinamide'],
            'ingredient_positions': ['aqua', 'glycerin', 'cetyl alcohol', 'niacinamide'],
            'ingredient_count': 4,
            'has_complete_inci': True,
            'data_quality_flags': [],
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
        # 2. Fragrance-containing cream (tests fragrance_free conflict + cap)
        {
            '_id': 'internal-mongo-id-2',
            'product_id': 'prod_scented_cream',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10002',
            'product_name': 'Rose Scented Moisture Balm',
            'brand': 'FloralLab',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Glycerin, Cetyl Alcohol, Parfum',
            'parsed_ingredients': ['aqua', 'glycerin', 'cetyl alcohol', 'parfum'],
            'ingredient_positions': ['aqua', 'glycerin', 'cetyl alcohol', 'parfum'],
            'ingredient_count': 4,
            'has_complete_inci': True,
            'data_quality_flags': [],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 0,
            'unknown_ingredient_count': 0,
            'unknown_ratio': 0.0,
            'verified_functions_present': ['SOLVENT', 'HUMECTANT', 'EMOLLIENT', 'PERFUMING'],
            'top_position_verified_functions': ['SOLVENT', 'HUMECTANT'],
            'ml_estimated_functions_present': [],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': True,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': True,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        # 3. Simple drying alcohol product (Alcohol Denat.)
        {
            '_id': 'internal-mongo-id-3',
            'product_id': 'prod_simple_alc_gel',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10003',
            'product_name': 'Quick-Dry Mattifying Gel',
            'brand': 'PureDerma',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Alcohol Denat., Glycerin, Niacinamide',
            'parsed_ingredients': ['aqua', 'alcohol denat.', 'glycerin', 'niacinamide'],
            'ingredient_positions': ['aqua', 'alcohol denat.', 'glycerin', 'niacinamide'],
            'ingredient_count': 4,
            'has_complete_inci': True,
            'data_quality_flags': [],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 0,
            'unknown_ingredient_count': 0,
            'unknown_ratio': 0.0,
            'verified_functions_present': ['SOLVENT', 'ASTRINGENT', 'HUMECTANT'],
            'top_position_verified_functions': ['SOLVENT', 'ASTRINGENT'],
            'ml_estimated_functions_present': [],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': True,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        # 4. Allergy override trap: high verified hydrators PLUS limonene allergy + historical/CSCP notice
        {
            '_id': 'internal-mongo-id-4',
            'product_id': 'prod_allergen_trap',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10004',
            'product_name': 'Citrus Rich Recovery Cream',
            'brand': 'BotaniCare',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, Glycerin, Niacinamide, Limonene',
            'parsed_ingredients': ['aqua', 'glycerin', 'niacinamide', 'limonene'],
            'ingredient_positions': ['aqua', 'glycerin', 'niacinamide', 'limonene'],
            'ingredient_count': 4,
            'has_complete_inci': True,
            'data_quality_flags': [],
            'verified_ingredient_count': 4,
            'ml_fallback_count': 0,
            'unknown_ingredient_count': 0,
            'unknown_ratio': 0.0,
            'verified_functions_present': ['SOLVENT', 'HUMECTANT', 'EMOLLIENT', 'SKIN PROTECTING', 'SOOTHING'],
            'top_position_verified_functions': ['SOLVENT', 'HUMECTANT', 'EMOLLIENT'],
            'ml_estimated_functions_present': [],
            'has_historical_annex_refs': True,
            'annex_summary': ['Annex III'],
            'has_cscp_reports': True,
            'contains_fragrance_markers': True,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        # 5. Unknown ratio > 40% cap test (0.50 unknown, still high verified hydrators)
        {
            '_id': 'internal-mongo-id-5',
            'product_id': 'prod_high_unknown',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10005',
            'product_name': 'Mystery Botanical Hydrator',
            'brand': 'HerbUnknown',
            'category': 'Moisturizer',
            'lang': 'fr',
            'raw_ingredients_text': 'Aqua, Glycerin, MystPlantA, MystPlantB, MystPlantC, Niacinamide',
            'parsed_ingredients': ['aqua', 'glycerin', 'mystplanta', 'mystplantb', 'mystplantc', 'niacinamide'],
            'ingredient_positions': ['aqua', 'glycerin', 'mystplanta', 'mystplantb', 'mystplantc', 'niacinamide'],
            'ingredient_count': 6,
            'has_complete_inci': True,
            'data_quality_flags': ['high_unknown_ratio'],
            'verified_ingredient_count': 3,
            'ml_fallback_count': 3,
            'unknown_ingredient_count': 3,
            'unknown_ratio': 0.50,
            'verified_functions_present': ['SOLVENT', 'HUMECTANT', 'SKIN PROTECTING'],
            'top_position_verified_functions': ['SOLVENT', 'HUMECTANT'],
            'ml_estimated_functions_present': ['EMOLLIENT'],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        # 6. Insufficient ingredient data (missing complete INCI & zero verified)
        {
            '_id': 'internal-mongo-id-6',
            'product_id': 'prod_insufficient',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10006',
            'product_name': 'Incomplete Label Lotion',
            'brand': 'UnlistedLab',
            'category': 'Moisturizer',
            'lang': 'en',
            'raw_ingredients_text': 'MysteryExtract1, MysteryExtract2',
            'parsed_ingredients': ['mysteryextract1', 'mysteryextract2'],
            'ingredient_positions': ['mysteryextract1', 'mysteryextract2'],
            'ingredient_count': 2,
            'has_complete_inci': False,
            'data_quality_flags': ['short_ingredient_list'],
            'verified_ingredient_count': 0,
            'ml_fallback_count': 2,
            'unknown_ingredient_count': 2,
            'unknown_ratio': 1.0,
            'verified_functions_present': [],
            'top_position_verified_functions': [],
            'ml_estimated_functions_present': ['HUMECTANT', 'EMOLLIENT'],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
        # 7. ML-only roles product (has complete INCI, minimal verified, mostly ML-estimated)
        {
            '_id': 'internal-mongo-id-7',
            'product_id': 'prod_ml_heavy',
            'source_dataset_id': 'open_beauty_facts_products',
            'source_code': '10007',
            'product_name': 'Experimental Peptide Mist',
            'brand': 'BioTest',
            'category': 'Toner',
            'lang': 'en',
            'raw_ingredients_text': 'Aqua, NovelHexapeptide, NovelFerment, NovelPolymer, NovelHumect',
            'parsed_ingredients': ['aqua', 'novelhexapeptide', 'novelferment', 'novelpolymer', 'novelhumect'],
            'ingredient_positions': ['aqua', 'novelhexapeptide', 'novelferment', 'novelpolymer', 'novelhumect'],
            'ingredient_count': 5,
            'has_complete_inci': True,
            'data_quality_flags': [],
            'verified_ingredient_count': 1,
            'ml_fallback_count': 4,
            'unknown_ingredient_count': 1,
            'unknown_ratio': 0.20,
            'verified_functions_present': ['SOLVENT'],
            'top_position_verified_functions': ['SOLVENT'],
            'ml_estimated_functions_present': ['HUMECTANT', 'EMOLLIENT', 'ANTIOXIDANT'],
            'has_historical_annex_refs': False,
            'annex_summary': [],
            'has_cscp_reports': False,
            'contains_fragrance_markers': False,
            'contains_simple_alcohol': False,
            'contains_fatty_alcohol': False,
            'attribution': SAMPLE_ATTRIBUTION,
        },
    ]


def _make_profile(
    *,
    profile_id: str = 'prof-test-1',
    skin_type: str = 'dry',
    skin_concerns: list[str] | None = None,
    allergies: list[str] | None = None,
    fragrance_free: bool = True,
    alcohol_free: bool = True,
) -> SkinProfileResponse:
    now = datetime.now(timezone.utc)
    return SkinProfileResponse(
        profile_id=profile_id,
        skin_type=skin_type,
        skin_concerns=skin_concerns or ['dryness', 'redness'],
        allergies=allergies if allergies is not None else ['limonene'],
        preferred_products=[],
        additional_preferences=AdditionalPreferences(
            fragrance_free=fragrance_free,
            alcohol_free=alcohol_free,
        ),
        created_at=now,
        updated_at=now,
    )


def _mock_auth_factory(valid_profiles: dict[str, tuple[str, SkinProfileResponse]]):
    async def _fetch(profile_id: str, x_profile_token: str | None) -> SkinProfileResponse:
        if not x_profile_token or not x_profile_token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Profile access token is required in the X-Profile-Token header.',
            )
        entry = valid_profiles.get(profile_id)
        if entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Skin profile not found.',
            )
        expected_tok, prof = entry
        if x_profile_token.strip() != expected_tok:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Not authorized to access this skin profile.',
            )
        return prof

    return _fetch


def _route_client(monkeypatch: pytest.MonkeyPatch, *, token_secret: str = 'secret-token-xyz-999') -> tuple[TestClient, FakeAsyncProductCollection]:
    fake_products = FakeAsyncProductCollection(_make_sample_products())
    fake_ingredients = FakeAsyncIngredientCollection(SAMPLE_INGREDIENTS)
    profile = _make_profile()
    auth_fn = _mock_auth_factory({profile.profile_id: (token_secret, profile)})

    async def _noop() -> None:
        return None

    monkeypatch.setattr(app_main, 'connect_to_mongo', _noop)
    monkeypatch.setattr(app_main, 'ensure_indexes', _noop)
    monkeypatch.setattr(app_main, 'close_mongo_connection', _noop)
    monkeypatch.setattr(rec_svc, '_get_products_collection', lambda: fake_products)
    monkeypatch.setattr(rec_svc.ingredient_intelligence_service, '_get_ingredients_collection', lambda: fake_ingredients)
    monkeypatch.setattr(rec_svc.ingredient_intelligence_service, 'get_classifier_service', lambda: DummyClassifier())
    monkeypatch.setattr(rec_svc.profile_service, 'get_profile', auth_fn)

    return TestClient(app), fake_products


def test_recommendations_auth_and_security_gates(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_token = 'super-secret-profile-token-001'
    client, _ = _route_client(monkeypatch, token_secret=secret_token)

    with client:
        # Missing token -> 401
        r_401 = client.post('/api/recommendations', json={'profile_id': 'prof-test-1'})
        assert r_401.status_code == 401

        # Token without profile_id -> 422
        r_422 = client.post(
            '/api/recommendations',
            json={'category': 'Moisturizer'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_422.status_code == 422

        # Invalid token -> 403
        r_403 = client.post(
            '/api/recommendations',
            json={'profile_id': 'prof-test-1'},
            headers={'X-Profile-Token': 'wrong-token'},
        )
        assert r_403.status_code == 403

        # Nonexistent profile -> 404
        r_404 = client.post(
            '/api/recommendations',
            json={'profile_id': 'does-not-exist'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_404.status_code == 404

        # Valid request -> 200 and zero token/hash/_id leakage
        r_ok = client.post(
            '/api/recommendations',
            json={'profile_id': 'prof-test-1', 'include_not_recommended': True, 'limit': 20},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        raw_text = r_ok.text
        assert secret_token not in raw_text
        assert 'owner_token_hash' not in raw_text
        assert 'internal-mongo-id' not in raw_text
        assert body['total_products_evaluated'] == 7
        assert '2016-02-15' in body['disclaimers']['cosing_historical_notice']
        assert 'NOT proof of safety' in body['disclaimers']['cscp_notice']


@pytest.mark.anyio
async def test_allergy_override_fragrance_free_and_alcohol_distinction() -> None:
    fake_products = FakeAsyncProductCollection(_make_sample_products())
    profile = _make_profile(
        skin_type='dry',
        skin_concerns=['dryness', 'redness'],
        allergies=['limonene'],
        fragrance_free=True,
        alcohol_free=True,
    )
    auth_fn = _mock_auth_factory({profile.profile_id: ('tok', profile)})

    res = await rec_svc.generate_recommendations(
        payload=rec_svc.RecommendationRequest(
            profile_id='prof-test-1',
            include_caution=True,
            include_not_recommended=True,
            limit=20,
        ),
        x_profile_token='tok',
        products_collection=fake_products,
        get_profile_fn=auth_fn,
    )
    by_id = {item.product_id: item for item in res.recommendations}

    # Allergy override: prod_allergen_trap has Limonene -> MUST be not_recommended
    trap = by_id['prod_allergen_trap']
    assert trap.compatibility_tier == 'not_recommended'
    assert trap.score_breakdown.allergy_override_applied is True
    assert trap.score_breakdown.tier_cap_applied == 'allergy_override'
    assert trap.compatibility_score <= 20.0
    assert any('limonene' in a.lower() for a in trap.allergy_alerts)
    assert 'NOT proof' in trap.regulatory_notices.cscp_notice
    assert '2016-02-15' in trap.regulatory_notices.historical_notice

    # Cetyl Alcohol (fatty alcohol) vs Alcohol Denat. (simple drying alcohol)
    cetyl = by_id['prod_barrier_cetyl']
    assert cetyl.compatibility_tier == 'aligned_with_profile'
    assert cetyl.contains_fatty_alcohol is True
    assert cetyl.contains_simple_alcohol is False
    assert cetyl.fatty_alcohol_note is not None
    assert cetyl.rank == 1

    simple_alc = by_id['prod_simple_alc_gel']
    assert simple_alc.contains_simple_alcohol is True
    assert simple_alc.compatibility_tier in {'use_with_caution', 'not_recommended'}
    assert simple_alc.compatibility_score < cetyl.compatibility_score
    assert any('simple/volatile' in r.lower() for r in simple_alc.caution_reasons)

    # Fragrance-free preference caps scented cream
    scented = by_id['prod_scented_cream']
    assert scented.contains_fragrance_markers is True
    assert scented.compatibility_tier in {'use_with_caution', 'not_recommended'}
    assert any('fragrance-free' in r.lower() for r in scented.caution_reasons)


@pytest.mark.anyio
async def test_data_quality_gates_and_verified_vs_ml_separation() -> None:
    fake_products = FakeAsyncProductCollection(_make_sample_products())
    profile = _make_profile(
        skin_type='dry',
        skin_concerns=['dryness'],
        allergies=[],
        fragrance_free=False,
        alcohol_free=False,
    )
    auth_fn = _mock_auth_factory({profile.profile_id: ('tok', profile)})

    res = await rec_svc.generate_recommendations(
        payload=rec_svc.RecommendationRequest(
            profile_id='prof-test-1',
            include_caution=True,
            include_not_recommended=True,
            limit=20,
        ),
        x_profile_token='tok',
        products_collection=fake_products,
        get_profile_fn=auth_fn,
    )
    by_id = {item.product_id: item for item in res.recommendations}

    # Insufficient ingredient data -> insufficient_data tier (never aligned_with_profile)
    insuff = by_id['prod_insufficient']
    assert insuff.compatibility_tier == 'insufficient_data'
    assert insuff.data_quality.insufficient_data_applied is True

    # Unknown ratio > 40% -> capped at use_with_caution regardless of high hydrators
    high_unk = by_id['prod_high_unknown']
    assert high_unk.data_quality.unknown_ratio == 0.50
    assert high_unk.data_quality.unknown_cap_applied is True
    assert high_unk.compatibility_tier == 'use_with_caution'

    # Verified DB functions carry greater weight than ML-estimated functions, kept strictly separate
    verified_prod = by_id['prod_barrier_cetyl']
    ml_prod = by_id['prod_ml_heavy']
    assert verified_prod.verified_ingredient_count > ml_prod.verified_ingredient_count
    assert verified_prod.score_breakdown.skin_type_points > ml_prod.score_breakdown.ml_estimated_bonus_points
    assert verified_prod.compatibility_score > ml_prod.compatibility_score
    assert ml_prod.ml_estimated_functions_present == ['HUMECTANT', 'EMOLLIENT', 'ANTIOXIDANT']
    assert 'SOLVENT' in ml_prod.verified_functions_present
    assert 'HUMECTANT' not in ml_prod.verified_functions_present
    assert any('ML' in reason and 'not a verified' in reason.lower() for reason in ml_prod.positive_reasons)


def test_public_search_and_optional_product_analysis_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_token = 'secret-product-analysis-tok'
    client, _ = _route_client(monkeypatch, token_secret=secret_token)

    with client:
        # Public catalog search by query q
        r_q = client.get('/api/products/search', params={'q': 'Mist', 'limit': 5})
        assert r_q.status_code == 200
        assert r_q.json()['results'][0]['product_id'] == 'prod_ml_heavy'

        # Public catalog search by brand & category without auth
        r_search = client.get('/api/products/search', params={'brand': 'PureDerma', 'category': 'Moisturizer', 'limit': 5})
        assert r_search.status_code == 200
        sdata = r_search.json()
        assert sdata['total_matching'] == 2
        assert sdata['count'] == 2
        # Never returns personalized compatibility scores or profile context publicly
        for prod in sdata['results']:
            assert 'compatibility_score' not in prod
            assert 'compatibility_tier' not in prod
            assert 'profile_context' not in prod

        # Product not found -> 404
        r_missing = client.get('/api/products/obf_missing_999/analysis')
        assert r_missing.status_code == 404

        # Public full ingredient-level analysis without profile
        r_pub = client.get('/api/products/prod_barrier_cetyl/analysis')
        assert r_pub.status_code == 200
        pub_data = r_pub.json()
        assert pub_data['compatibility_assessment'] is None
        assert pub_data['ingredient_analysis']['profile_context'] is None
        assert pub_data['ingredient_analysis']['summary']['database_with_verified_functions'] == 4

        # Token without profile_id -> 422
        r_422 = client.get(
            '/api/products/prod_barrier_cetyl/analysis',
            headers={'X-Profile-Token': secret_token},
        )
        assert r_422.status_code == 422

        # profile_id without token -> 401
        r_401 = client.get('/api/products/prod_barrier_cetyl/analysis', params={'profile_id': 'prof-test-1'})
        assert r_401.status_code == 401

        # Invalid token -> 403
        r_403 = client.get(
            '/api/products/prod_barrier_cetyl/analysis',
            params={'profile_id': 'prof-test-1'},
            headers={'X-Profile-Token': 'wrong-token'},
        )
        assert r_403.status_code == 403

        # Nonexistent profile -> 404
        r_404 = client.get(
            '/api/products/prod_barrier_cetyl/analysis',
            params={'profile_id': 'missing-profile'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_404.status_code == 404

        # Authorized profile analysis -> includes compatibility_assessment + ingredient profile_alerts
        r_auth = client.get(
            '/api/products/prod_barrier_cetyl/analysis',
            params={'profile_id': 'prof-test-1'},
            headers={'X-Profile-Token': secret_token},
        )
        assert r_auth.status_code == 200
        auth_data = r_auth.json()
        assert auth_data['compatibility_assessment'] is not None
        assert auth_data['compatibility_assessment']['compatibility_tier'] == 'aligned_with_profile'
        assert auth_data['ingredient_analysis']['profile_context']['profile_id'] == 'prof-test-1'
        assert secret_token not in r_auth.text


def test_live_atlas_products_catalog_and_openapi_registration() -> None:
    """Read-only integration check against live MongoDB Atlas products collection and FastAPI routes."""
    with TestClient(app) as client:
        schema = client.get('/openapi.json').json()
        paths = schema.get('paths', {})
        assert '/api/recommendations' in paths
        assert '/api/products/search' in paths
        assert '/api/products/{product_id}/analysis' in paths
        assert '/api/health' in paths
        assert '/api/ingredients/analyze' in paths

        r_search = client.get('/api/products/search', params={'category': 'Moisturizer', 'limit': 3})
        assert r_search.status_code == 200
        payload = r_search.json()
        assert payload['total_matching'] > 0
        assert len(payload['results']) == 3

        sample_id = payload['results'][0]['product_id']
        r_analysis = client.get(f'/api/products/{sample_id}/analysis')
        assert r_analysis.status_code == 200
        adata = r_analysis.json()
        assert adata['product']['product_id'] == sample_id
        assert adata['compatibility_assessment'] is None
        assert adata['ingredient_analysis']['summary']['total_submitted'] >= 3
