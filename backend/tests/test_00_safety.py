import importlib
import os
import subprocess
import sys
import types

import pytest
from qdrant_client.http.models import PointStruct
from sqlalchemy import select, text

from app.core.config import settings
from app.core.database import engine as app_engine
from app.models.db_models import JobPosting

qdrant_mod = importlib.import_module("app.core.qdrant")
screening_mod = importlib.import_module("app.services.screening_service")
router_mod = importlib.import_module("app.api.v1.router")

FLUSH_SENTINEL_TITLE = "__safety_flush_sentinel__"
COMMIT_SENTINEL_TITLE = "__safety_commit_sentinel__"


async def _insert_and_commit(session, title: str):
    job = JobPosting(
        title=title,
        department="Safety Test",
        description="Synthetic row inserted inside a helper that calls commit().",
        required_skills=["Python"],
        optional_skills=[],
        min_experience_years=1.0,
    )
    session.add(job)
    await session.commit()


@pytest.mark.integration
async def test_a_engine_and_settings_target_ats_test(db_session, db_test_engine):
    assert settings.POSTGRES_DB == "ats_test"
    assert app_engine.url.database == "ats_test"
    assert db_test_engine.url.database == "ats_test"
    current_db = (await db_session.execute(text("SELECT current_database()"))).scalar_one()
    assert current_db == "ats_test"


@pytest.mark.unit
def test_b_qdrant_collection_patched_without_fixture():
    # Explicitly verify REAL module objects (not shadowed singleton instance from DEF-021)
    assert isinstance(qdrant_mod, types.ModuleType)
    assert isinstance(screening_mod, types.ModuleType)
    assert isinstance(router_mod, types.ModuleType)
    assert screening_mod is sys.modules["app.services.screening_service"]
    assert qdrant_mod.COLLECTION_NAME == "resumes_test"
    assert screening_mod.COLLECTION_NAME == "resumes_test"
    assert router_mod.COLLECTION_NAME == "resumes_test"
    assert qdrant_mod.COLLECTION_NAME != "resumes"
    assert screening_mod.COLLECTION_NAME != "resumes"
    assert router_mod.COLLECTION_NAME != "resumes"


@pytest.mark.integration
async def test_c1_insert_row_without_commit(db_session):
    job = JobPosting(
        title=FLUSH_SENTINEL_TITLE,
        department="Safety Test",
        description="Synthetic row for rollback verification (flush only).",
        required_skills=["Python"],
        optional_skills=[],
        min_experience_years=1.0,
    )
    db_session.add(job)
    await db_session.flush()

    found = (
        await db_session.execute(select(JobPosting).where(JobPosting.title == FLUSH_SENTINEL_TITLE))
    ).scalar_one_or_none()
    assert found is not None


@pytest.mark.integration
async def test_c2_flushed_row_is_rolled_back(db_session):
    found = (
        await db_session.execute(select(JobPosting).where(JobPosting.title == FLUSH_SENTINEL_TITLE))
    ).scalar_one_or_none()
    assert found is None


@pytest.mark.integration
async def test_d1_insert_row_with_commit(db_session):
    await _insert_and_commit(db_session, COMMIT_SENTINEL_TITLE)

    found = (
        await db_session.execute(select(JobPosting).where(JobPosting.title == COMMIT_SENTINEL_TITLE))
    ).scalar_one_or_none()
    assert found is not None


@pytest.mark.integration
async def test_d2_committed_row_is_rolled_back(db_session):
    found = (
        await db_session.execute(select(JobPosting).where(JobPosting.title == COMMIT_SENTINEL_TITLE))
    ).scalar_one_or_none()
    assert found is None


@pytest.mark.integration
def test_e_production_ats_db_job_postings_untouched(prod_job_postings_snapshot):
    db_name, current_count = prod_job_postings_snapshot["read_count"]()
    assert db_name == "ats_db"
    assert current_count == prod_job_postings_snapshot["start_count"]


@pytest.mark.integration
async def test_f_health_endpoint_returns_expected_json(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "healthy",
        "service": "ATS ML & Screening API",
        "version": "3.0-Explainable",
    }


