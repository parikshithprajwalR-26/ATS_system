"""
Phase 4 - Column types, boundaries, encoding, NUL bytes, float & timestamp tests on ats_test.
"""

import asyncio
import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DataError, DBAPIError

from app.models.db_models import JobApplication, JobPosting, Resume, User
from app.services.resume_parser import ResumeParserService
from tests.db.conftest import assert_ats_test


@pytest.mark.integration
class TestColumnTypesAndEncodings:
    async def test_1mb_text_and_nested_json_round_trip(self, db_session):
        await assert_ats_test(db_session)
        big = "Z" * (1024 * 1024)
        nested = {"a": [1, {"b": "café🚀"}], "empty": {}, "none": None, "flag": True}
        r = Resume(raw_text=big, extracted_data=nested)
        db_session.add(r)
        await db_session.flush()
        rid = r.id
        db_session.expire_all()
        got = (await db_session.execute(select(Resume).where(Resume.id == rid))).scalar_one()
        assert len(got.raw_text) == 1024 * 1024
        assert got.extracted_data == nested

    async def test_nul_byte_rejected_and_cleaner_fixes_it(self, db_session):
        await assert_ats_test(db_session)
        parser = ResumeParserService.__new__(ResumeParserService)
        parser.nlp = None

        # Raw NUL in Text column
        with pytest.raises((DataError, DBAPIError)) as exc_text:
            async with db_session.begin_nested():
                db_session.add(Resume(raw_text="hello\x00world"))
                await db_session.flush()
        print(f"NUL_TEXT_EXC={type(exc_text.value).__name__}: {type(exc_text.value.orig).__name__}")

        # Raw NUL in String(255) column
        with pytest.raises((DataError, DBAPIError)) as exc_str:
            async with db_session.begin_nested():
                db_session.add(User(name="a\x00b", email="nul@test.local", password_hash="h"))
                await db_session.flush()
        print(f"NUL_STRING_EXC={type(exc_str.value).__name__}: {type(exc_str.value.orig).__name__}")

        # Cleaned via real ResumeParserService._clean_null_bytes -> accepted
        cleaned = parser._clean_null_bytes({"text": "hello\x00world", "name": "a\x00b"})
        r_ok = Resume(candidate_name=cleaned["name"], raw_text=cleaned["text"])
        db_session.add(r_ok)
        await db_session.flush()
        assert r_ok.raw_text == "helloworld" and r_ok.candidate_name == "ab"

    async def test_varchar_255_vs_256_boundary_users_name(self, db_session):
        await assert_ats_test(db_session)
        # Exactly 255 chars -> accepted
        u_ok = User(name="N" * 255, email="v255@test.local", password_hash="h")
        db_session.add(u_ok)
        await db_session.flush()
        assert len(u_ok.name) == 255

        # Exactly 256 chars -> asyncpg StringDataRightTruncationError wrapped in DBAPIError
        with pytest.raises((DataError, DBAPIError)) as exc_info:
            async with db_session.begin_nested():
                db_session.add(User(name="N" * 256, email="v256@test.local", password_hash="h"))
                await db_session.flush()
        assert "character varying(255)" in str(exc_info.value)

    async def test_unicode_emoji_cjk_rtl_and_float_precision(self, db_session):
        await assert_ats_test(db_session)
        uni_text = "Engineer 🚀 日本語 中文 العربية עברית café"
        r = Resume(raw_text=uni_text, experience_years=0.1 + 0.2)
        db_session.add(r)
        await db_session.flush()
        rid = r.id
        db_session.expire_all()
        got = (await db_session.execute(select(Resume).where(Resume.id == rid))).scalar_one()
        assert got.raw_text == uni_text
        print(f"FLOAT_0_1_PLUS_0_2_STORED={got.experience_years!r}")
        assert abs(got.experience_years - 0.3) < 1e-12

    async def test_timestamps_naive_aware_default_and_onupdate_def_066(self, db_session):
        await assert_ats_test(db_session)
        before = datetime.datetime.utcnow() - datetime.timedelta(seconds=5)
        j = JobPosting(title="TS Job", description="d")
        db_session.add(j)
        await db_session.flush()
        after = datetime.datetime.utcnow() + datetime.timedelta(seconds=5)
        assert j.created_at is not None
        assert j.created_at.tzinfo is None  # DEF-066 naive UTC
        assert before <= j.created_at <= after

        # Aware datetime into TIMESTAMP WITHOUT TIME ZONE -> asyncpg DataError
        aware = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
        aware_exc = None
        try:
            async with db_session.begin_nested():
                db_session.add(JobPosting(title="Aware Job", description="d", created_at=aware))
                await db_session.flush()
        except Exception as exc:
            aware_exc = f"{type(exc).__name__}: {exc}"
        print(f"AWARE_DATETIME_RESULT={aware_exc}")

        # onupdate for job_applications.updated_at
        ja = JobApplication(company_name="C", job_title="T", status="applied")
        db_session.add(ja)
        await db_session.flush()
        first_updated = ja.updated_at
        ja_id = ja.id
        await asyncio.sleep(0.05)
        ja.notes = "updated note"
        await db_session.flush()
        db_session.expire_all()
        ja2 = (await db_session.execute(select(JobApplication).where(JobApplication.id == ja_id))).scalar_one()
        assert ja2.updated_at > first_updated
