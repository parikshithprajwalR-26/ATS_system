import asyncio
import importlib
import os
import secrets
import sys
import types

# 1. Fail clearly if POSTGRES_PASSWORD is missing (no hardcoded default)
if not os.environ.get("POSTGRES_PASSWORD"):
    raise RuntimeError(
        "POSTGRES_PASSWORD environment variable must be set before running tests."
    )

# Runtime-generated test signing secret (DEF-036: no hardcoded fallback in app or tests)
os.environ.setdefault("AUTH_SECRET_KEY", secrets.token_hex(32))

# 2. Force test database BEFORE any app module loads settings or builds engine
os.environ["POSTGRES_DB"] = "ats_test"
os.environ.setdefault("POSTGRES_USER", "postgres")
os.environ.setdefault("POSTGRES_SERVER", "db" if os.path.exists("/.dockerenv") else "localhost")
os.environ.setdefault("POSTGRES_PORT", "5432" if os.path.exists("/.dockerenv") else "5433")
os.environ.setdefault("QDRANT_HOST", "qdrant" if os.path.exists("/.dockerenv") else "localhost")
os.environ.setdefault("QDRANT_PORT", "6333" if os.path.exists("/.dockerenv") else "6335")

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from qdrant_client.http.models import Distance, VectorParams

from app.core.config import settings
from app.core.database import Base, engine as app_engine, get_db
from main import app

# Obtain REAL module objects via importlib (avoids DEF-021 shadowing by app/services/__init__.py)
qdrant_mod = importlib.import_module("app.core.qdrant")
screening_mod = importlib.import_module("app.services.screening_service")
router_mod = importlib.import_module("app.api.v1.router")

assert isinstance(qdrant_mod, types.ModuleType)
assert isinstance(screening_mod, types.ModuleType)
assert isinstance(router_mod, types.ModuleType)
assert screening_mod is sys.modules["app.services.screening_service"]

TEST_DB_NAME = "ats_test"
TEST_COLLECTION = "resumes_test"

# Module-level safety guards: DB names
assert settings.POSTGRES_DB == TEST_DB_NAME, (
    f"Expected POSTGRES_DB={TEST_DB_NAME!r}, got {settings.POSTGRES_DB!r}"
)
assert app_engine.url.database == TEST_DB_NAME, (
    f"Expected app_engine DB={TEST_DB_NAME!r}, got {app_engine.url.database!r}"
)

# Module-level Qdrant collection patches on REAL modules (applies to every test)
qdrant_mod.COLLECTION_NAME = TEST_COLLECTION
screening_mod.COLLECTION_NAME = TEST_COLLECTION
router_mod.COLLECTION_NAME = TEST_COLLECTION

assert qdrant_mod.COLLECTION_NAME == TEST_COLLECTION
assert screening_mod.COLLECTION_NAME == TEST_COLLECTION
assert router_mod.COLLECTION_NAME == TEST_COLLECTION
assert qdrant_mod.COLLECTION_NAME != "resumes"
assert screening_mod.COLLECTION_NAME != "resumes"
assert router_mod.COLLECTION_NAME != "resumes"

# Save original unguarded factory for session-level read-only count checks & resumes_test lifecycle
_raw_get_qdrant_client = qdrant_mod.get_qdrant_client

_GUARDED_WRITE_OR_SEARCH_METHODS = frozenset({
    "upsert",
    "delete",
    "set_payload",
    "overwrite_payload",
    "delete_payload",
    "clear_payload",
    "search",
    "query_points",
    "create_payload_index",
    "delete_payload_index",
    "create_collection",
    "delete_collection",
    "recreate_collection",
})


def _is_allowed_collection(col: str) -> bool:
    """Only 'resumes_test' and 'resumes_test_*' collections may be written/searched/managed."""
    return isinstance(col, str) and (col == TEST_COLLECTION or col.startswith(f"{TEST_COLLECTION}_"))


class _GuardedQdrantClient:
    """Wraps a real QdrantClient; records and blocks any write/search outside resumes_test*."""

    def __init__(self, real_client, violations: list[str], call_log: list[tuple[str, str]]):
        self._real = real_client
        self._violations = violations
        self._call_log = call_log

    def _extract_collection_name(self, args, kwargs):
        if "collection_name" in kwargs:
            return kwargs["collection_name"]
        if args and isinstance(args[0], str):
            return args[0]
        return None

    def __getattr__(self, name: str):
        attr = getattr(self._real, name)
        if not callable(attr):
            return attr

        def _wrapped(*args, **kwargs):
            col = self._extract_collection_name(args, kwargs)
            if col is not None:
                self._call_log.append((name, col))
                if name in _GUARDED_WRITE_OR_SEARCH_METHODS and not _is_allowed_collection(col):
                    msg = (
                        f"Qdrant isolation violation: {name}(collection_name={col!r}) "
                        f"must equal {TEST_COLLECTION!r} or start with '{TEST_COLLECTION}_'"
                    )
                    self._violations.append(msg)
                    raise RuntimeError(msg)
            return attr(*args, **kwargs)

        return _wrapped