@pytest.mark.integration
def test_g_qdrant_resumes_point_count_unchanged(isolate_qdrant_collection):
    q_client = isolate_qdrant_collection
    assert qdrant_mod.COLLECTION_NAME == "resumes_test"

    before_count = q_client.get_collection("resumes").points_count

    unit_vec = [1.0] + [0.0] * (qdrant_mod.VECTOR_SIZE - 1)
    q_client.upsert(
        collection_name=qdrant_mod.COLLECTION_NAME,
        points=[PointStruct(id=999999, vector=unit_vec, payload={"source": "safety_test"})],
    )
    test_count = q_client.get_collection("resumes_test").points_count
    assert test_count >= 1

    after_count = q_client.get_collection("resumes").points_count
    assert after_count == before_count


@pytest.mark.integration
def test_h_qdrant_guard_catches_and_fails_swallowed_write_to_resumes():
    """Run a nested pytest under tests/ proving guard catches upsert('resumes') even when swallowed."""
    import shutil
    tests_dir = os.path.dirname(__file__)
    probe_dir = os.path.join(tests_dir, "_guard_probe_tmp")
    os.makedirs(probe_dir, exist_ok=True)
    nested = os.path.join(probe_dir, "test_nested_violation.py")
    try:
        with open(nested, "w", encoding="utf-8") as f:
            f.write(
                "import importlib\n"
                "def test_deliberate_violation():\n"
                "    qm = importlib.import_module('app.core.qdrant')\n"
                "    try:\n"
                "        qm.get_qdrant_client().upsert(collection_name='resumes', points=[])\n"
                "    except RuntimeError:\n"
                "        pass\n"
            )
        result = subprocess.run(
            [
                sys.executable, "-m", "pytest",
                nested,
                "--rootdir", os.path.dirname(tests_dir),
                "-o", "addopts=",
                "-q",
            ],
            capture_output=True,
            text=True,
            env=os.environ.copy(),
        )
        assert result.returncode != 0, f"Expected nested violation test to fail; stdout={result.stdout}"
        assert "Qdrant isolation violation" in (result.stdout + result.stderr), (
            f"Guard message missing; stdout={result.stdout}\nstderr={result.stderr}"
        )
    finally:
        shutil.rmtree(probe_dir, ignore_errors=True)


@pytest.mark.unit
def test_i_qdrant_guard_allows_resumes_test_prefix_and_rejects_resumes(request):
    """Verify extended guard allows resumes_test and resumes_test_* only, rejecting 'resumes'."""
    from unittest.mock import MagicMock

    root_conftest_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "conftest.py"))
    ct = next(
        p for p in request.config.pluginmanager.get_plugins()
        if getattr(p, "__file__", None) and os.path.abspath(p.__file__) == root_conftest_path
    )

    assert ct._is_allowed_collection("resumes_test") is True
    assert ct._is_allowed_collection("resumes_test_dim128") is True
    assert ct._is_allowed_collection("resumes") is False
    assert ct._is_allowed_collection("resumes_prod") is False
    assert ct._is_allowed_collection("resumes_testfoo") is False

    fake_client = MagicMock()
    violations = []
    call_log = []
    guarded = ct._GuardedQdrantClient(fake_client, violations, call_log)

    # Allowed names succeed
    guarded.upsert(collection_name="resumes_test", points=[])
    guarded.upsert(collection_name="resumes_test_case1", points=[])
    guarded.create_collection(collection_name="resumes_test_case2")
    guarded.delete_collection(collection_name="resumes_test_case2")
    assert violations == []

    # Disallowed names raise RuntimeError and record violation
    for bad_col in ("resumes", "resumes_prod", "resumes_testfoo"):
        with pytest.raises(RuntimeError, match="Qdrant isolation violation"):
            guarded.upsert(collection_name=bad_col, points=[])
    with pytest.raises(RuntimeError, match="Qdrant isolation violation"):
        guarded.delete_collection(collection_name="resumes")
    assert len(violations) == 4
