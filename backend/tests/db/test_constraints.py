"""
Phase 4 - Database constraint verification against PostgreSQL ats_test.

Uses db_session with begin_nested() savepoints so expected IntegrityError /
DataError exceptions never poison the outer test transaction.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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


async def _seed_basic_eval(db_session):
    r = Resume(candidate_name="Base", raw_text="Base resume")
    j = JobPosting(title="Base Job", description="Base desc")
    db_session.add_all([r, j])
    await db_session.flush()
    ev = ScreeningEvaluation(
        resume_id=r.id,
        job_id=j.id,
        overall_score=50.0,
        semantic_similarity=50.0,
        skill_match_score=50.0,
        experience_score=50.0,
    )
    db_session.add(ev)
    await db_session.flush()
    return r, j, ev


@pytest.mark.integration
class TestUniqueAndForeignKeys:
    async def test_unique_users_email_exact_duplicate_raises(self, db_session):
        await assert_ats_test(db_session)
        db_session.add(User(name="A", email="dup@test.local", password_hash="h"))
        await db_session.flush()

        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                db_session.add(User(name="B", email="dup@test.local", password_hash="h"))
                await db_session.flush()

    async def test_case_insensitive_duplicate_email_accepted_char_def_061(self, db_session):
        await assert_ats_test(db_session)
        db_session.add(User(name="Lower", email="alice@test.local", password_hash="h"))
        await db_session.flush()
        db_session.add(User(name="Mixed", email="Alice@test.local", password_hash="h"))
        await db_session.flush()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-061: users.email UNIQUE is case-sensitive only")
    async def test_spec_users_email_unique_case_insensitive(self, db_session):
        await assert_ats_test(db_session)
        db_session.add(User(name="Lower", email="ci@test.local", password_hash="h"))
        await db_session.flush()
        raised = False
        try:
            async with db_session.begin_nested():
                db_session.add(User(name="Upper", email="CI@test.local", password_hash="h"))
                await db_session.flush()
        except IntegrityError:
            raised = True
        assert raised, "Expected IntegrityError for case-insensitive duplicate email"

    @pytest.mark.parametrize("factory_name", [
        "eval_bad_resume",
        "eval_bad_job",
        "app_bad_user",
        "dispute_bad_eval",
    ])
    async def test_fk_violations_raise_integrity_error(self, db_session, factory_name):
        await assert_ats_test(db_session)
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                if factory_name == "eval_bad_resume":
                    db_session.add(ScreeningEvaluation(resume_id=999999, overall_score=1, semantic_similarity=1, skill_match_score=1, experience_score=1))
                elif factory_name == "eval_bad_job":
                    r = Resume(raw_text="ok")
                    db_session.add(r)
                    await db_session.flush()
                    db_session.add(ScreeningEvaluation(resume_id=r.id, job_id=999999, overall_score=1, semantic_similarity=1, skill_match_score=1, experience_score=1))
                elif factory_name == "app_bad_user":
                    db_session.add(JobApplication(user_id=999999, company_name="C", job_title="T", status="applied"))
                elif factory_name == "dispute_bad_eval":
                    db_session.add(ScreeningDispute(evaluation_id=999999, candidate_email="a@b.c", reason_category="other", explanation="x" * 10))
                await db_session.flush()

    async def test_audit_log_missing_entity_id_and_app_null_user_accepted_char(self, db_session):
        await assert_ats_test(db_session)
        # DEF-059 mechanism: no FK on audit_logs.entity_id
        al = AuditLog(event_type="screening_created", entity_type="screening_evaluation", entity_id=999888)
        db_session.add(al)
        # DEF-060 mechanism: job_applications.user_id is nullable
        ja = JobApplication(user_id=None, user_email="orphan@test.local", company_name="C", job_title="T", status="applied")
        db_session.add(ja)
        await db_session.flush()
        assert al.id is not None and ja.id is not None


@pytest.mark.integration
class TestNotNullAndMissingChecks:
    @pytest.mark.parametrize("table_cls,kwargs,expected_col", [
        (User, dict(name=None, email="n1@t.local", password_hash="h"), "name"),
        (User, dict(name="N", email=None, password_hash="h"), "email"),
        (User, dict(name="N", email="n3@t.local", password_hash=None), "password_hash"),
        (JobPosting, dict(title=None, description="d"), "title"),
        (JobPosting, dict(title="T", description=None), "description"),
        (Resume, dict(raw_text=None), "raw_text"),
        (ScreeningEvaluation, dict(resume_id=None, overall_score=1, semantic_similarity=1, skill_match_score=1, experience_score=1), "resume_id"),
        (ScreeningEvaluation, dict(overall_score=None, semantic_similarity=1, skill_match_score=1, experience_score=1), "overall_score"),
        (ScreeningEvaluation, dict(overall_score=1, semantic_similarity=None, skill_match_score=1, experience_score=1), "semantic_similarity"),
        (ScreeningEvaluation, dict(overall_score=1, semantic_similarity=1, skill_match_score=None, experience_score=1), "skill_match_score"),
        (ScreeningEvaluation, dict(overall_score=1, semantic_similarity=1, skill_match_score=1, experience_score=None), "experience_score"),
        (JobApplication, dict(company_name=None, job_title="T", status="applied"), "company_name"),
        (JobApplication, dict(company_name="C", job_title=None, status="applied"), "job_title"),
        (AuditLog, dict(event_type=None), "event_type"),
        (ScreeningDispute, dict(evaluation_id=None, candidate_email="a@t.local", reason_category="other", explanation="x" * 10), "evaluation_id"),
        (ScreeningDispute, dict(candidate_email=None, reason_category="other", explanation="x" * 10), "candidate_email"),
        (ScreeningDispute, dict(candidate_email="a@t.local", reason_category=None, explanation="x" * 10), "reason_category"),
        (ScreeningDispute, dict(candidate_email="a@t.local", reason_category="other", explanation=None), "explanation"),
    ])
    async def test_not_null_violations_name_column(self, db_session, table_cls, kwargs, expected_col):
        await assert_ats_test(db_session)
        r, _j, ev = await _seed_basic_eval(db_session)
        if table_cls is ScreeningEvaluation and "resume_id" not in kwargs:
            kwargs = {**kwargs, "resume_id": r.id}
        if table_cls is ScreeningDispute and "evaluation_id" not in kwargs:
            kwargs = {**kwargs, "evaluation_id": ev.id}

        with pytest.raises(IntegrityError) as exc_info:
            async with db_session.begin_nested():
                db_session.add(table_cls(**kwargs))
                await db_session.flush()
        msg = str(exc_info.value).lower()
        assert expected_col.lower() in msg, f"Expected column {expected_col!r} in error: {msg}"

    async def test_not_null_job_application_status_raw_sql(self, db_session):
        # ORM default="applied" substitutes Python None -> "applied" before INSERT, so
        # verify the PostgreSQL NOT NULL constraint on job_applications.status via raw SQL.
        await assert_ats_test(db_session)
        with pytest.raises(IntegrityError) as exc_info:
            async with db_session.begin_nested():
                await db_session.execute(text(
                    "INSERT INTO job_applications (company_name, job_title, status) VALUES ('C', 'T', NULL)"
                ))
        assert "status" in str(exc_info.value).lower()

    async def test_check_abuse_accepted_char_def_062(self, db_session):
        await assert_ats_test(db_session)
        r = Resume(raw_text="ok", experience_years=-5.0)
        u = User(name="N", email="chk@test.local", password_hash="h", role="nonsense")
        db_session.add_all([r, u])
        await db_session.flush()
        ev = ScreeningEvaluation(
            resume_id=r.id,
            overall_score=500.0,
            semantic_similarity=1.0,
            skill_match_score=1.0,
            experience_score=1.0,
            is_duplicate=7,
        )
        ja = JobApplication(user_id=u.id, company_name="C", job_title="T", status="whatever")
        db_session.add_all([ev, ja])
        await db_session.flush()
        assert ev.overall_score == 500.0 and ev.is_duplicate == 7
        assert r.experience_years == -5.0 and u.role == "nonsense" and ja.status == "whatever"

    @pytest.mark.parametrize("case", ["score_500", "exp_neg5", "role_nonsense", "status_whatever", "is_dup_7"])
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-062: missing DB CHECK constraint allows invalid domain value")
    async def test_spec_check_constraints_reject_invalid_values(self, db_session, case):
        await assert_ats_test(db_session)
        r = Resume(raw_text="ok")
        u = User(name="N", email=f"spec_{case}@test.local", password_hash="h")
        db_session.add_all([r, u])
        await db_session.flush()

        rejected = False
        try:
            async with db_session.begin_nested():
                if case == "score_500":
                    db_session.add(ScreeningEvaluation(resume_id=r.id, overall_score=500.0, semantic_similarity=1, skill_match_score=1, experience_score=1))
                elif case == "exp_neg5":
                    db_session.add(Resume(raw_text="x", experience_years=-5.0))
                elif case == "role_nonsense":
                    db_session.add(User(name="X", email="badrole@test.local", password_hash="h", role="nonsense"))
                elif case == "status_whatever":
                    db_session.add(JobApplication(user_id=u.id, company_name="C", job_title="T", status="whatever"))
                elif case == "is_dup_7":
                    db_session.add(ScreeningEvaluation(resume_id=r.id, overall_score=50, semantic_similarity=50, skill_match_score=50, experience_score=50, is_duplicate=7))
                await db_session.flush()
        except IntegrityError:
            rejected = True
        assert rejected, f"Expected IntegrityError CHECK violation for {case}"
