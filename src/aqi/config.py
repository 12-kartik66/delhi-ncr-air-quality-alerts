"""Settings, read from environment variables or a local .env file."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SecretStr prints as '**********', so secrets do not end up in logs.
    database_url: SecretStr
    openaq_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
