"""Live integration tests for COSMOSENSE Skin Profile API against MongoDB Atlas."""

from fastapi.testclient import TestClient
from pymongo import MongoClient
import pytest

from app.config import settings
from app.main import app


@pytest.fixture(scope='module')
def api_client():
    """Start FastAPI lifespan (connects AsyncMongoClient & indexes) for tests."""
    with TestClient(app) as client:
        yield client


def _get_atlas_collection():
    """Direct sync PyMongo handle used only to verify persisted Atlas documents."""
    client = MongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000)
    return client, client[settings.mongodb_db_name]['skin_profiles']


def test_health_endpoint_connected(api_client: TestClient) -> None:
    response = api_client.get('/api/health')
    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'ok'
    assert body['database']['status'] == 'connected'
    assert body['database']['database'] == settings.mongodb_db_name


def test_skin_profile_full_crud_and_security_against_atlas(
    api_client: TestClient,
) -> None:
    sync_client, atlas_collection = _get_atlas_collection()
    profile_id: str | None = None

    try:
        # 1. POST /api/profiles — create temporary test profile
        create_payload = {
            'skin_type': ' Combination ',
            'skin_concerns': ['Acne', 'acne', 'Pigmentation', 'Uneven Skin Tone'],
            'allergies': ['Fragrance', ' fragrance ', 'Lanolin'],
            'preferred_products': ['Ceramide Barrier Cream', 'ceramide barrier cream'],
            'additional_preferences': {
                'fragrance_free': True,
                'alcohol_free': False,
                'notes': '  __step2b_temp_test_profile__  ',
            },
        }
        create_res = api_client.post('/api/profiles', json=create_payload)
        assert create_res.status_code == 201, create_res.text

        created = create_res.json()
        profile_id = created['profile_id']
        access_token = created['access_token']

        assert profile_id
        assert access_token
        assert created['token_type'] == 'X-Profile-Token'
        assert created['skin_type'] == 'combination'
        assert created['skin_concerns'] == ['acne', 'pigmentation', 'uneven skin tone']
        assert created['allergies'] == ['fragrance', 'lanolin']
        assert created['preferred_products'] == ['Ceramide Barrier Cream']
        assert created['additional_preferences']['notes'] == '__step2b_temp_test_profile__'
        assert 'owner_token_hash' not in created
        assert '_id' not in created

        # 2. Verify document actually persisted in MongoDB Atlas with hashed token
        raw_doc = atlas_collection.find_one({'profile_id': profile_id})
        assert raw_doc is not None
        assert raw_doc['skin_type'] == 'combination'
        assert raw_doc['owner_token_hash'] != access_token
        assert len(raw_doc['owner_token_hash']) == 64
        assert 'access_token' not in raw_doc

        # 3. Missing and incorrect access tokens must be rejected (401 / 403)
        assert api_client.get(f'/api/profiles/{profile_id}').status_code == 401
        assert (
            api_client.get(
                f'/api/profiles/{profile_id}',
                headers={'X-Profile-Token': 'incorrect-token'},
            ).status_code
            == 403
        )
        assert (
            api_client.put(
                f'/api/profiles/{profile_id}',
                json={'skin_type': 'dry', 'skin_concerns': ['dryness']},
            ).status_code
            == 401
        )
        assert (
            api_client.put(
                f'/api/profiles/{profile_id}',
                json={'skin_type': 'dry', 'skin_concerns': ['dryness']},
                headers={'X-Profile-Token': 'incorrect-token'},
            ).status_code
            == 403
        )
        assert api_client.delete(f'/api/profiles/{profile_id}').status_code == 401
        assert (
            api_client.delete(
                f'/api/profiles/{profile_id}',
                headers={'X-Profile-Token': 'incorrect-token'},
            ).status_code
            == 403
        )

        # 4. GET /api/profiles/{profile_id} with valid token returns data without secrets
        auth_headers = {'X-Profile-Token': access_token}
        get_res = api_client.get(f'/api/profiles/{profile_id}', headers=auth_headers)
        assert get_res.status_code == 200, get_res.text
        fetched = get_res.json()
        assert fetched['profile_id'] == profile_id
        assert fetched['skin_type'] == 'combination'
        assert 'access_token' not in fetched
        assert 'owner_token_hash' not in fetched
        assert '_id' not in fetched

        # 5. PUT /api/profiles/{profile_id} updates Atlas document
        update_payload = {
            'skin_type': 'Sensitive',
            'skin_concerns': ['Redness', 'Wrinkles'],
            'allergies': ['Essential Oils'],
            'preferred_products': ['Soothing Gel Cleanser'],
            'additional_preferences': {
                'fragrance_free': True,
                'alcohol_free': True,
                'notes': '__step2b_temp_test_profile_updated__',
            },
        }
        put_res = api_client.put(
            f'/api/profiles/{profile_id}',
            json=update_payload,
            headers=auth_headers,
        )
        assert put_res.status_code == 200, put_res.text
        updated = put_res.json()
        assert updated['skin_type'] == 'sensitive'
        assert updated['skin_concerns'] == ['redness', 'wrinkles']
        assert updated['allergies'] == ['essential oils']
        assert updated['preferred_products'] == ['Soothing Gel Cleanser']
        assert updated['additional_preferences']['alcohol_free'] is True
        assert updated['updated_at'] >= fetched['updated_at']
        assert 'access_token' not in updated
        assert 'owner_token_hash' not in updated

        updated_doc = atlas_collection.find_one({'profile_id': profile_id})
        assert updated_doc is not None
        assert updated_doc['skin_type'] == 'sensitive'
        assert updated_doc['skin_concerns'] == ['redness', 'wrinkles']

        # 6. DELETE /api/profiles/{profile_id} removes document from Atlas
        del_res = api_client.delete(
            f'/api/profiles/{profile_id}',
            headers=auth_headers,
        )
        assert del_res.status_code == 200, del_res.text
        assert del_res.json()['profile_id'] == profile_id

        assert (
            api_client.get(
                f'/api/profiles/{profile_id}',
                headers=auth_headers,
            ).status_code
            == 404
        )
        assert atlas_collection.find_one({'profile_id': profile_id}) is None
        profile_id = None
    finally:
        if profile_id is not None:
            atlas_collection.delete_one({'profile_id': profile_id})
        sync_client.close()


