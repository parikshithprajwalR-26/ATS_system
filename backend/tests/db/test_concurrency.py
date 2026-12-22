"""
Phase 4 - Concurrency tests on PostgreSQL ats_test (separate engine, real commits).

Always TRUNCATEs ats_test tables in teardown AFTER asserting current_database() == 'ats_test'.
"""

import asyncio
import importlib

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.db_models import JobPosting, Resume, ScreeningDispute, ScreeningEvaluation, User
from main import app
from tests.db.conftest import assert_ats_test, truncate_ats_test_tables

auth_mod = importlib.import_module("app.services.auth_service")


@pytest.mark.integration
class TestConcurrency:
    async def test_concurrent_unique_email_inserts_exactly_one_succeeds(self, isolated_engine):
        try:
            async def _insert(tag: str):
                async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                    await assert_ats_test(s)
                    s.add(User(name=tag, email="race@test.local", password_hash="h"))
                    try:
                        await s.commit()
                        return "ok"
                    except IntegrityError:
                        await s.rollback()
                        return "integrity_error"

            results = await asyncio.gather(_insert("U1"), _insert("U2"))
            assert sorted(results) == ["integrity_error", "ok"]
        finally:
            await truncate_ats_test_tables(isolated_engine)

    async def test_ten_concurrent_distinct_job_inserts_all_present(self, isolated_engine):
        try:
            async def _insert(i: int):
                async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                    await assert_ats_test(s)
                    s.add(JobPosting(title=f"Concurrent Job {i}", description=f"Desc {i}"))
                    await s.commit()

            await asyncio.gather(*[_insert(i) for i in range(10)])
            async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                cnt = (await s.execute(select(func.count(JobPosting.id)))).scalar_one()
                assert cnt == 10
        finally:
            await truncate_ats_test_tables(isolated_engine)

    async def test_concurrent_duplicate_disputes_race_char_def_064(self, isolated_engine):
        """Characterizes how many dispute rows survive two concurrent POST /disputes calls."""
        async def _override_get_db():
            async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                await assert_ats_test(s)
                yield s

        try:
            async with AsyncSession(isolated_engine, expire_on_commit=False) as seed_s:
                await assert_ats_test(seed_s)
                u = User(name="Race", email="racedisp@test.local", password_hash=auth_mod.hash_password("Pw1!"), role="candidate")
                r = Resume(candidate_name="Race", email="racedisp@test.local", raw_text="cv")
                j = JobPosting(title="J", description="jd")
                seed_s.add_all([u, r, j])
                await seed_s.flush()
                ev = ScreeningEvaluation(resume_id=r.id, job_id=j.id, overall_score=60, semantic_similarity=60, skill_match_score=60, experience_score=60)
                seed_s.add(ev)
                await seed_s.commit()
                tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")
                ev_id = ev.id

            app.dependency_overrides[get_db] = _override_get_db
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac1, \
                       httpx.AsyncClient(transport=transport, base_url="http://test") as ac2:
                payload = {
                    "evaluation_id": ev_id,
                    "candidate_email": "racedisp@test.local",
                    "reason_category": "other",
                    "explanation": "Concurrent dispute race check.",
                }
                hdrs = {"Authorization": f"Bearer {tok}"}
                resps = await asyncio.gather(
                    ac1.post("/api/v1/disputes", data=payload, headers=hdrs),
                    ac2.post("/api/v1/disputes", data=payload, headers=hdrs),
                )
            async with AsyncSession(isolated_engine, expire_on_commit=False) as vs:
                cnt = (await vs.execute(select(func.count(ScreeningDispute.id)))).scalar_one()
            print(f"CONCURRENT_DISPUTE_STATUSES={[r.status_code for r in resps]} ROWS={cnt}")
            assert cnt in (1, 2)
        finally:
            app.dependency_overrides.pop(get_db, None)
            await truncate_ats_test_tables(isolated_engine)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-064: concurrent duplicate POST /disputes creates 2 rows (no partial unique index)")
    async def test_spec_concurrent_duplicate_disputes_only_one_created(self, isolated_engine):
        async def _override_get_db():
            async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
                await assert_ats_test(s)
                yield s

        try:
            async with AsyncSession(isolated_engine, expire_on_commit=False) as seed_s:
                await assert_ats_test(seed_s)
                u = User(name="RaceSpec", email="racespec@test.local", password_hash=auth_mod.hash_password("Pw1!"), role="candidate")
                r = Resume(candidate_name="RaceSpec", email="racespec@test.local", raw_text="cv")
                j = JobPosting(title="JS", description="jd")
                seed_s.add_all([u, r, j])
                await seed_s.flush()
                ev = ScreeningEvaluation(resume_id=r.id, job_id=j.id, overall_score=60, semantic_similarity=60, skill_match_score=60, experience_score=60)
                seed_s.add(ev)
                await seed_s.commit()
                tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")
                ev_id = ev.id

            app.dependency_overrides[get_db] = _override_get_db
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac1, \
                       httpx.AsyncClient(transport=transport, base_url="http://test") as ac2:
                payload = {
                    "evaluation_id": ev_id,
                    "candidate_email": "racespec@test.local",
                    "reason_category": "other",
                    "explanation": "Concurrent dispute spec check.",
                }
                hdrs = {"Authorization": f"Bearer {tok}"}
                await asyncio.gather(
                    ac1.post("/api/v1/disputes", data=payload, headers=hdrs),
                    ac2.post("/api/v1/disputes", data=payload, headers=hdrs),
                )
            async with AsyncSession(isolated_engine, expire_on_commit=False) as vs:
                cnt = (await vs.execute(select(func.count(ScreeningDispute.id)))).scalar_one()
            assert cnt == 1, f"Expected 1 dispute row under concurrency, got {cnt}"
        finally:
            app.dependency_overrides.pop(get_db, None)
            await truncate_ats_test_tables(isolated_engine)
