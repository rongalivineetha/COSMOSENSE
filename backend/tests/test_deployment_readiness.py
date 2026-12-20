"""
Stage 8 Automated Deployment Readiness Tests:
- Per-IP sliding-window rate limiting (HTTP 429 + Retry-After + proxy header handling)
- ML artifact provisioning override & graceful missing-bundle degradation
- /api/health ML status & path-privacy checks
- Strict production CORS & environment validation
"""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import database
from app.config import Settings, settings
from app.main import app
from app.services import assistant_service, ingredient_classifier_service, ingredient_intelligence_service
from app.services.rate_limiter import SlidingWindowRateLimiter, rate_limiter


@pytest.fixture(autouse=True)
def _clean_rate_limiter():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_sliding_window_rate_limiter_unit_and_window_recovery() -> None:
    limiter = SlidingWindowRateLimiter()
    allowed_1, _ = limiter.check_and_record(
        bucket='test', client_ip='10.0.0.1', limit=2, window_seconds=60, now=100.0
    )
    allowed_2, _ = limiter.check_and_record(
        bucket='test', client_ip='10.0.0.1', limit=2, window_seconds=60, now=110.0
    )
    blocked, retry_after = limiter.check_and_record(
        bucket='test', client_ip='10.0.0.1', limit=2, window_seconds=60, now=120.0
    )
    other_ip_allowed, _ = limiter.check_and_record(
        bucket='test', client_ip='10.0.0.2', limit=2, window_seconds=60, now=120.0
    )
    recovered, _ = limiter.check_and_record(
        bucket='test', client_ip='10.0.0.1', limit=2, window_seconds=60, now=161.0
    )

    assert allowed_1 is True
    assert allowed_2 is True
    assert blocked is False
    assert retry_after == 40
    assert other_ip_allowed is True
    assert recovered is True


def test_endpoint_rate_limiting_returns_429_for_ocr_analyze_recommend_and_assistant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_ocr_per_minute', 2)
    monkeypatch.setattr(settings, 'rate_limit_analyze_per_minute', 2)
    monkeypatch.setattr(settings, 'rate_limit_recommend_per_minute', 2)
    monkeypatch.setattr(settings, 'rate_limit_assistant_per_minute', 2)

    with TestClient(app) as client:
        # 1. OCR endpoint: 2 empty-file 400s stay within limit, 3rd hits 429
        for _ in range(2):
            r = client.post(
                '/api/ingredients/ocr-extract',
                files={'file': ('empty.png', b'', 'image/png')},
            )
            assert r.status_code == 400
        r_ocr_429 = client.post(
            '/api/ingredients/ocr-extract',
            files={'file': ('empty.png', b'', 'image/png')},
        )
        assert r_ocr_429.status_code == 429
        assert int(r_ocr_429.headers['Retry-After']) >= 1

        # 2. Analyze endpoint (mock service so test stays fast and offline)
        async def _fake_analyze(**_kwargs):
            return SimpleNamespace(
                product={'product_name': None, 'category': None},
                summary={
                    'total_submitted': 1,
                    'unique_ingredients': 1,
                    'duplicate_mentions': 0,
                    'database_matched': 0,
                    'database_with_verified_functions': 0,
                    'ml_fallback_used': 0,
                    'unknown_ingredients': 1,
                    'historical_annex_matches': 0,
                    'cscp_reported_matches': 0,
                    'profile_alert_count': 0,
                    'allergy_alert_count': 0,
                    'preference_alert_count': 0,
                },
                ingredients=[],
                unknown_ingredients=[],
                profile_context=None,
                profile_alerts=[],
                disclaimers={
                    'ml_prediction_notice': 'notice',
                    'historical_cosing_notice': 'notice',
                    'cscp_notice': 'notice',
                    'medical_disclaimer': 'notice',
                },
            )

        # Even simpler: invalid auth/400 still passes through rate limit dependency first,
        # proving enforcement cleanly across analyze, recommendations, and assistant!
        for _ in range(2):
            r = client.post('/api/ingredients/analyze', json={'ingredients_text': '   '})
            assert r.status_code == 422
        assert client.post('/api/ingredients/analyze', json={'ingredients_text': '   '}).status_code == 429

        for _ in range(2):
            r = client.post('/api/recommendations', json={'profile_id': 'p1'})
            assert r.status_code == 401
        assert client.post('/api/recommendations', json={'profile_id': 'p1'}).status_code == 429

        for _ in range(2):
            r = client.post('/api/assistant/chat', json={'message': 'Diagnose my rash'})
            assert r.status_code == 200
        assert client.post('/api/assistant/chat', json={'message': 'Diagnose my rash'}).status_code == 429


