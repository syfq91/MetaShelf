"""Shared pytest fixtures."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from metashelf.config import Settings
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.main import create_app


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    """Settings isolated to a per-test config directory."""
    return Settings(config_dir=tmp_path / "config")


@pytest.fixture
def app(app_settings: Settings) -> FastAPI:
    """Application instance using the per-test settings."""
    return create_app(settings=app_settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Test client with the application lifespan running."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
async def session_factory(
    tmp_path: Path,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Migrated SQLite database and session factory without starting the app."""
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'test.sqlite'}"
    run_migrations(database_url)
    engine = create_async_engine_with_wal(database_url)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()
