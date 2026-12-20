"""
Unit and integration tests for Phase 2.4 Ingredient Intelligence API.

Covers all 21 required parsing, lookup, ML fallback, regulatory/CSCP notice,
profile authorization/rule matching, security projection, and validation cases.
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
from app.schemas.ingredient import IngredientAnalyzeResponse, IngredientSearchResponse
from app.schemas.profile import AdditionalPreferences, SkinProfileResponse
from app.services import ingredient_intelligence_service as svc
from app.services import profile_service


SAMPLE_DOCS: dict[str, dict[str, Any]] = {
    'aqua': {
        '_id': 'secret-mongo-object-id-1',
        'normalized_name': 'aqua',
        'inci_name': 'AQUA',
        'verified_synonyms': ['water'],
        'related_terms': [],
        'cas_numbers': ['7732-18-5'],
        'malformed_cas_values': [],
        'source_rows': [{'source_file': 'COSING_Inventory.csv', 'row_number': 1}],
        'functions': ['SOLVENT'],
        'descriptions': ['Aqua is water.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {
            'cosing_snapshot_date': '2016-02-15',
            'cosing_disclaimer': svc.HISTORICAL_COSING_NOTICE,
        },
    },
    'glycerin': {
        '_id': 'secret-mongo-object-id-2',
        'normalized_name': 'glycerin',
        'inci_name': 'GLYCERIN',
        'verified_synonyms': ['glycerine', 'glycerol'],
        'related_terms': [],
        'cas_numbers': ['56-81-5'],
        'functions': ['HUMECTANT', 'SKIN PROTECTING'],
        'descriptions': ['Glycerol.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'tocopherol': {
        '_id': 'secret-mongo-object-id-3',
        'normalized_name': 'tocopherol',
        'inci_name': 'TOCOPHEROL',
        'verified_synonyms': [],
        'related_terms': [
            {
                'term': 'tocopheryl acetate',
                'relationship': 'ester_derivative',
                'note': 'Chemically distinct ester form.',
            }
        ],
        'cas_numbers': ['59-02-9'],
        'functions': ['ANTIOXIDANT', 'SKIN CONDITIONING'],
        'descriptions': ['Vitamin E alcohol form.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'tocopheryl acetate': {
        '_id': 'secret-mongo-object-id-4',
        'normalized_name': 'tocopheryl acetate',
        'inci_name': 'TOCOPHERYL ACETATE',
        'verified_synonyms': [],
        'related_terms': [
            {
                'term': 'tocopherol',
                'relationship': 'parent_compound',
                'note': 'Parent vitamin E alcohol form.',
            }
        ],
        'cas_numbers': ['7695-91-2'],
        'functions': ['ANTIOXIDANT'],
        'descriptions': ['Acetic acid ester of tocopherol.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'phenoxyethanol': {
        '_id': 'secret-mongo-object-id-5',
        'normalized_name': 'phenoxyethanol',
        'inci_name': 'PHENOXYETHANOL',
        'verified_synonyms': ['2-phenoxyethanol'],
        'related_terms': [],
        'cas_numbers': ['122-99-6'],
        'functions': ['PRESERVATIVE'],
        'descriptions': ['2-Phenoxyethanol.'],
        'restrictions': ['V/29'],
        'historical_regulatory_refs': [
            {
                'annex': 'Annex V',
                'annex_description': 'Allowed preservatives (2016 snapshot)',
                'reference_number': '29',
                'chemical_name': '2 -Phenoxyethanol',
                'glossary_name': 'PHENOXYETHANOL',
                'max_concentration': '1.0%',
                'conditions_and_warnings': None,
                'product_type_body_parts': None,
                'regulation': '(EC) No 1223/2009',
                'cmr': None,
                'is_historical_snapshot': True,
                'snapshot_date': '2016-02-15',
            }
        ],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)', 'EU CosIng v2 Annex V'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'amyl nitrite': {
        '_id': 'secret-mongo-object-id-6',
        'normalized_name': 'amyl nitrite',
        'inci_name': 'Amyl nitrite',
        'verified_synonyms': [],
        'related_terms': [],
        'cas_numbers': ['110-46-3'],
        'functions': [],
        'descriptions': [],
        'restrictions': [],
        'historical_regulatory_refs': [
            {
                'annex': 'Annex II',
                'annex_description': 'Prohibited substances (2016 snapshot)',
                'reference_number': '2',
                'chemical_name': 'Amyl nitrite',
                'is_historical_snapshot': True,
                'snapshot_date': '2016-02-15',
            }
        ],
        'cscp_hazard_reference': {
            'reported_in_cscp': True,
            'reported_chemical_name': 'Amyl nitrite test substance',
            'report_count': 4,
            'active_report_count': 2,
            'primary_categories': ['Skin Care Products'],
            'source_citation': 'California Safe Cosmetics Program, CDPH.',
            'safety_disclaimer': svc.CSCP_ABSENCE_DISCLAIMER,
        },
        'sources': ['EU CosIng v2 Annex II (2016-02-15 snapshot)', 'CSCP'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'alcohol denat.': {
        '_id': 'secret-mongo-object-id-7',
        'normalized_name': 'alcohol denat.',
        'inci_name': 'ALCOHOL DENAT.',
        'verified_synonyms': ['denatured alcohol'],
        'related_terms': [],
        'cas_numbers': ['64-17-5'],
        'functions': ['ANTIFOAMING', 'ASTRINGENT', 'MASKING', 'SOLVENT'],
        'descriptions': ['Denatured ethyl alcohol.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'cetyl alcohol': {
        '_id': 'secret-mongo-object-id-8',
        'normalized_name': 'cetyl alcohol',
        'inci_name': 'CETYL ALCOHOL',
        'verified_synonyms': ['alcohol cetylicus'],
        'related_terms': [],
        'cas_numbers': ['36653-82-4'],
        'functions': ['EMOLLIENT', 'EMULSIFYING', 'VISCOSITY CONTROLLING'],
        'descriptions': ['Hexadecan-1-ol (fatty alcohol).'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    'parfum': {
        '_id': 'secret-mongo-object-id-9',
        'normalized_name': 'parfum',
        'inci_name': 'PARFUM',
        'verified_synonyms': ['fragrance'],
        'related_terms': [],
        'cas_numbers': [],
        'functions': ['DEODORANT', 'MASKING', 'PERFUMING'],
        'descriptions': ['Fragrance composition.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
    '1,2-hexanediol': {
        '_id': 'secret-mongo-object-id-10',
        'normalized_name': '1,2-hexanediol',
        'inci_name': '1,2-HEXANEDIOL',
        'verified_synonyms': [],
        'related_terms': [],
        'cas_numbers': ['6920-22-5'],
        'functions': ['HUMECTANT', 'SOLVENT'],
        'descriptions': ['1,2-Dihydroxyhexane.'],
        'restrictions': [],
        'historical_regulatory_refs': [],
        'cscp_hazard_reference': None,
        'sources': ['EU CosIng v2 Inventory (2016-02-15 snapshot)'],
        'metadata': {'cosing_snapshot_date': '2016-02-15'},
    },
}


class _FakeAsyncCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._index = 0

    def limit(self, count: int) -> '_FakeAsyncCursor':
        self._docs = self._docs[:count]
        return self

    def __aiter__(self) -> '_FakeAsyncCursor':
        self._index = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._index >= len(self._docs):
            raise StopAsyncIteration
        item = self._docs[self._index]
        self._index += 1
        return item


def _apply_projection(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    if not projection:
        return dict(doc)
    include_keys = {k for k, v in projection.items() if v == 1}
    return {k: v for k, v in doc.items() if k in include_keys}


def _matches_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    if '$or' in query:
        return any(_matches_filter(doc, sub) for sub in query['$or'])
    for field, condition in query.items():
        val = doc.get(field)
        if isinstance(condition, dict):
            if '$in' in condition:
                if val not in condition['$in']:
                    return False
            elif '$regex' in condition:
                pat = condition['$regex']
                if not isinstance(val, str) or not re.search(pat, val):
                    return False
        else:
            if isinstance(val, list):
                if condition not in val:
                    return False
            elif val != condition:
                return False
    return True


class FakeIngredientsCollection:
    """Strictly read-only in-memory stand-in for MongoDB ingredients collection."""

    def __init__(self, docs: dict[str, dict[str, Any]] | None = None) -> None:
        self._docs = list((docs or SAMPLE_DOCS).values())

    async def find_one(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> dict[str, Any] | None:
        for doc in self._docs:
            if _matches_filter(doc, query):
                return _apply_projection(doc, projection)
        return None

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> _FakeAsyncCursor:
        matched = [
            _apply_projection(doc, projection)
            for doc in self._docs
            if _matches_filter(doc, query)
        ]
        return _FakeAsyncCursor(matched)


class FakeClassifier:
    """Deterministic stand-in classifier for fast unit tests."""

    def predict_ingredient(self, raw_name: str, **_kwargs: Any) -> dict[str, Any]:
        return {
            'input_name': raw_name,
            'normalized_name': raw_name.strip().lower(),
            'prediction_source': 'estimated_ml_prediction',
            'predicted_functions': ['SKIN CONDITIONING'],
            'function_details': [
                {
                    'function': 'SKIN CONDITIONING',
                    'decision_score': 0.8123,
                    'threshold': 0.45,
                    'above_threshold': True,
                    'top_contributing_features': [
                        {'feature': 'char_tfidf__ide', 'contribution': 0.421}
                    ],
                }
            ],
            'below_threshold_candidates': [
                {'function': 'HUMECTANT', 'decision_score': 0.51, 'threshold': 0.725}
            ],
            'disclaimer': 'Mocked ML disclaimer',
        }


def _mock_profile(
    *,
    profile_id: str = 'prof-123',
    skin_type: str = 'sensitive',
    concerns: list[str] | None = None,
    allergies: list[str] | None = None,
    fragrance_free: bool = True,
    alcohol_free: bool = True,
) -> SkinProfileResponse:
    now = datetime.now(timezone.utc)
    return SkinProfileResponse(
        profile_id=profile_id,
        skin_type=skin_type,
        skin_concerns=concerns or ['dryness & flaking', 'redness & sensitivity'],
        allergies=allergies or ['phenoxyethanol'],
        preferred_products=['Gentle Barrier Cream'],
        additional_preferences=AdditionalPreferences(
            fragrance_free=fragrance_free,
            alcohol_free=alcohol_free,
            notes='',
        ),
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def unit_client(monkeypatch: pytest.MonkeyPatch):
    """FastAPI TestClient wired with fake read-only collection & classifier (no Atlas calls)."""
    fake_col = FakeIngredientsCollection()
    fake_clf = FakeClassifier()
    valid_profile = _mock_profile()

    async def fake_get_profile(profile_id: str, profile_token: str | None) -> SkinProfileResponse:
        if not profile_token or not profile_token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Profile access token is required in the X-Profile-Token header.',
            )
        if profile_id != valid_profile.profile_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Skin profile not found.',
            )
        if profile_token != 'valid-secret-token':
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Not authorized to access this skin profile.',
            )
        return valid_profile

    async def _noop() -> None:
        return None

    monkeypatch.setattr(app_main, 'connect_to_mongo', _noop)
    monkeypatch.setattr(app_main, 'ensure_indexes', _noop)
    monkeypatch.setattr(app_main, 'close_mongo_connection', _noop)
    monkeypatch.setattr(svc, '_get_ingredients_collection', lambda: fake_col)
    monkeypatch.setattr(svc, 'get_classifier_service', lambda: fake_clf)
    monkeypatch.setattr(profile_service, 'get_profile', fake_get_profile)
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client


def test_comma_semicolon_newline_and_list_parsing(unit_client: TestClient) -> None:
    """Covers scenarios 1, 2, 3, 4, and 5 (delimiters, bullets/numbers, duplicates)."""
    # 1. Comma-separated preserving digit commas in 1,2-Hexanediol
    r1 = unit_client.post(
        '/api/ingredients/analyze',
        json={'ingredients_text': 'Aqua, 1,2-Hexanediol, Glycerin'},
    )
    assert r1.status_code == 200
    names1 = [item['original_name'] for item in r1.json()['ingredients']]
    assert names1 == ['Aqua', '1,2-Hexanediol', 'Glycerin']

    # 2. Semicolon-separated
    r2 = unit_client.post(
        '/api/ingredients/analyze',
        json={'ingredients_text': 'Aqua; Glycerin; Tocopherol'},
    )
    assert r2.status_code == 200
    assert [i['normalized_name'] for i in r2.json()['ingredients']] == [
        'aqua',
        'glycerin',
        'tocopherol',
    ]

    # 3. Newline-separated
    r3 = unit_client.post(
        '/api/ingredients/analyze',
        json={'ingredients_text': 'Aqua\nGlycerin\r\nPhenoxyethanol'},
    )
    assert r3.status_code == 200
    assert [i['position'] for i in r3.json()['ingredients']] == [1, 2, 3]

    # 4. Numbered and bulleted list + 5. Duplicate handling preserving positions
    r4 = unit_client.post(
        '/api/ingredients/analyze',
        json={
            'ingredients_text': '1. Aqua\n2) Glycerin\n- Tocopherol\n* Cetyl Alcohol\n• aqua'
        },
    )
    assert r4.status_code == 200
    body4 = r4.json()
    assert body4['summary']['total_submitted'] == 5
    assert body4['summary']['unique_ingredients'] == 4
    assert body4['summary']['duplicate_mentions'] == 1
    last = body4['ingredients'][4]
    assert last['position'] == 5
    assert last['original_name'] == 'aqua'
    assert last['is_duplicate'] is True
    assert last['duplicate_of_position'] == 1
    assert last['occurrence_count'] == 2


def test_lookups_synonyms_distinct_chemicals_and_ml_fallback(unit_client: TestClient) -> None:
    """Covers scenarios 6, 7, 8, 9, 10, 11, 12, and 13."""
    res = unit_client.post(
        '/api/ingredients/analyze',
        json={
            'product_name': 'Barrier Serum',
            'category': 'Serum',
            'ingredients_text': (
                'Glycerin, Water, Tocopherol, Tocopheryl Acetate, '
                'Phenoxyethanol, Amyl Nitrite, Totally Unknown Peptide X99'
            ),
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    IngredientAnalyzeResponse.model_validate(payload)  # Scenario 21 schema validation

    by_orig = {item['original_name']: item for item in payload['ingredients']}

    # 6. Exact DB lookup
    gly = by_orig['Glycerin']
    assert gly['lookup_status'] == 'database_matched_with_functions'
    assert gly['matched_by'] == 'exact_normalized_name'
    assert gly['verified_functions']['source'] == 'database_verified'
    assert 'HUMECTANT' in gly['verified_functions']['functions']
    assert gly['ml_prediction'] is None

    # 7. Verified synonym lookup ('Water' -> 'aqua')
    wat = by_orig['Water']
    assert wat['matched_by'] == 'verified_synonym'
    assert wat['matched_normalized_name'] == 'aqua'
    assert wat['verified_functions']['functions'] == ['SOLVENT']

    # 8. Chemically distinct records stay separate
    toco = by_orig['Tocopherol']
    toco_ac = by_orig['Tocopheryl Acetate']
    assert toco['matched_normalized_name'] == 'tocopherol'
    assert toco_ac['matched_normalized_name'] == 'tocopheryl acetate'
    assert toco['verified_functions']['functions'] == ['ANTIOXIDANT', 'SKIN CONDITIONING']
    assert toco_ac['verified_functions']['functions'] == ['ANTIOXIDANT']
    assert any(r['term'] == 'tocopheryl acetate' for r in toco['related_terms'])

    # 9 & 10. Unknown ingredient -> stays unknown in DB & triggers ML fallback
    unk = by_orig['Totally Unknown Peptide X99']
    assert unk['lookup_status'] == 'not_in_database'
    assert unk['verified_functions'] is None
    assert 'Totally Unknown Peptide X99' in payload['unknown_ingredients']
    assert unk['ml_prediction'] is not None
    assert unk['ml_prediction']['triggered_reason'] == 'not_found_in_database'
    assert unk['ml_prediction']['model_name'] == 'COSMOSENSE-INCI-MultiLabel-Function-Classifier'
    assert 'not calibrated probabilities' in unk['ml_prediction']['score_explanation'].lower()
    assert unk['ml_prediction']['function_details'][0]['top_contributing_features']

    # 11. Matched DB record with empty functions triggers ML fallback cleanly
    amyl = by_orig['Amyl Nitrite']
    assert amyl['lookup_status'] == 'database_matched_no_functions'
    assert amyl['verified_functions'] is None
    assert amyl['ml_prediction']['triggered_reason'] == 'database_record_missing_functions'

    # 12. Historical CosIng Annex V & Annex II references with 2016-02-15 notice
    phen = by_orig['Phenoxyethanol']
    assert phen['historical_cosing_regulatory']['snapshot_date'] == '2016-02-15'
    assert '2016-02-15' in phen['historical_cosing_regulatory']['notice']
    assert phen['historical_cosing_regulatory']['annex_references'][0]['annex'] == 'Annex V'

    # 13. Separate CSCP notice vs absence-disclaimer
    assert amyl['cscp_notice']['reported_in_cscp'] is True
    assert 'California Safe Cosmetics Program' in amyl['cscp_notice']['notice']
    assert gly['cscp_notice']['reported_in_cscp'] is False
    assert 'NOT proof of safety' in gly['cscp_notice']['absence_disclaimer']


def test_profile_auth_and_rule_matching(unit_client: TestClient) -> None:
    """Covers scenarios 14, 15, 16, 17, 18, and 19."""
    body = {'ingredients_text': 'Phenoxyethanol, Parfum, Alcohol Denat, Cetyl Alcohol, Glycerin'}

    # 14a. profile_id without X-Profile-Token -> 401
    r_no_tok = unit_client.post('/api/ingredients/analyze', json={**body, 'profile_id': 'prof-123'})
    assert r_no_tok.status_code == 401

    # 14b. X-Profile-Token without profile_id -> 422
    r_no_id = unit_client.post(
        '/api/ingredients/analyze',
        json=body,
        headers={'X-Profile-Token': 'valid-secret-token'},
    )
    assert r_no_id.status_code == 422

    # 15a. Wrong token -> 403
    r_bad_tok = unit_client.post(
        '/api/ingredients/analyze',
        json={**body, 'profile_id': 'prof-123'},
        headers={'X-Profile-Token': 'wrong-token'},
    )
    assert r_bad_tok.status_code == 403

    # 15b. Missing profile -> 404
    r_not_found = unit_client.post(
        '/api/ingredients/analyze',
        json={**body, 'profile_id': 'nonexistent-id'},
        headers={'X-Profile-Token': 'valid-secret-token'},
    )
    assert r_not_found.status_code == 404

    # 16. Valid ownership -> rule-based profile alerts & no leaked secret fields
    r_ok = unit_client.post(
        '/api/ingredients/analyze',
        json={**body, 'profile_id': 'prof-123'},
        headers={'X-Profile-Token': 'valid-secret-token'},
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    IngredientAnalyzeResponse.model_validate(data)
    raw_dump = r_ok.text
    assert 'owner_token_hash' not in raw_dump
    assert 'valid-secret-token' not in raw_dump
    assert data['profile_context']['profile_id'] == 'prof-123'

    by_name = {item['original_name']: item for item in data['ingredients']}

    # 17. Allergy matching (Phenoxyethanol)
    phen_cats = {a['category']: a for a in by_name['Phenoxyethanol']['profile_matches']}
    assert 'allergy_match' in phen_cats
    assert phen_cats['allergy_match']['method'] == 'rule_based_profile_matching'

    # 18. Fragrance-free preference (Parfum)
    parf_cats = {a['category']: a for a in by_name['Parfum']['profile_matches']}
    assert 'fragrance_preference' in parf_cats
    assert parf_cats['fragrance_preference']['severity'] == 'caution'

    # 19. Simple alcohol vs fatty alcohol distinction
    alc_denat_alerts = {a['category']: a for a in by_name['Alcohol Denat']['profile_matches']}
    assert alc_denat_alerts['alcohol_preference']['severity'] == 'caution'
    assert 'simple/volatile alcohol' in alc_denat_alerts['alcohol_preference']['explanation'].lower()

    cetyl_alerts = {a['category']: a for a in by_name['Cetyl Alcohol']['profile_matches']}
    assert cetyl_alerts['alcohol_preference']['severity'] == 'info'
    assert 'fatty alcohol' in cetyl_alerts['alcohol_preference']['explanation'].lower()


def test_validation_and_search_public_fields(unit_client: TestClient) -> None:
    """Covers scenarios 20 and 21 plus approved public fields on GET /api/ingredients/search."""
    # Empty body
    assert unit_client.post('/api/ingredients/analyze', json={}).status_code == 422
    # Punctuation only
    assert (
        unit_client.post('/api/ingredients/analyze', json={'ingredients_text': ',,, ;;; ---'}).status_code
        == 422
    )
    # Blank profile_id
    assert (
        unit_client.post(
            '/api/ingredients/analyze',
            json={'ingredients_text': 'Aqua', 'profile_id': '   '},
        ).status_code
        == 422
    )
    # Unknown extra field
    assert (
        unit_client.post(
            '/api/ingredients/analyze',
            json={'ingredients_text': 'Aqua', 'unexpected': True},
        ).status_code
        == 422
    )
    # Single entry > 300 chars
    assert (
        unit_client.post(
            '/api/ingredients/analyze',
            json={'ingredients_text': 'a' * 305},
        ).status_code
        == 422
    )

    # Search endpoint returns only approved public fields
    search_res = unit_client.get('/api/ingredients/search', params={'q': 'aqua', 'limit': 5})
    assert search_res.status_code == 200
    s_json = search_res.json()
    IngredientSearchResponse.model_validate(s_json)
    assert s_json['count'] >= 1
    first = s_json['results'][0]
    assert first['normalized_name'] == 'aqua'
    assert '_id' not in first
    assert 'source_rows' not in first
    assert 'malformed_cas_values' not in first


def test_live_atlas_ingredients_analyze_and_search_readonly() -> None:
    """
    Live read-only integration test against MongoDB Atlas + real IngredientClassifierService.
    Does not write, update, or delete any database records.
    """
    with TestClient(app) as client:
        analyze_res = client.post(
            '/api/ingredients/analyze',
            json={
                'product_name': 'Readonly Verification Fluid',
                'category': 'Serum',
                'ingredients_text': (
                    'Water, Glycerin, Tocopherol, Tocopheryl Acetate, '
                    'Phenoxyethanol, Alcohol Denat, Cetyl Alcohol, Unknownpeptide999'
                ),
            },
        )
        assert analyze_res.status_code == 200, analyze_res.text
        body = analyze_res.json()
        IngredientAnalyzeResponse.model_validate(body)

        by_orig = {item['original_name']: item for item in body['ingredients']}
        assert by_orig['Water']['matched_normalized_name'] == 'aqua'
        assert by_orig['Water']['matched_by'] == 'verified_synonym'
        assert by_orig['Tocopherol']['matched_normalized_name'] == 'tocopherol'
        assert by_orig['Tocopheryl Acetate']['matched_normalized_name'] == 'tocopheryl acetate'
        assert by_orig['Alcohol Denat']['matched_normalized_name'] == 'alcohol denat.'
        assert by_orig['Phenoxyethanol']['historical_cosing_regulatory']['annex_references']
        assert by_orig['Unknownpeptide999']['lookup_status'] == 'not_in_database'
        assert by_orig['Unknownpeptide999']['ml_prediction']['prediction_source'] == 'estimated_ml_prediction'

        search_res = client.get('/api/ingredients/search', params={'q': 'tocopherol', 'limit': 5})
        assert search_res.status_code == 200, search_res.text
        search_body = search_res.json()
        IngredientSearchResponse.model_validate(search_body)
        assert any(r['normalized_name'] == 'tocopherol' for r in search_body['results'])
        for rec in search_body['results']:
            assert '_id' not in rec
            assert 'source_rows' not in rec