def test_invalid_skin_profile_inputs_return_422(api_client: TestClient) -> None:
    invalid_payloads = [
        {'skin_type': 'extra_oily', 'skin_concerns': ['acne']},
        {'skin_type': 'oily', 'skin_concerns': []},
        {'skin_type': 'dry', 'skin_concerns': ['   ']},
        {'skin_type': 'normal', 'skin_concerns': ['acne'], 'unexpected': 'field'},
    ]
    for payload in invalid_payloads:
        res = api_client.post('/api/profiles', json=payload)
        assert res.status_code == 422, f'Expected 422 for {payload}, got {res.status_code}'


@pytest.mark.anyio
async def test_health_error_is_sanitized_publicly_and_logged_internally(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Public health checks must hide raw MongoDB hostnames while logging diagnostics."""
    import logging
    from app import database
    from app.routes import health as health_route

    class _FailingAdmin:
        async def command(self, _name: str) -> None:
            raise RuntimeError('ac-internal-shard-00-00.mongodb.net:27017 timed out')

    class _FailingClient:
        admin = _FailingAdmin()

    monkeypatch.setattr(database.settings, 'mongodb_url', 'mongodb+srv://placeholder')
    monkeypatch.setattr(database, '_client', _FailingClient())

    with caplog.at_level(logging.WARNING, logger='app.database'):
        result = await health_route.health_check()

    assert result['database']['status'] == 'error'
    assert 'ac-internal-shard' not in result['database']['detail']
    assert 'See server logs' in result['database']['detail']
    assert 'ac-internal-shard-00-00.mongodb.net:27017' in caplog.text