def test_trusted_proxy_header_controls_rate_limit_bucketing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_assistant_per_minute', 1)
    monkeypatch.setattr(settings, 'trust_proxy_headers', True)
    monkeypatch.setattr(settings, 'trusted_proxy_hops', 1)

    with TestClient(app) as client:
        r1 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.10'},
        )
        r2 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.11'},
        )
        r3 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.10'},
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert int(r3.headers['Retry-After']) >= 1


def test_spoofed_leftmost_forwarded_for_cannot_bypass_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_assistant_per_minute', 1)
    monkeypatch.setattr(settings, 'trust_proxy_headers', True)
    monkeypatch.setattr(settings, 'trusted_proxy_hops', 1)

    with TestClient(app) as client:
        first = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '198.51.100.1, 203.0.113.20'},
        )
        spoofed_retry = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '198.51.100.99, 203.0.113.20'},
        )
        assert first.status_code == 200
        assert spoofed_retry.status_code == 429
        assert int(spoofed_retry.headers['Retry-After']) >= 1


def test_multiple_trusted_proxy_hops_selects_expected_client_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_assistant_per_minute', 1)
    monkeypatch.setattr(settings, 'trust_proxy_headers', True)
    monkeypatch.setattr(settings, 'trusted_proxy_hops', 2)

    with TestClient(app) as client:
        r1 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '198.51.100.5, 203.0.113.30, 10.0.0.1'},
        )
        r2_same_client = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '198.51.100.6, 203.0.113.30, 10.0.0.2'},
        )
        r3_other_client = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '198.51.100.6, 203.0.113.31, 10.0.0.2'},
        )
        assert r1.status_code == 200
        assert r2_same_client.status_code == 429
        assert int(r2_same_client.headers['Retry-After']) >= 1
        assert r3_other_client.status_code == 200


def test_missing_malformed_or_disabled_proxy_headers_fall_back_to_client_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_assistant_per_minute', 1)
    monkeypatch.setattr(settings, 'trust_proxy_headers', True)
    monkeypatch.setattr(settings, 'trusted_proxy_hops', 2)

    with TestClient(app) as client:
        # Malformed / too-short X-Forwarded-For and X-Real-IP fall back to TestClient socket host
        r1 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.40'},  # shorter than 2 hops
        )
        r2 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': 'not-an-ip, another-bad-ip'},
        )
        assert r1.status_code == 200
        assert r2.status_code == 429

        # X-Real-IP must never be used when X-Forwarded-For is absent
        monkeypatch.setattr(settings, 'trusted_proxy_hops', 1)
        r3 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Real-IP': '203.0.113.41'},
        )
        assert r3.status_code == 429

    # Disabled trust_proxy_headers ignores X-Forwarded-For entirely
    rate_limiter._buckets.clear()
    monkeypatch.setattr(settings, 'trust_proxy_headers', False)
    with TestClient(app) as client:
        d1 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.50'},
        )
        d2 = client.post(
            '/api/assistant/chat',
            json={'message': 'Diagnose my rash'},
            headers={'X-Forwarded-For': '203.0.113.51'},
        )
        assert d1.status_code == 200
        assert d2.status_code == 429
        assert int(d2.headers['Retry-After']) >= 1


