"""Shared pytest fixtures ensuring isolated rate-limiter state across tests."""

import pytest

from app.services.rate_limiter import rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    rate_limiter.reset()
    yield
    rate_limiter.reset()