# Dedicated NullPool engine so asyncpg connections never cross pytest-asyncio event loops
test_engine = create_async_engine(
    settings.DATABASE_URL_ASYNC,
    poolclass=NullPool,
    future=True,
)
assert test_engine.url.database == TEST_DB_NAME, (
    f"Expected test_engine DB={TEST_DB_NAME!r}, got {test_engine.url.database!r}"
)


async def _init_test_schema():
    async with test_engine.begin() as conn:
        current_db = (await conn.execute(text("SELECT current_database()"))).scalar_one()
        assert current_db == TEST_DB_NAME, (
            f"Refusing to migrate non-test database: {current_db!r}"
        )
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text(
                "ALTER TABLE screening_evaluations "
                "ADD COLUMN IF NOT EXISTS eval_type VARCHAR(50) NOT NULL DEFAULT 'recruiter_screening'"
            )
        )


async def _cleanup_test_tables():
    async with test_engine.begin() as conn:
        current_db = (await conn.execute(text("SELECT current_database()"))).scalar_one()
        assert current_db == TEST_DB_NAME, (
            f"Refusing to TRUNCATE non-test database: {current_db!r}"
        )
        table_names = [f'"{t.name}"' for t in Base.metadata.sorted_tables]
        if table_names:
            await conn.execute(
                text(f"TRUNCATE TABLE {', '.join(table_names)} RESTART IDENTITY CASCADE")
            )
    await test_engine.dispose()


@pytest.fixture(autouse=True)
def guard_qdrant_collection():
    """Wrap get_qdrant_client everywhere; fail teardown even if code under test swallows errors."""
    violations: list[str] = []
    call_log: list[tuple[str, str]] = []

    def _guarded_factory():
        return _GuardedQdrantClient(_raw_get_qdrant_client(), violations, call_log)

    old_q = qdrant_mod.get_qdrant_client
    old_s = screening_mod.get_qdrant_client
    old_r = router_mod.get_qdrant_client

    qdrant_mod.get_qdrant_client = _guarded_factory
    screening_mod.get_qdrant_client = _guarded_factory
    router_mod.get_qdrant_client = _guarded_factory

    try:
        yield {"violations": violations, "call_log": call_log}
    finally:
        qdrant_mod.get_qdrant_client = old_q
        screening_mod.get_qdrant_client = old_s
        router_mod.get_qdrant_client = old_r

    assert not violations, f"Qdrant isolation violation(s): {violations}"


@pytest.fixture(scope="session", autouse=True)
def verify_real_resumes_count_unchanged():
    """Session-level read-only check that real Qdrant 'resumes' count never changes."""
    try:
        client = _raw_get_qdrant_client()
        start_count = client.get_collection("resumes").points_count
    except Exception as exc:
        pytest.skip(f"Qdrant unavailable for session resumes count check: {exc}")

    yield start_count

    end_client = _raw_get_qdrant_client()
    end_count = end_client.get_collection("resumes").points_count
    end_collections = sorted(c.name for c in end_client.get_collections().collections)
    assert end_count == start_count, (
        f"Real Qdrant 'resumes' collection count changed during test run: {start_count} -> {end_count}"
    )
    extra_leftovers = [c for c in end_collections if c != "resumes" and c != TEST_COLLECTION]
    assert not extra_leftovers, (
        f"Leftover temporary Qdrant test collection(s) found at session end: {extra_leftovers}"
    )


@pytest.fixture(scope="session")
def db_test_engine():
    """Expose the dedicated NullPool ats_test engine without importing from conftest."""
    return test_engine


