import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make(**kwargs: object) -> Settings:
    return Settings(_env_file=None, **kwargs)  # type: ignore[arg-type]


def test_database_url_built_from_parts() -> None:
    s = make(postgres_password="p@ss/word", postgres_host="db", postgres_port=5432)
    assert s.database_url.startswith("postgresql+psycopg://medsignal:")
    assert "@db:5432/medsignal" in s.database_url
    assert "p@ss/word" not in s.database_url  # password is URL-encoded


def test_database_url_override_normalised_to_psycopg() -> None:
    s = make(DATABASE_URL="postgresql://u:p@host:5432/x")
    assert s.database_url == "postgresql+psycopg://u:p@host:5432/x"


def test_missing_credentials_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        make()


def test_cors_origins_parsed_from_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test/")
    s = make(postgres_password="x")
    assert s.cors_origins == ["http://a.test", "http://b.test"]


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError):
        make(postgres_password="x", environment="production", debug=True)
