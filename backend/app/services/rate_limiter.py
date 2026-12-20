"""
Stage 8 Phase 1: Lightweight pure-Python sliding-window per-IP rate limiter.

Protects CPU- and DB-intensive endpoints (OCR, ingredient analysis,
recommendations, comparison, AI assistant, and profile creation) and returns
HTTP 429 Too Many Requests with a Retry-After header when exceeded.
"""

from __future__ import annotations

import ipaddress
import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.config import settings


def _parse_ip(raw: str) -> str | None:
    """Return canonical IP string when raw is a valid IPv4/IPv6 address."""
    candidate = raw.strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def get_client_ip(request: Request) -> str:
    """
    Resolve client IP safely from the trusted reverse-proxy chain.

    Only honors X-Forwarded-For when TRUST_PROXY_HEADERS=true, reading
    right-to-left using TRUSTED_PROXY_HOPS so spoofed leftmost entries
    cannot bypass rate limiting. Falls back to socket client host on
    missing or malformed headers.
    """
    if settings.trust_proxy_headers:
        hops = settings.trusted_proxy_hops if settings.trusted_proxy_hops >= 1 else 1
        forwarded_headers = request.headers.getlist('x-forwarded-for')
        if forwarded_headers:
            combined = ','.join(forwarded_headers)
            parts = [part.strip() for part in combined.split(',') if part.strip()]
            if len(parts) >= hops:
                candidate = _parse_ip(parts[-hops])
                if candidate is not None:
                    return candidate

    if request.client and request.client.host:
        return request.client.host
    return 'unknown'


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP sliding-window rate limiter."""

    def __init__(self, max_buckets: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}
        self._max_buckets = max_buckets

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (useful in isolated tests)."""
        with self._lock:
            self._buckets.clear()

    def check_and_record(
        self,
        *,
        bucket: str,
        client_ip: str,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """
        Verify whether a request stays under `limit` within `window_seconds`.
        Returns (allowed, retry_after_seconds).
        """
        if limit <= 0 or window_seconds <= 0:
            return True, 0

        current = time.monotonic() if now is None else now
        cutoff = current - float(window_seconds)
        key = (bucket, client_ip)

        with self._lock:
            history = self._buckets.get(key)
            if history is None:
                if len(self._buckets) >= self._max_buckets:
                    self._prune_expired_locked(cutoff)
                    if len(self._buckets) >= self._max_buckets:
                        oldest_key = next(iter(self._buckets))
                        del self._buckets[oldest_key]
                history = deque()
                self._buckets[key] = history

            while history and history[0] <= cutoff:
                history.popleft()

            if len(history) >= limit:
                retry_after = max(1, math.ceil(history[0] + window_seconds - current))
                return False, retry_after

            history.append(current)
            return True, 0

    def _prune_expired_locked(self, cutoff: float) -> None:
        stale_keys = [
            key
            for key, hist in self._buckets.items()
            if not hist or hist[-1] <= cutoff
        ]
        for key in stale_keys:
            del self._buckets[key]


rate_limiter = SlidingWindowRateLimiter()


def create_rate_limit_dependency(
    bucket: str,
    limit_getter: Callable[[], int],
) -> Callable[[Request], None]:
    """Build a FastAPI route dependency enforcing per-IP sliding-window limits."""

    async def _enforce_rate_limit(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return

        client_ip = get_client_ip(request)
        limit = int(limit_getter())
        allowed, retry_after = rate_limiter.check_and_record(
            bucket=bucket,
            client_ip=client_ip,
            limit=limit,
            window_seconds=settings.rate_limit_window_seconds,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f'Rate limit exceeded ({limit} requests per '
                    f'{settings.rate_limit_window_seconds}s). Please wait {retry_after}s before retrying.'
                ),
                headers={'Retry-After': str(retry_after)},
            )

    return _enforce_rate_limit


limit_ocr_requests = create_rate_limit_dependency(
    'ocr_extract',
    lambda: settings.rate_limit_ocr_per_minute,
)
limit_analyze_requests = create_rate_limit_dependency(
    'ingredients_analyze',
    lambda: settings.rate_limit_analyze_per_minute,
)
limit_recommend_requests = create_rate_limit_dependency(
    'recommendations',
    lambda: settings.rate_limit_recommend_per_minute,
)
limit_assistant_requests = create_rate_limit_dependency(
    'assistant_chat',
    lambda: settings.rate_limit_assistant_per_minute,
)
limit_profile_create_requests = create_rate_limit_dependency(
    'profile_create',
    lambda: settings.rate_limit_profile_create_per_minute,
)
