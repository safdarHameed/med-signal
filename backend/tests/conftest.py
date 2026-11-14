"""Shared pytest fixtures.

Two kinds of tests:
  * Unit/API tests that need no database (health, config).
  * Database tests (``db_session`` / ``db_client`` fixtures) that run against an
    isolated PostgreSQL database named ``<POSTGRES_DB>_test`` (or TEST_DATABASE_URL).
    The schema is created by running the real Alembic migrations, and every test
    runs inside a transaction that is rolled back afterwards.

If PostgreSQL is unreachable, database tests are skipped, or fail when
MEDSIGNAL_REQUIRE_DB_TESTS=1 (use this in CI).
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

os.environ.setdefault("ENVIRONMENT", "test")

from app.core.config import Settings, get_settings

# Importing the app requires valid settings. Only fall back to a placeholder password
# when neither the environment nor a .env file provides credentials.
try:
    get_settings()
except ValidationError:
    os.environ["POSTGRES_PASSWORD"] = "test-only-placeholder"
    get_settings.cache_clear()

from alembic import command
from alembic.config import Config

from app.db.session import get_db
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, environment="test", postgres_password="test")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


# --- Database fixtures -----------------------------------------------------------


def _test_database_url() -> URL:
    override = os.environ.get("TEST_DATABASE_URL")
    if override:
        url = make_url(override)
    else:
        base = make_url(get_settings().database_url)
        url = base.set(database=f"{base.database}_test")
    if not (url.database or "").endswith("_test"):
        # Hard safety guard: tests must never run against a non-test database.
        raise RuntimeError(f"Refusing to run tests against non-test database {url.database!r}.")
    return url


def _ensure_database(url: URL) -> None:
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            )
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = _test_database_url()
    try:
        _ensure_database(url)
    except OperationalError as exc:
        message = f"PostgreSQL test database unavailable: {exc.orig}"
        if os.environ.get("MEDSIGNAL_REQUIRE_DB_TESTS") == "1":
            pytest.fail(message)
        pytest.skip(message)

    engine = create_engine(url, hide_parameters=True)
    cfg = _alembic_config()
    with engine.begin() as conn:
        # Start from a clean schema, then apply the real migrations.
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Session bound to an outer transaction that is rolled back after each test.

    Code under test may call commit(); with ``create_savepoint`` those commits are
    savepoint releases inside the outer transaction, so nothing persists.
    """
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def db_client(settings: Settings, db_session: Session) -> Iterator[TestClient]:
    """API client whose requests use the per-test transactional session."""
    app = create_app(settings)

    def _override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
