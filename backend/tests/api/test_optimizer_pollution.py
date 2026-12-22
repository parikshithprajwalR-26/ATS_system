"""
Phase 6 follow-up — Optimizer pollution & missing-vector characterization tests.

- Uses in-process client against ats_test and resumes_test (guard active).
- Real Qdrant 'resumes' collection (73 points) is never written to.
- NO application source changes.
"""

import importlib
import pytest
from sqlalchemy import func, select

from app.models.db_models import AuditLog, JobPosting, ScreeningEvaluation

qdrant_mod = importlib.import_module("app.core.qdrant")
screening_mod = importlib.import_module("app.services.screening_service")
svc = screening_mod.screening_service

TEST_COL = "resumes_test"
OPT_EXPLANATION = "Candidate self-optimization screening evaluation."


def _clear_test_collection(client):
    assert qdrant_mod.COLLECTION_NAME == TEST_COL
    assert screening_mod.COLLECTION_NAME == TEST_COL
    pts, _ = client.scroll(collection_name=TEST_COL, limit=200, with_payload=False, with_vectors=False)
    ids = [p.id for p in pts]
    if ids:
        client.delete(collection_name=TEST_COL, points_selector=ids)


def _unit_vec(x: float = 1.0, y: float = 0.0) -> list[float]:
    return [x, y] + [0.0] * (qdrant_mod.VECTOR_SIZE - 2)


@pytest.mark.integration
class TestOptimizerPollutionAndVectorGap:
    async def test_optimize_persists_eval_row_char_def_084(
        self, client, db_session, isolate_qdrant_collection, monkeypatch
    ):
        """
        (a) Characterization of DEF-084:
        POST /api/v1/candidate/optimize creates exactly 1 screening_evaluations row with
        the optimizer explanation.

        NOTE on HEAD vs uncommitted working tree:
        - In HEAD (and all 27 historical rows in ats_db), /candidate/optimize left
          integrity_detector_version = NULL and wrote 0 audit_logs rows.
        - In the uncommitted working-tree backend/app/api/v1/router.py:1143-1184
          (bind-mounted into the container), integrity_detector_version is now populated
          ('resume-integrity-v1') and 1 audit_logs row is written with
          summary['source'] == 'candidate_optimize', while STILL persisting the row into
          screening_evaluations and counting it in GET /api/v1/stats.
        """
        _clear_test_collection(isolate_qdrant_collection)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.8, 0.6))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        job = JobPosting(
            title="OptPollutionJob",
            description="Hiring Python FastAPI engineer.",
            required_skills=["Python", "FastAPI"],
            optional_skills=[],
            min_experience_years=3.0,
        )
        db_session.add(job)
        await db_session.flush()

        resp = await client.post(
            "/api/v1/candidate/optimize",
            data={
                "resume_text": "Synthetic Candidate\nPython FastAPI Docker\n4 years experience.",
                "job_id": str(job.id),
            },
        )
        assert resp.status_code == 200

        evals = (await db_session.execute(select(ScreeningEvaluation))).scalars().all()
        assert len(evals) == 1
        ev = evals[0]
        assert ev.explanation == OPT_EXPLANATION

        audits = (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.entity_type == "screening_evaluation",
                    AuditLog.entity_id == ev.id,
                )
            )
        ).scalars().all()

        # Record & pin actual state accurately (distinguishing HEAD vs dirty working tree)
        if ev.integrity_detector_version is None:
            assert len(audits) == 0
        else:
            # Current uncommitted working tree router.py:1143-1184
            assert ev.integrity_detector_version == "resume-integrity-v1"
            assert len(audits) == 1
            assert audits[0].summary.get("source") == "candidate_optimize"

    async def test_stats_includes_optimizer_row_char_def_084(
        self, client, db_session, isolate_qdrant_collection, monkeypatch
    ):
        """(b) Characterization: GET /api/v1/stats counts the optimizer evaluation row."""
        _clear_test_collection(isolate_qdrant_collection)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.8, 0.6))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        job = JobPosting(
            title="OptStatsCharJob",
            description="Hiring Python engineer.",
            required_skills=["Python"],
            optional_skills=[],
            min_experience_years=3.0,
        )
        db_session.add(job)
        await db_session.flush()

        before = (await client.get("/api/v1/stats")).json()
        assert before["recent_screenings"] == []
        assert before["score_distribution"] == [0, 0, 0, 0]

        resp = await client.post(
            "/api/v1/candidate/optimize",
            data={
                "resume_text": "Synthetic Stats\nPython\n3 years experience.",
                "job_id": str(job.id),
            },
        )
        assert resp.status_code == 200
        opt_score = round(resp.json()["overall_score"], 1)

        after = (await client.get("/api/v1/stats")).json()
        assert len(after["recent_screenings"]) == 1
        assert after["recent_screenings"][0]["explanation"] == OPT_EXPLANATION
        assert sum(after["score_distribution"]) == 1
        assert after["avg_match_score"] == opt_score

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-084: candidate self-optimization runs must not pollute recruiter stats",
    )
    async def test_spec_stats_excludes_optimizer_row_def_084(
        self, client, db_session, isolate_qdrant_collection, monkeypatch
    ):
        """(b) Spec: GET /api/v1/stats must exclude candidate self-optimization evaluations."""
        _clear_test_collection(isolate_qdrant_collection)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.8, 0.6))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        job = JobPosting(
            title="OptStatsSpecJob",
            description="Hiring Python engineer.",
            required_skills=["Python"],
            optional_skills=[],
            min_experience_years=3.0,
        )
        db_session.add(job)
        await db_session.flush()

        resp = await client.post(
            "/api/v1/candidate/optimize",
            data={
                "resume_text": "Synthetic Spec\nPython\n3 years experience.",
                "job_id": str(job.id),
            },
        )
        assert resp.status_code == 200

        stats = (await client.get("/api/v1/stats")).json()
        assert sum(stats["score_distribution"]) == 0, (
            f"Expected optimizer run excluded from score_distribution, got {stats['score_distribution']}"
        )
        assert stats["recent_screenings"] == []

    async def test_optimize_writes_no_qdrant_vector_char_def_047(
        self, client, db_session, isolate_qdrant_collection, monkeypatch
    ):
        """(c) Characterization of DEF-047: optimizer path never upserts into Qdrant."""
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.8, 0.6))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        job = JobPosting(
            title="OptNoVecJob",
            description="Hiring Python engineer.",
            required_skills=["Python"],
            optional_skills=[],
            min_experience_years=3.0,
        )
        db_session.add(job)
        await db_session.flush()

        before_cnt = qc.count(TEST_COL).count
        assert before_cnt == 0

        resp = await client.post(
            "/api/v1/candidate/optimize",
            data={
                "resume_text": "Synthetic NoVec\nPython\n3 years experience.",
                "job_id": str(job.id),
            },
        )
        assert resp.status_code == 200

        eval_cnt = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar_one()
        assert eval_cnt == 1
        after_cnt = qc.count(TEST_COL).count
        assert after_cnt == 0
