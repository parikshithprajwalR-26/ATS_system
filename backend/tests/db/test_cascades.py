"""
Phase 4 - Cascade delete tests (ORM session.delete vs raw SQL DELETE) on ats_test.
"""

import pytest
from sqlalchemy import select, text

from app.models.db_models import (
    AuditLog,
    JobApplication,
    JobPosting,
    Resume,
    ScreeningDispute,
    ScreeningEvaluation,
    User,
)
from tests.db.conftest import assert_ats_test


async def _make_graph(db_session):
    u = User(name="U", email="cas@test.local", password_hash="h")
    r = Resume(candidate_name="C", raw_text="cv")
    j = JobPosting(title="J", description="jd")
    db_session.add_all([u, r, j])
    await db_session.flush()

    ev = ScreeningEvaluation(resume_id=r.id, job_id=j.id, overall_score=70, semantic_similarity=70, skill_match_score=70, experience_score=70)
    ja = JobApplication(user_id=u.id, user_email=u.email, company_name="Co", job_title="Role", status="applied")
    db_session.add_all([ev, ja])
    await db_session.flush()

    disp = ScreeningDispute(evaluation_id=ev.id, candidate_email=u.email, reason_category="other", explanation="x" * 12)
    al = AuditLog(event_type="screening_created", entity_type="screening_evaluation", entity_id=ev.id)
    db_session.add_all([disp, al])
    await db_session.flush()
    return u, r, j, ev, ja, disp, al


@pytest.mark.integration
class TestCascades:
    async def test_sql_delete_resume_cascades_evals_and_disputes_keeps_audit(self, db_session):
        await assert_ats_test(db_session)
        _u, r, _j, ev, _ja, disp, al = await _make_graph(db_session)
        ev_id, disp_id, al_id = ev.id, disp.id, al.id
        await db_session.execute(text("DELETE FROM resumes WHERE id = :id"), {"id": r.id})
        await db_session.flush()
        db_session.expire_all()
        assert (await db_session.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == ev_id))).scalar_one_or_none() is None
        assert (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == disp_id))).scalar_one_or_none() is None
        # DEF-059 mechanism: audit_logs has no FK, so row survives deletion
        assert (await db_session.execute(select(AuditLog).where(AuditLog.id == al_id))).scalar_one_or_none() is not None

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-068: ORM delete(Resume) nulls evaluation_id on ScreeningDispute and fails NOT NULL")
    async def test_spec_orm_delete_resume_cascades_disputes(self, db_session):
        from sqlalchemy.exc import IntegrityError
        await assert_ats_test(db_session)
        _u, r, _j, ev, _ja, disp, _al = await _make_graph(db_session)
        ev_id, disp_id = ev.id, disp.id
        try:
            async with db_session.begin_nested():
                await db_session.delete(r)
                await db_session.flush()
        except IntegrityError as exc:
            assert False, f"ORM cascade crashed with IntegrityError: {exc.orig}"
        assert (await db_session.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == ev_id))).scalar_one_or_none() is None
        assert (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == disp_id))).scalar_one_or_none() is None

    async def test_sql_delete_job_cascades_evals(self, db_session):
        await assert_ats_test(db_session)
        _u, _r, j, ev, _ja, disp, _al = await _make_graph(db_session)
        ev_id, disp_id = ev.id, disp.id
        await db_session.execute(text("DELETE FROM job_postings WHERE id = :id"), {"id": j.id})
        await db_session.flush()
        db_session.expire_all()
        assert (await db_session.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == ev_id))).scalar_one_or_none() is None
        assert (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == disp_id))).scalar_one_or_none() is None

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-068: ORM delete(JobPosting) nulls evaluation_id on ScreeningDispute and fails NOT NULL")
    async def test_spec_orm_delete_job_cascades_disputes(self, db_session):
        from sqlalchemy.exc import IntegrityError
        await assert_ats_test(db_session)
        _u, _r, j, ev, _ja, disp, _al = await _make_graph(db_session)
        ev_id, disp_id = ev.id, disp.id
        try:
            async with db_session.begin_nested():
                await db_session.delete(j)
                await db_session.flush()
        except IntegrityError as exc:
            assert False, f"ORM cascade crashed with IntegrityError: {exc.orig}"
        assert (await db_session.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == ev_id))).scalar_one_or_none() is None
        assert (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == disp_id))).scalar_one_or_none() is None

    async def test_sql_delete_user_cascades_applications(self, db_session):
        await assert_ats_test(db_session)
        u, _r, _j, _ev, ja, _disp, _al = await _make_graph(db_session)
        ja_id = ja.id
        await db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": u.id})
        await db_session.flush()
        db_session.expire_all()
        assert (await db_session.execute(select(JobApplication).where(JobApplication.id == ja_id))).scalar_one_or_none() is None

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-069: ORM delete(User) leaves JobApplication behind with user_id=NULL")
    async def test_spec_orm_delete_user_cascades_applications(self, db_session):
        await assert_ats_test(db_session)
        u, _r, _j, _ev, ja, _disp, _al = await _make_graph(db_session)
        ja_id = ja.id
        await db_session.delete(u)
        await db_session.flush()
        db_session.expire_all()
        assert (await db_session.execute(select(JobApplication).where(JobApplication.id == ja_id))).scalar_one_or_none() is None
