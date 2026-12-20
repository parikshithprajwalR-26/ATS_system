"""
Shared safety helper & fixtures for tests/db/ (Phase 4).

Every test module and fixture asserts SELECT current_database() == 'ats_test'.
No writes ever target ats_db.
"""

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models.db_models import Base

TEST_DB_NAME = "ats_test"


async def assert_ats_test(conn_or_session) -> None:
    cur = (await conn_or_session.execute(text("SELECT current_database()"))).scalar_one()
    assert cur == TEST_DB_NAME, f"SAFETY ABORT: expected {TEST_DB_NAME!r}, got {cur!r}"


@pytest_asyncio.fixture(autouse=True)
async def _verify_db_session_targets_ats_test(db_session):
    await assert_ats_test(db_session)


@pytest_asyncio.fixture
async def isolated_engine():
    """Fresh NullPool engine strictly verified to point at ats_test."""
    assert settings.POSTGRES_DB == TEST_DB_NAME
    eng = create_async_engine(settings.DATABASE_URL_ASYNC, poolclass=NullPool, future=True)
    assert eng.url.database == TEST_DB_NAME
    async with eng.connect() as conn:
        await assert_ats_test(conn)
    try:
        yield eng
    finally:
        await eng.dispose()


async def truncate_ats_test_tables(eng) -> None:
    """TRUNCATE all mapped tables ONLY after asserting current_database() == 'ats_test'."""
    async with eng.begin() as conn:
        await assert_ats_test(conn)
        names = [f'"{t.name}"' for t in Base.metadata.sorted_tables]
        if names:
            await conn.execute(text(f"TRUNCATE TABLE {', '.join(names)} RESTART IDENTITY CASCADE"))
