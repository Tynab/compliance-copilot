import importlib

import pytest

from app import config


@pytest.fixture
def reload_config(monkeypatch):
    def _reload(**env):
        for key, value in env.items():
            if value is None:
                monkeypatch.delenv(key, raising=False)
            else:
                monkeypatch.setenv(key, value)
        return importlib.reload(config)

    yield _reload
    monkeypatch.undo()
    importlib.reload(config)


def test_production_refuses_unsafe_defaults(reload_config):
    settings = reload_config(
        ENVIRONMENT="production",
        JWT_SECRET="short",
        SEED_DEMO_DATA="",
        DATABASE_URL="sqlite:///x.db",
        CORS_ORIGINS="*",
        VECTOR_STORE=None,
        STORAGE_BACKEND=None,
    )
    with pytest.raises(RuntimeError) as error:
        settings.validate_settings()
    message = str(error.value)
    assert "JWT_SECRET" in message and "PostgreSQL" in message and "CORS_ORIGINS" in message
    # Demo data is off by default in production, so it is not among the problems.
    assert "SEED_DEMO_DATA" not in message
    assert settings.SEED_DEMO_DATA is False
    assert settings.VECTOR_STORE == "pinecone"
    assert settings.REINDEX_ON_STARTUP is False
    assert settings.STORAGE_BACKEND == "s3"


def test_production_refuses_demo_accounts(reload_config):
    settings = reload_config(
        ENVIRONMENT="production",
        JWT_SECRET="x" * 40,
        SEED_DEMO_DATA="true",
        DATABASE_URL="postgresql+psycopg://app:pw@db/app",
        CORS_ORIGINS="https://copilot.example.com",
    )
    with pytest.raises(RuntimeError, match="SEED_DEMO_DATA"):
        settings.validate_settings()


def test_valid_production_settings_pass(reload_config):
    settings = reload_config(
        ENVIRONMENT="production",
        JWT_SECRET="x" * 40,
        SEED_DEMO_DATA="false",
        DATABASE_URL="postgresql://app:pw@db/app",
        CORS_ORIGINS=" https://a.example.com , ",
    )
    settings.validate_settings()
    assert settings.CORS_ORIGINS == ["https://a.example.com"]


def test_postgres_urls_use_psycopg_driver():
    from app.database import normalize_database_url

    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("sqlite:///x.db") == "sqlite:///x.db"
