from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from backend/.env and environment variables."""

    app_name: str = 'COSMOSENSE API'
    app_version: str = '0.1.0'
    environment: Literal['development', 'production'] = 'development'
    mongodb_url: str = ''
    mongodb_db_name: str = 'cosmosense_db'
    allowed_origins: str = (
        'http://localhost:5173,'
        'http://localhost:5174,'
        'http://localhost,'
        'https://localhost,'
        'capacitor://localhost'
    )
    trust_proxy_headers: bool = False
    trusted_proxy_hops: int = Field(default=1, ge=1)
    model_bundle_path: str = ''

    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_ocr_per_minute: int = 15
    rate_limit_analyze_per_minute: int = 30
    rate_limit_recommend_per_minute: int = 30
    rate_limit_assistant_per_minute: int = 30
    rate_limit_profile_create_per_minute: int = 20

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
    )

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip().rstrip('/')
            for origin in self.allowed_origins.split(',')
            if origin.strip()
        ]

    @field_validator('trusted_proxy_hops', mode='before')
    @classmethod
    def validate_trusted_proxy_hops(cls, value: object) -> int:
        """Reject booleans and non-positive proxy hop counts."""
        if isinstance(value, bool):
            raise ValueError('TRUSTED_PROXY_HOPS must be a positive integer (>= 1).')
        try:
            hops = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError('TRUSTED_PROXY_HOPS must be a positive integer (>= 1).') from exc
        if hops < 1:
            raise ValueError('TRUSTED_PROXY_HOPS must be a positive integer (>= 1).')
        return hops

    @model_validator(mode='after')
    def validate_production_security(self) -> 'Settings':
        """Enforce strict HTTPS CORS and database configuration in production."""
        if self.environment != 'production':
            return self

        if not self.mongodb_url.strip():
            raise ValueError('MONGODB_URL must be configured in production.')

        origins = self.cors_origins
        if not origins:
            raise ValueError('ALLOWED_ORIGINS must explicitly list HTTPS origins in production.')

        for origin in origins:
            if origin == '*':
                raise ValueError('Wildcard "*" is not permitted in ALLOWED_ORIGINS in production.')
            parsed = urlparse(origin)
            host = (parsed.hostname or '').lower()
            if parsed.scheme == 'capacitor' and host == 'localhost':
                continue
            if parsed.scheme != 'https' or not host:
                raise ValueError(
                    f'Production CORS origin "{origin}" must use https:// scheme.'
                )
            if host in ('localhost', '127.0.0.1', '::1'):
                raise ValueError(
                    f'Localhost CORS origin "{origin}" is not permitted in production.'
                )

        return self


settings = Settings()
