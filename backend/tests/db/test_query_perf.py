"""
Phase 4 - Query performance baseline on PostgreSQL ats_test (@pytest.mark.slow).

Bulk-inserts 20,000 synthetic evaluations, runs EXPLAIN (ANALYZE, BUFFERS) for
the GET /jobs/{id}/screenings and sync-live title-lookup queries, prints measured
plan types and execution times (no invented thresholds), then TRUNCATEs ats_test.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import JobPosting, Resume
from tests.db.conftest import assert_ats_test, truncate_ats_test_tables


@pytest.mark.slow
@pytest.mark.integration
async def test_query_perf_baseline_20k_evaluations(isolated_engine):
    try:
        async with AsyncSession(isolated_engine, expire_on_commit=False) as s:
            await assert_ats_test(s)
            r = Resume(candidate_name="Perf Cand", raw_text="cv")
            jobs = [JobPosting(title=f"Perf Job {i}", description="d") for i in range(100)]
            s.add(r)
            s.add_all(jobs)
            await s.commit()
            target_job_id = jobs[0].id
            rid = r.id

            # Bulk insert 20,000 synthetic evaluations via generate_series
            await s.execute(text("""
                INSERT INTO screening_evaluations
                    (resume_id, job_id, candidate_name, job_title, overall_score,
                     semantic_similarity, skill_match_score, experience_score, is_duplicate)
                SELECT
                    :rid,
                    :jid + (g % 100),
                    'Cand ' || (g % 500),
                    'Perf Job ' || (g % 100),
                    (g % 100)::float,
                    50.0, 50.0, 50.0, 0
                FROM generate_series(1, 20000) AS g
            """), {"rid": rid, "jid": target_job_id})
            await s.commit()
            await s.execute(text("ANALYZE screening_evaluations"))
            await s.execute(text("ANALYZE job_postings"))

            plan_screenings = (await s.execute(text(
                "EXPLAIN (ANALYZE, BUFFERS) "
                "SELECT * FROM screening_evaluations WHERE job_id = :jid ORDER BY overall_score DESC"
            ), {"jid": target_job_id})).scalars().all()

            plan_title = (await s.execute(text(
                "EXPLAIN (ANALYZE, BUFFERS) "
                "SELECT * FROM job_postings WHERE title = :t LIMIT 1"
            ), {"t": "Perf Job 99"})).scalars().all()

            print("\n=== EXPLAIN GET /jobs/{id}/screenings (20k rows) ===")
            for line in plan_screenings:
                print(line)
            print("=== EXPLAIN sync-live title lookup (100 rows) ===")
            for line in plan_title:
                print(line)

            assert len(plan_screenings) > 0 and len(plan_title) > 0
    finally:
        await truncate_ats_test_tables(isolated_engine)
