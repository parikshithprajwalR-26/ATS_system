"""
Phase 4 - Schema, constraint, index, and ensure_screening_integrity_columns() verification on ats_test.
"""

import pytest
from sqlalchemy import text

from app.core import database as db_mod
from app.core.database import ensure_screening_integrity_columns
from tests.db.conftest import assert_ats_test

EXPECTED_INTEGRITY_COLS = {
    "authenticity_score",
    "integrity_risk_score",
    "integrity_flags",
    "integrity_assessment",
    "integrity_assessed_at",
    "integrity_detector_version",
}


@pytest.mark.integration
class TestSchemaAndIndexes:
    async def test_ensure_screening_integrity_columns_idempotent(self, isolated_engine, monkeypatch):
        # Patch db_mod.engine to NullPool isolated_engine so pooled asyncpg connections
        # from earlier event loops cannot bleed into this test.
        monkeypatch.setattr(db_mod, "engine", isolated_engine)
        await ensure_screening_integrity_columns()
        await ensure_screening_integrity_columns()
        async with isolated_engine.connect() as conn:
            await assert_ats_test(conn)
            cols = set((await conn.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'screening_evaluations'"
            ))).scalars().all())
        assert EXPECTED_INTEGRITY_COLS.issubset(cols)

    async def test_constraints_and_indexes_match_step_a_report(self, isolated_engine):
        async with isolated_engine.connect() as conn:
            await assert_ats_test(conn)

            # Unique constraint on users.email
            uniq = (await conn.execute(text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'users'"
            ))).scalars().all()
            assert any("UNIQUE" in d and "email" in d for d in uniq)

            # Foreign key delete rules = CASCADE
            fks = (await conn.execute(text(
                "SELECT tc.table_name, kcu.column_name, rc.delete_rule "
                "FROM information_schema.table_constraints tc "
                "JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name "
                "JOIN information_schema.referential_constraints rc ON tc.constraint_name = rc.constraint_name "
                "WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = 'public'"
            ))).all()
            fk_map = {(t, c): r for t, c, r in fks}
            assert fk_map[("screening_evaluations", "resume_id")] == "CASCADE"
            assert fk_map[("screening_evaluations", "job_id")] == "CASCADE"
            assert fk_map[("job_applications", "user_id")] == "CASCADE"
            assert fk_map[("screening_disputes", "evaluation_id")] == "CASCADE"

            # Characterization: indexes on screening_evaluations.resume_id / job_id / job_postings.title absent (DEF-063)
            se_idx = (await conn.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'screening_evaluations'"
            ))).scalars().all()
            assert not any("resume_id" in d for d in se_idx)
            assert not any("job_id" in d for d in se_idx)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-063: missing index on screening_evaluations.resume_id/job_id and job_postings.title")
    async def test_spec_indexes_present_on_hot_lookup_columns(self, isolated_engine):
        async with isolated_engine.connect() as conn:
            await assert_ats_test(conn)
            se_idx = (await conn.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'screening_evaluations'"
            ))).scalars().all()
            jp_idx = (await conn.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'job_postings'"
            ))).scalars().all()
        assert any("resume_id" in d for d in se_idx)
        assert any("job_id" in d for d in se_idx)
        assert any("title" in d for d in jp_idx)
