"""Settings, read from environment variables or a local .env file."""

from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SecretStr prints as '**********', so secrets do not end up in logs.
    database_url: SecretStr
    openaq_api_key: SecretStr | None = None

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: SecretStr) -> SecretStr:
        """Hosting sites give 'postgresql://...'. SQLAlchemy needs the driver name too."""
        scheme, separator, rest = url.get_secret_value().partition("://")
        if scheme in ("postgres", "postgresql"):
            scheme = "postgresql+psycopg"
        return SecretStr(f"{scheme}{separator}{rest}")


@lru_cache
def get_settings() -> Settings:
    return Settings()