def test_ml_health_and_graceful_missing_bundle_degradation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing .joblib must report status='missing' safely without exposing paths or crashing."""
    missing_path = 'C:/nonexistent/secret_dir/missing_model.joblib'
    monkeypatch.setattr(settings, 'model_bundle_path', missing_path)
    monkeypatch.setattr(ingredient_intelligence_service, '_classifier_singleton', None)

    ml_health = ingredient_classifier_service.check_ml_health()
    assert ml_health['status'] == 'missing'
    assert 'nonexistent' not in str(ml_health)
    assert 'secret_dir' not in str(ml_health)

    classifier = ingredient_intelligence_service.get_classifier_service()
    assert str(classifier.bundle_path).endswith('missing_model.joblib')

    # Verify _build_ml_prediction degrades cleanly without raising FileNotFoundError
    pred_info = ingredient_intelligence_service._build_ml_prediction(
        classifier,
        'UnknownTestIngredient',
        'not_found_in_database',
    )
    assert pred_info.predicted_functions == []
    assert 'not currently provisioned' in pred_info.disclaimer.lower()

    # Verify assistant evidence helper also degrades cleanly when bundle missing
    ev_list, summary = assistant_service._build_ingredient_evidence(
        'UnknownTestIngredient',
        None,
        None,
        classifier,
    )
    assert ev_list == []
    assert 'until the model bundle is provisioned' in summary.lower()

    monkeypatch.setattr(settings, 'model_bundle_path', '')
    monkeypatch.setattr(ingredient_intelligence_service, '_classifier_singleton', None)
    ready_health = ingredient_classifier_service.check_ml_health()
    assert ready_health['status'] == 'ready'


def test_production_settings_enforce_strict_https_cors_and_mongodb() -> None:
    with pytest.raises(ValueError, match='MONGODB_URL'):
        Settings(
            _env_file=None,
            environment='production',
            mongodb_url='',
            allowed_origins='https://cosmosense.example',
        )

    with pytest.raises(ValueError, match='Wildcard'):
        Settings(
            _env_file=None,
            environment='production',
            mongodb_url='mongodb+srv://user:pass@cluster.example/db',
            allowed_origins='*',
        )

    with pytest.raises(ValueError, match='https://'):
        Settings(
            _env_file=None,
            environment='production',
            mongodb_url='mongodb+srv://user:pass@cluster.example/db',
            allowed_origins='http://cosmosense.example',
        )

    with pytest.raises(ValueError, match='Localhost'):
        Settings(
            _env_file=None,
            environment='production',
            mongodb_url='mongodb+srv://user:pass@cluster.example/db',
            allowed_origins='https://localhost',
        )

    valid_prod = Settings(
        _env_file=None,
        environment='production',
        mongodb_url='mongodb+srv://user:pass@cluster.example/db',
        allowed_origins='https://cosmosense.example/, capacitor://localhost',
    )
    assert valid_prod.cors_origins == ['https://cosmosense.example', 'capacitor://localhost']


def test_trusted_proxy_hops_requires_positive_integer() -> None:
    for invalid_hops in (0, -1, '0', 'abc', True):
        with pytest.raises(ValueError, match='TRUSTED_PROXY_HOPS'):
            Settings(
                _env_file=None,
                trusted_proxy_hops=invalid_hops,  # type: ignore[arg-type]
            )

    valid = Settings(_env_file=None, trusted_proxy_hops='2')  # type: ignore[arg-type]
    assert valid.trusted_proxy_hops == 2


def test_cors_uses_explicit_methods_and_headers_without_wildcards() -> None:
    with TestClient(app) as client:
        ok_preflight = client.options(
            '/api/recommendations',
            headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'Content-Type, X-Profile-Token',
            },
        )
        assert ok_preflight.status_code == 200
        allowed_methods = ok_preflight.headers.get('access-control-allow-methods', '')
        allowed_headers = ok_preflight.headers.get('access-control-allow-headers', '')
        assert '*' not in allowed_methods
        assert '*' not in allowed_headers
        assert 'POST' in allowed_methods
        assert 'x-profile-token' in allowed_headers.lower()
        assert 'content-type' in allowed_headers.lower()

        disallowed_method = client.options(
            '/api/recommendations',
            headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': 'TRACE',
            },
        )
        assert disallowed_method.status_code == 400

        disallowed_header = client.options(
            '/api/recommendations',
            headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'X-Disallowed-Custom',
            },
        )
        assert disallowed_header.status_code == 400
