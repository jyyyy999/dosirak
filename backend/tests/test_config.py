import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.config import LOCAL_DATABASE_URL, Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ENV", "APP_ENV", "DATABASE_URL", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    "url", [None, "", "sqlite://", "sqlite+pysqlite:///./dosirak.db", "invalid"]
)
def test_production_requires_postgres(monkeypatch: pytest.MonkeyPatch, url: str | None) -> None:
    monkeypatch.setenv("ENV", "production")
    if url is not None:
        monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValidationError, match="PostgreSQL DATABASE_URL"):
        Settings(_env_file=None)


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_production_postgres_normalization(monkeypatch: pytest.MonkeyPatch, scheme: str) -> None:
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", f"{scheme}://user:password@postgres/dosirak")
    settings = Settings(_env_file=None)
    assert settings.app_env == "production"
    assert settings.database_url == "postgresql+psycopg://user:password@postgres/dosirak"


def test_legacy_app_env_and_development_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    assert Settings(_env_file=None).database_url == LOCAL_DATABASE_URL
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValidationError, match="PostgreSQL DATABASE_URL"):
        Settings(_env_file=None)


def test_cors_preflight_uses_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", " https://app.example.com, ,https://preview.example.com ")
    settings = Settings(_env_file=None)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    client = TestClient(main.create_app())
    for origin, expected in [
        ("https://preview.example.com", 200),
        ("https://other.example.com", 400),
    ]:
        response = client.options(
            "/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        )
        assert response.status_code == expected
        assert response.headers.get("access-control-allow-origin") == (
            origin if expected == 200 else None
        )
