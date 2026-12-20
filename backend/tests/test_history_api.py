"""
Tests for Stage E.2 Recommendation & Analysis History API (`/api/history`)
and profile deletion cascade cleanup against MongoDB Atlas.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from pymongo import MongoClient
import pytest

from app import main as app_main
from app.config import settings
from app.main import app
from app.schemas.profile import AdditionalPreferences, SkinProfileResponse
from app.services import history_service as hist_svc


def _matches_query(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for field, cond in query.items():
        val = doc.get(field)
        if isinstance(cond, dict) and '$in' in cond:
            if val not in cond['$in']:
                return False
        elif val != cond:
            return False
    return True


def _project_doc(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    if not projection:
        return dict(doc)
    exclude = {k for k, v in projection.items() if v == 0}
    include = {k for k, v in projection.items() if v == 1}
    if include:
        return {k: v for k, v in doc.items() if k in include and k not in exclude}
    return {k: v for k, v in doc.items() if k not in exclude}


class _FakeDeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class _FakeHistoryCursor:
    def __init__(
        self,
        docs: list[dict[str, Any]],
        projection: dict[str, int] | None = None,
    ) -> None:
        self._docs = list(docs)
        self._projection = projection
        self._idx = 0

    def sort(self, key_spec: list[tuple[str, int]]) -> '_FakeHistoryCursor':
        for field, direction in reversed(key_spec):
            self._docs.sort(key=lambda d: d.get(field), reverse=(direction < 0))
        return self

    def skip(self, count: int) -> '_FakeHistoryCursor':
        self._docs = self._docs[count:]
        return self

    def limit(self, count: int) -> '_FakeHistoryCursor':
        self._docs = self._docs[:count]
        return self

    def __aiter__(self) -> '_FakeHistoryCursor':
        self._idx = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._idx >= len(self._docs):
            raise StopAsyncIteration
        item = _project_doc(self._docs[self._idx], self._projection)
        self._idx += 1
        return item


class FakeHistoryCollection:
    def __init__(self) -> None:
        self._docs: list[dict[str, Any]] = []
        self._seq = 0

    async def insert_one(self, doc: dict[str, Any]) -> None:
        self._seq += 1
        stored = dict(doc)
        stored['_id'] = self._seq
        self._docs.append(stored)

    async def count_documents(self, query: dict[str, Any]) -> int:
        return sum(1 for d in self._docs if _matches_query(d, query))

    async def find_one(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> dict[str, Any] | None:
        for d in self._docs:
            if _matches_query(d, query):
                return _project_doc(d, projection)
        return None

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, int] | None = None,
    ) -> _FakeHistoryCursor:
        matched = [dict(d) for d in self._docs if _matches_query(d, query)]
        return _FakeHistoryCursor(matched, projection=projection)

    async def delete_one(self, query: dict[str, Any]) -> _FakeDeleteResult:
        for idx, d in enumerate(self._docs):
            if _matches_query(d, query):
                del self._docs[idx]
                return _FakeDeleteResult(1)
        return _FakeDeleteResult(0)

    async def delete_many(self, query: dict[str, Any]) -> _FakeDeleteResult:
        before = len(self._docs)
        self._docs = [d for d in self._docs if not _matches_query(d, query)]
        return _FakeDeleteResult(before - len(self._docs))


def _make_profile(profile_id: str) -> SkinProfileResponse:
    now = datetime.now(timezone.utc)
    return SkinProfileResponse(
        profile_id=profile_id,
        skin_type='dry',
        skin_concerns=['dryness'],
        allergies=['limonene'],
        preferred_products=[],
        additional_preferences=AdditionalPreferences(fragrance_free=True, alcohol_free=True),
        created_at=now,
        updated_at=now,
    )


def _sample_ingredient_payload(profile_id: str, title: str = 'Barrier Cream INCI Check') -> dict[str, Any]:
    return {
        'profile_id': profile_id,
        'entry_type': 'ingredient_analysis',
        'title': title,
        'ingredient_analysis': {
            'product_name': 'Barrier Cream',
            'category': 'Moisturizer',
            'total_submitted': 3,
            'unique_ingredients': 3,
            'database_matched': 2,
            'database_with_verified_functions': 2,
            'ml_fallback_used': 1,
            'unknown_ingredients_count': 1,
            'historical_annex_matches': 0,
            'cscp_reported_matches': 0,
            'profile_alert_count': 0,
            'allergy_alert_count': 0,
            'ingredient_preview': ['Aqua', 'Glycerin', 'NovelLipid'],
            'unknown_ingredients': ['NovelLipid'],
            'verified_ingredients': [
                {'normalized_name': 'aqua', 'functions': ['SOLVENT'], 'historical_annexes': [], 'reported_in_cscp': False},
                {'normalized_name': 'glycerin', 'functions': ['HUMECTANT'], 'historical_annexes': [], 'reported_in_cscp': False},
            ],
            'ml_estimated_ingredients': [
                {'normalized_name': 'novellipid', 'triggered_reason': 'not_found_in_database', 'predicted_functions': ['EMOLLIENT']},
            ],
            'profile_alerts': [],
        },
    }


def _sample_recommendation_payload(profile_id: str) -> dict[str, Any]:
    return {
        'profile_id': profile_id,
        'entry_type': 'recommendation',
        'title': 'Moisturizer Recommendations (Dry Profile)',
        'recommendation': {
            'category_filter': 'Moisturizer',
            'search_query': None,
            'limit': 10,
            'include_caution': True,
            'include_not_recommended': False,
            'total_products_evaluated': 851,
            'matching_candidates_count': 495,
            'tier_counts': {
                'aligned_with_profile': 7,
                'use_with_caution': 488,
                'not_recommended': 356,
                'insufficient_data': 0,
            },
            'top_products': [
                {
                    'rank': 1,
                    'product_id': 'obf_4305615918082',
                    'product_name': 'Liquid Moisturizer',
                    'brand': 'Isana',
                    'category': 'Moisturizer',
                    'compatibility_tier': 'aligned_with_profile',
                    'compatibility_score': 97.5,
                    'verified_ingredient_count': 27,
                    'ml_estimated_ingredient_count': 1,
                    'unknown_ingredient_count': 1,
                    'unknown_ratio': 0.0357,
                    'verified_functions_sample': ['HUMECTANT', 'EMOLLIENT'],
                    'ml_estimated_functions_sample': ['DENATURANT'],
                    'positive_reasons': ['Matches fragrance-free preference.'],
                    'caution_reasons': [],
                    'allergy_alerts': [],
                    'has_historical_annex_refs': True,
                    'annex_summary': ['Annex V'],
                    'has_cscp_reports': False,
                }
            ],
        },
    }


def _sample_comparison_payload(profile_id: str) -> dict[str, Any]:
    return {
        'profile_id': profile_id,
        'entry_type': 'product_comparison',
        'title': 'Compared 2 Moisturizers',
        'product_comparison': {
            'compared_count': 2,
            'product_ids': ['obf_1', 'obf_2'],
            'shared_all_count': 2,
            'shared_partial_count': 0,
            'shared_ingredient_names': ['aqua', 'glycerin'],
            'products': [
                {
                    'product_id': 'obf_1',
                    'product_name': 'Calm Barrier Cream',
                    'brand': 'BrandA',
                    'category': 'Moisturizer',
                    'ingredient_count': 5,
                    'verified_ingredient_count': 5,
                    'ml_fallback_count': 0,
                    'unknown_ingredient_count': 0,
                    'unknown_ratio': 0.0,
                    'contains_fragrance_markers': False,
                    'contains_simple_alcohol': False,
                    'contains_fatty_alcohol': True,
                    'has_historical_annex_refs': False,
                    'annex_summary': [],
                    'has_cscp_reports': False,
                    'verified_functions_present': ['HUMECTANT', 'EMOLLIENT'],
                    'ml_estimated_functions_present': [],
                    'compatibility_tier': 'aligned_with_profile',
                    'compatibility_score': 88.0,
                },
                {
                    'product_id': 'obf_2',
                    'product_name': 'Fresh Lotion',
                    'brand': 'BrandB',
                    'category': 'Moisturizer',
                    'ingredient_count': 6,
                    'verified_ingredient_count': 4,
                    'ml_fallback_count': 2,
                    'unknown_ingredient_count': 2,
                    'unknown_ratio': 0.3333,
                    'contains_fragrance_markers': True,
                    'contains_simple_alcohol': True,
                    'contains_fatty_alcohol': False,
                    'has_historical_annex_refs': True,
                    'annex_summary': ['Annex III'],
                    'has_cscp_reports': True,
                    'verified_functions_present': ['HUMECTANT'],
                    'ml_estimated_functions_present': ['EMOLLIENT'],
                    'compatibility_tier': 'use_with_caution',
                    'compatibility_score': 52.0,
                },
            ],
        },
    }


def _build_client(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, FakeHistoryCollection]:
    fake_col = FakeHistoryCollection()
    tokens = {
        'prof-alpha': ('alpha-secret-token-111', _make_profile('prof-alpha')),
        'prof-beta': ('beta-secret-token-222', _make_profile('prof-beta')),
    }

    async def _auth(profile_id: str, x_profile_token: str | None) -> SkinProfileResponse:
        if not x_profile_token or not x_profile_token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Profile access token is required in the X-Profile-Token header.',
            )
        entry = tokens.get(profile_id)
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

    async def _noop() -> None:
        return None

    monkeypatch.setattr(app_main, 'connect_to_mongo', _noop)
    monkeypatch.setattr(app_main, 'ensure_indexes', _noop)
    monkeypatch.setattr(app_main, 'close_mongo_connection', _noop)
    monkeypatch.setattr(hist_svc, '_get_history_collection', lambda: fake_col)
    monkeypatch.setattr(hist_svc.profile_service, 'get_profile', _auth)

    return TestClient(app), fake_col


def test_history_crud_types_ttl_provenance_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    client, fake_col = _build_client(monkeypatch)
    headers_a = {'X-Profile-Token': 'alpha-secret-token-111'}

    with client:
        # 1. Create all 3 supported history types
        r1 = client.post('/api/history', json=_sample_ingredient_payload('prof-alpha'), headers=headers_a)
        assert r1.status_code == 201, r1.text
        d1 = r1.json()
        assert d1['entry_type'] == 'ingredient_analysis'
        assert d1['provenance']['cosing_snapshot_date'] == '2016-02-15'
        assert d1['provenance']['ml_model_version']
        created_dt = datetime.fromisoformat(d1['created_at'])
        expires_dt = datetime.fromisoformat(d1['expires_at'])
        assert expires_dt - created_dt >= timedelta(days=89)

        r2 = client.post('/api/history', json=_sample_recommendation_payload('prof-alpha'), headers=headers_a)
        assert r2.status_code == 201, r2.text

        r3 = client.post('/api/history', json=_sample_comparison_payload('prof-alpha'), headers=headers_a)
        assert r3.status_code == 201, r3.text

        # Ensure zero secret/token/_id fields leaked in responses or stored documents
        for resp in (r1, r2, r3):
            assert 'alpha-secret-token' not in resp.text
            assert 'owner_token_hash' not in resp.text
            assert '"_id"' not in resp.text
        for stored in fake_col._docs:
            assert 'alpha-secret-token' not in str(stored)
            assert 'owner_token_hash' not in stored

        # 2. List newest first + filter by entry_type
        list_res = client.get('/api/history', params={'profile_id': 'prof-alpha', 'limit': 10}, headers=headers_a)
        assert list_res.status_code == 200
        lbody = list_res.json()
        assert lbody['total_count'] == 3
        assert lbody['max_records_per_profile'] == 50
        assert lbody['retention_days'] == 90
        assert [item['entry_type'] for item in lbody['items']] == [
            'product_comparison',
            'recommendation',
            'ingredient_analysis',
        ]

        rec_only = client.get(
            '/api/history',
            params={'profile_id': 'prof-alpha', 'entry_type': 'recommendation'},
            headers=headers_a,
        )
        assert rec_only.status_code == 200
        assert rec_only.json()['total_count'] == 1
        assert rec_only.json()['items'][0]['history_id'] == r2.json()['history_id']

        # 3. Get single item detail
        detail_res = client.get(
            f"/api/history/{d1['history_id']}",
            params={'profile_id': 'prof-alpha'},
            headers=headers_a,
        )
        assert detail_res.status_code == 200
        assert detail_res.json()['ingredient_analysis']['verified_ingredients'][0]['normalized_name'] == 'aqua'
        assert detail_res.json()['ingredient_analysis']['ml_estimated_ingredients'][0]['predicted_functions'] == ['EMOLLIENT']

        # 4. Invalid history types & malformed extra payloads -> 422
        assert client.post(
            '/api/history',
            json={'profile_id': 'prof-alpha', 'entry_type': 'ocr_scan', 'title': 'Bad'},
            headers=headers_a,
        ).status_code == 422
        assert client.post(
            '/api/history',
            json={
                **_sample_ingredient_payload('prof-alpha'),
                'arbitrary_extra': {'hack': True},
            },
            headers=headers_a,
        ).status_code == 422
        assert client.post(
            '/api/history',
            json={
                'profile_id': 'prof-alpha',
                'entry_type': 'recommendation',
                'title': 'Mismatched',
                'ingredient_analysis': _sample_ingredient_payload('prof-alpha')['ingredient_analysis'],
            },
            headers=headers_a,
        ).status_code == 422

        # 5. Delete single entry, then clear all
        del_one = client.delete(
            f"/api/history/{d1['history_id']}",
            params={'profile_id': 'prof-alpha'},
            headers=headers_a,
        )
        assert del_one.status_code == 200
        assert del_one.json()['deleted_count'] == 1

        del_missing = client.delete(
            f"/api/history/{d1['history_id']}",
            params={'profile_id': 'prof-alpha'},
            headers=headers_a,
        )
        assert del_missing.status_code == 404

        del_all = client.delete('/api/history', params={'profile_id': 'prof-alpha'}, headers=headers_a)
        assert del_all.status_code == 200
        assert del_all.json()['deleted_count'] == 2
        assert client.get('/api/history', params={'profile_id': 'prof-alpha'}, headers=headers_a).json()['total_count'] == 0


def test_history_auth_and_cross_profile_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _build_client(monkeypatch)
    headers_a = {'X-Profile-Token': 'alpha-secret-token-111'}
    headers_b = {'X-Profile-Token': 'beta-secret-token-222'}

    with client:
        # Missing token -> 401
        assert client.get('/api/history', params={'profile_id': 'prof-alpha'}).status_code == 401
        assert client.post('/api/history', json=_sample_ingredient_payload('prof-alpha')).status_code == 401
        assert client.delete('/api/history', params={'profile_id': 'prof-alpha'}).status_code == 401

        # Invalid token -> 403
        assert client.get(
            '/api/history',
            params={'profile_id': 'prof-alpha'},
            headers={'X-Profile-Token': 'wrong-tok'},
        ).status_code == 403

        # Missing profile -> 404
        assert client.get(
            '/api/history',
            params={'profile_id': 'nonexistent-profile'},
            headers=headers_a,
        ).status_code == 404

        # Create entry under prof-alpha
        created = client.post('/api/history', json=_sample_ingredient_payload('prof-alpha'), headers=headers_a).json()
        alpha_hid = created['history_id']

        # Cross-profile protections:
        # Profile B token attempting to write into prof-alpha -> 403
        assert client.post(
            '/api/history',
            json=_sample_ingredient_payload('prof-alpha'),
            headers=headers_b,
        ).status_code == 403

        # Profile B token listing prof-beta sees 0 items (zero leakage of alpha)
        list_b = client.get('/api/history', params={'profile_id': 'prof-beta'}, headers=headers_b)
        assert list_b.status_code == 200
        assert list_b.json()['total_count'] == 0

        # Profile B trying to fetch or delete alpha's history_id -> 404 (not found for prof-beta)
        assert client.get(
            f'/api/history/{alpha_hid}',
            params={'profile_id': 'prof-beta'},
            headers=headers_b,
        ).status_code == 404
        assert client.delete(
            f'/api/history/{alpha_hid}',
            params={'profile_id': 'prof-beta'},
            headers=headers_b,
        ).status_code == 404

        # Verify prof-alpha record untouched
        assert client.get(
            f'/api/history/{alpha_hid}',
            params={'profile_id': 'prof-alpha'},
            headers=headers_a,
        ).status_code == 200


@pytest.mark.anyio
async def test_history_max_50_records_cap_evicts_oldest() -> None:
    fake_col = FakeHistoryCollection()
    profile = _make_profile('prof-cap-test')

    async def _auth(pid: str, tok: str | None) -> SkinProfileResponse:
        return profile

    base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
    # Seed 55 entries with strictly increasing timestamps
    for idx in range(55):
        doc_time = base_time + timedelta(minutes=idx)
        doc = {
            'history_id': f'hist_seed_{idx:02d}',
            'profile_id': profile.profile_id,
            'entry_type': 'ingredient_analysis',
            'title': f'Entry {idx:02d}',
            'summary_text': 'Summary',
            'created_at': doc_time,
            'expires_at': doc_time + timedelta(days=90),
            'ingredient_analysis': _sample_ingredient_payload(profile.profile_id)['ingredient_analysis'],
            'recommendation': None,
            'product_comparison': None,
            'provenance': hist_svc._build_provenance(),
        }
        await fake_col.insert_one(doc)

    # Trigger 56th via service create_history_entry
    from app.schemas.history import HistoryCreateRequest

    created = await hist_svc.create_history_entry(
        HistoryCreateRequest(**_sample_ingredient_payload(profile.profile_id, title='Entry 55')),
        'tok',
        history_collection=fake_col,
        get_profile_fn=_auth,
    )
    assert created.title == 'Entry 55'

    listing = await hist_svc.list_history_entries(
        profile.profile_id,
        'tok',
        limit=50,
        history_collection=fake_col,
        get_profile_fn=_auth,
    )
    assert listing.total_count == 50
    assert listing.items[0].title == 'Entry 55'
    # Oldest 6 (00..05) must have been evicted; 06 should be the oldest remaining
    titles = [item.title for item in listing.items]
    assert 'Entry 00' not in titles
    assert 'Entry 05' not in titles
    assert 'Entry 06' in titles


def test_live_atlas_history_indexes_and_profile_deletion_cascade() -> None:
    """
    Live MongoDB Atlas verification:
    - Verify `profile_history` indexes (`uniq_history_id`, `idx_history_profile_created`, `ttl_history_expires_at`).
    - Create temp profile -> save history -> verify persisted -> DELETE profile -> verify BOTH
      `skin_profiles` and `profile_history` are cleaned up (cascade delete).
    """
    sync_client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000)
    db = sync_client[settings.mongodb_db_name]
    profile_id: str | None = None

    try:
        with TestClient(app) as client:
            idx_info = db['profile_history'].index_information()
            assert 'uniq_history_id' in idx_info
            assert 'idx_history_profile_created' in idx_info
            assert 'ttl_history_expires_at' in idx_info
            assert idx_info['ttl_history_expires_at'].get('expireAfterSeconds') == 0

            # Create temporary profile
            c_res = client.post(
                '/api/profiles',
                json={
                    'skin_type': 'dry',
                    'skin_concerns': ['dryness'],
                    'allergies': ['limonene'],
                    'additional_preferences': {'fragrance_free': True, 'alcohol_free': False},
                },
            )
            assert c_res.status_code == 201
            profile_id = c_res.json()['profile_id']
            token = c_res.json()['access_token']
            headers = {'X-Profile-Token': token}

            # Save two real history records
            h1 = client.post('/api/history', json=_sample_ingredient_payload(profile_id), headers=headers)
            h2 = client.post('/api/history', json=_sample_recommendation_payload(profile_id), headers=headers)
            assert h1.status_code == 201
            assert h2.status_code == 201
            assert db['profile_history'].count_documents({'profile_id': profile_id}) == 2

            # Delete profile -> must cascade delete all profile_history docs
            d_res = client.delete(f'/api/profiles/{profile_id}', headers=headers)
            assert d_res.status_code == 200
            assert db['skin_profiles'].count_documents({'profile_id': profile_id}) == 0
            assert db['profile_history'].count_documents({'profile_id': profile_id}) == 0
            profile_id = None
    finally:
        if profile_id:
            db['profile_history'].delete_many({'profile_id': profile_id})
            db['skin_profiles'].delete_many({'profile_id': profile_id})
        sync_client.close()
