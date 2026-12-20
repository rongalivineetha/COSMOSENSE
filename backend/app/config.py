from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from backend/.env and environment variables."""

    app_name: str = 'COSMOSENSE API'
    app_version: str = '0.1.0'
    mongodb_url: str = ''
    mongodb_db_name: str = 'cosmosense_db'
    allowed_origins: str = (
        'http://localhost:5173,'
        'http://localhost:5174,'
        'http://localhost,'
        'https://localhost,'
        'capacitor://localhost'
    )

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
    )

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.allowed_origins.split(',')
            if origin.strip()
        ]


settings = Settings()
