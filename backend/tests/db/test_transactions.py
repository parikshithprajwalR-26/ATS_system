"""
Phase 4 - Transaction semantics, savepoint rollback, commit visibility, and DEF-067 verification.
"""

import importlib
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.db_models import JobPosting, Resume, ScreeningEvaluation
from main import app
from tests.db.conftest import assert_ats_test, truncate_ats_test_tables

router_mod = importlib.import_module("app.api.v1.router")


@pytest.mark.integration
class TestTransactions:
    async def test_savepoint_rollback_preserves_outer_work(self, db_session):
        await assert_ats_test(db_session)
        outer = JobPosting(title="Outer Job", description="keep")
        db_session.add(outer)
        await db_session.flush()

        try:
            async with db_session.begin_nested():
                db_session.add(JobPosting(title="Inner Job", description="discard"))
                await db_session.flush()
                raise RuntimeError("abort inner savepoint")
        except RuntimeError:
            pass

        titles = (await db_session.execute(select(JobPosting.title))).scalars().all()
        assert "Outer Job" in titles
        assert "Inner Job" not in titles

    async def test_flush_rollback_and_commit_visibility_second_session(self, isolated_engine):
        try:
            async with AsyncSession(isolated_engine, expire_on_commit=False) as s1:
                await assert_ats_test(s1)
                s1.add(JobPosting(title="Uncommitted", description="gone"))
                await s1.flush()
                await s1.rollback()

            async with AsyncSession(isolated_engine, expire_on_commit=False) as s2:
                await assert_ats_test(s2)
                found = (await s2.execute(select(JobPosting).where(JobPosting.title == "Uncommitted"))).scalar_one_or_none()
                assert found is None

            async with AsyncSession(isolated_engine, expire_on_commit=False) as s1:
                s1.add(JobPosting(title="Committed", description="visible"))
                await s1.commit()

            async with AsyncSession(isolated_engine, expire_on_commit=False) as s2:
                found = (await s2.execute(select(JobPosting).where(JobPosting.title == "Committed"))).scalar_one_or_none()
                assert found is not None
        finally:
            await truncate_ats_test_tables(isolated_engine)

    async def test_get_db_rolls_back_on_mid_handler_exception_def_067(self, isolated_engine):
        """
        Verify DEF-067: in POST /api/v1/screen, router adds ScreeningEvaluation and
        calls db.flush() (router.py:719-720), then calls audit_service.record_event().
        Patching record_event to raise verifies whether get_db() closing the session
        rolls back the flushed ScreeningEvaluation row.
        """
        async def _override_get_db():
            async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                await assert_ats_test(s)
                try:
                    yield s
                finally:
                    await s.close()

        # Seed Resume + JobPosting + Recruiter in a committed transaction first
        auth_mod = __import__("importlib").import_module("app.services.auth_service")
        from app.models.db_models import User
        async with AsyncSession(isolated_engine, expire_on_commit=False) as seed_s:
            await assert_ats_test(seed_s)
            u = User(name="Rb Rec", email="rbrec@test.local", password_hash=auth_mod.hash_password("Pw1!"), role="recruiter")
            r = Resume(candidate_name="Rb Cand", raw_text="Python FastAPI", skills=["Python"])
            j = JobPosting(title="Rb Job", description="Python", required_skills=["Python"])
            seed_s.add_all([u, r, j])
            await seed_s.commit()
            rid, jid = r.id, j.id
            rec_headers = {"Authorization": f"Bearer {auth_mod.generate_auth_token(u.id, u.email, 'recruiter')}"}

        app.dependency_overrides[get_db] = _override_get_db
        try:
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            with patch.object(router_mod.audit_service, "record_event", side_effect=RuntimeError("boom after db.add+flush")):
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                    resp = await ac.post("/api/v1/screen", data={"resume_id": rid, "job_id": jid}, headers=rec_headers)
            assert resp.status_code == 500

            async with AsyncSession(isolated_engine, expire_on_commit=False) as verify_s:
                await assert_ats_test(verify_s)
                rows = (await verify_s.execute(select(ScreeningEvaluation))).scalars().all()
                assert rows == []
        finally:
            app.dependency_overrides.pop(get_db, None)
            await truncate_ats_test_tables(isolated_engine)