@pytest.fixture(scope="session")
def prod_job_postings_snapshot():
    """Snapshot ats_db job_postings count at session start (read-only) and verify at end."""
    prod_url = (
        f"postgresql+asyncpg://{settings.POSTGRES_USER}:{os.environ['POSTGRES_PASSWORD']}"
        f"@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/ats_db"
    )

    async def _read_count():
        prod_engine = create_async_engine(prod_url, poolclass=NullPool, future=True)
        try:
            async with prod_engine.connect() as conn:
                await conn.execute(text("SET TRANSACTION READ ONLY"))
                db_name = (await conn.execute(text("SELECT current_database()"))).scalar_one()
                count = (await conn.execute(text("SELECT COUNT(*) FROM job_postings"))).scalar_one()
            return db_name, count
        finally:
            await prod_engine.dispose()

    db_name, start_count = asyncio.run(_read_count())
    assert db_name == "ats_db"
    yield {"db_name": db_name, "start_count": start_count, "read_count": lambda: asyncio.run(_read_count())}
    end_db_name, end_count = asyncio.run(_read_count())
    assert end_db_name == "ats_db"
    assert end_count == start_count, (
        f"ats_db job_postings count changed during test session: {start_count} -> {end_count}"
    )


@pytest.fixture
def extra_qdrant_collection():
    """Factory creating temporary resumes_test_<case> collections deleted at teardown."""
    created: list[str] = []
    client = _raw_get_qdrant_client()

    def _create(suffix: str, size: int = qdrant_mod.VECTOR_SIZE, distance=Distance.COSINE) -> str:
        name = f"{TEST_COLLECTION}_{suffix}"
        assert _is_allowed_collection(name) and name != TEST_COLLECTION
        existing = {c.name for c in client.get_collections().collections}
        if name in existing:
            client.delete_collection(collection_name=name)
        client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=size, distance=distance),
        )
        created.append(name)
        return name

    def _track(suffix: str) -> str:
        """Track a resumes_test_<case> collection created by code under test for cleanup."""
        name = f"{TEST_COLLECTION}_{suffix}"
        assert _is_allowed_collection(name) and name != TEST_COLLECTION
        created.append(name)
        return name

    yield {"create": _create, "track": _track, "client": client}

    existing = {c.name for c in client.get_collections().collections}
    for name in reversed(created):
        if name in existing:
            client.delete_collection(collection_name=name)


@pytest.fixture(scope="session")
def isolate_qdrant_collection():
    """Ensure resumes_test exists for Qdrant tests; skip clearly if unreachable; delete at end."""
    try:
        client = _raw_get_qdrant_client()
        existing = {c.name for c in client.get_collections().collections}
        if TEST_COLLECTION not in existing:
            client.create_collection(
                collection_name=TEST_COLLECTION,
                vectors_config=VectorParams(size=qdrant_mod.VECTOR_SIZE, distance=Distance.COSINE),
            )
    except Exception as exc:
        pytest.skip(f"Qdrant unavailable for integration test: {exc}")

    yield client

    client.delete_collection(collection_name=TEST_COLLECTION)


@pytest.fixture(scope="session")
def prepare_test_database():
    """Sync session fixture: creates schema once via asyncio.run and TRUNCATEs ats_test at end."""
    asyncio.run(_init_test_schema())
    yield
    asyncio.run(_cleanup_test_tables())


@pytest_asyncio.fixture
async def db_session(prepare_test_database):
    """Per-test transaction with SAVEPOINT support so even route-level commit() rolls back."""
    async with test_engine.connect() as conn:
        trans = await conn.begin()
        async with AsyncSession(
            bind=conn,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as session:
            yield session
        await trans.rollback()


@pytest_asyncio.fixture
async def recruiter_headers(db_session):
    """Create a synthetic recruiter user in ats_test and return Authorization: Bearer headers."""
    from sqlalchemy import select
    from app.models.db_models import User

    auth_mod = importlib.import_module("app.services.auth_service")
    email = "__fixture_recruiter__@test.local"
    u = (await db_session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not u:
        u = User(name="Fixture Recruiter", email=email, password_hash=auth_mod.hash_password("FixPass!1"), role="recruiter")
        db_session.add(u)
        await db_session.flush()
    tok = auth_mod.generate_auth_token(u.id, u.email, "recruiter")
    return {"Authorization": f"Bearer {tok}"}


@pytest_asyncio.fixture
async def candidate_headers(db_session):
    """Create a synthetic candidate user in ats_test and return Authorization: Bearer headers."""
    from sqlalchemy import select
    from app.models.db_models import User

    auth_mod = importlib.import_module("app.services.auth_service")
    email = "__fixture_candidate__@test.local"
    u = (await db_session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not u:
        u = User(name="Fixture Candidate", email=email, password_hash=auth_mod.hash_password("FixPass!1"), role="candidate")
        db_session.add(u)
        await db_session.flush()
    tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")
    return {"Authorization": f"Bearer {tok}"}


@pytest_asyncio.fixture
async def client(db_session, isolate_qdrant_collection):
    """In-process AsyncClient wired to the rolled-back test DB session and resumes_test Qdrant."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
