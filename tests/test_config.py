import pytest
from pydantic import ValidationError

from aqi.config import Settings


def test_reads_environment_and_hides_secrets(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:hunter2@localhost/db")
    settings = Settings(_env_file=None)
    assert settings.database_url.get_secret_value().endswith("@localhost/db")
    assert "hunter2" not in repr(settings)


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_accepts_the_address_format_used_by_hosting_sites(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db?sslmode=require")
    url = Settings(_env_file=None).database_url.get_secret_value()
    assert url == "postgresql+psycopg://u:p@host/db?sslmode=require"
