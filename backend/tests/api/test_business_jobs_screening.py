"""
Milestone 3.2 - Business endpoint tests: Jobs, Screening, Uploads, Search, Optimize.

Uses shared tests/api/conftest.py fixtures (block_network, fake_embedding, factories).
All DB operations run in ats_test SAVEPOINT transactions; Qdrant runs in resumes_test
under the autouse guard. Never calls localhost or external hosts.
"""

import importlib
import os
import sys
import urllib.request
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import func, select

UNIT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "unit"))
if UNIT_DIR not in sys.path:
    sys.path.insert(0, UNIT_DIR)

from fixtures_files import (
    CORRUPT_DOCX_BYTES,
    CORRUPT_PDF_BYTES,
    build_docx,
    build_minimal_pdf,
)

from app.models.db_models import AuditLog, JobPosting, Resume, ScreeningEvaluation
from main import app

router_mod = importlib.import_module("app.api.v1.router")


@pytest.mark.integration
def test_block_network_guard_blocks_external_url():
    with pytest.raises(RuntimeError, match="Outbound network blocked"):
        urllib.request.urlopen("https://example.com", timeout=1)


@pytest.mark.integration
class TestJobsEndpoints:
    async def test_post_job_valid_and_persists(self, client, db_session, recruiter_headers):
        payload = {
            "title": "Senior Python Engineer",
            "department": "Backend",
            "description": "Build FastAPI services with PostgreSQL.",
            "required_skills": ["Python", "FastAPI"],
            "optional_skills": ["Docker"],
            "min_experience_years": 4.0,
        }
        resp = await client.post("/api/v1/jobs", json=payload, headers=recruiter_headers)
        assert resp.status_code == 200
        body = resp.json()
        for k in ("id", "title", "department", "description", "required_skills", "optional_skills", "min_experience_years", "created_at"):
            assert k in body
        assert isinstance(body["id"], int)
        assert body["title"] == payload["title"]
        assert body["min_experience_years"] == 4.0

        row = (await db_session.execute(select(JobPosting).where(JobPosting.id == body["id"]))).scalar_one()
        assert row.title == payload["title"]
        assert row.department == "Backend"
        assert row.required_skills == ["Python", "FastAPI"]

    @pytest.mark.parametrize("bad_payload", [
        {},                                                   # missing title & description
        {"title": "Only Title"},                              # missing description
        {"title": "Bad Exp", "description": "d", "min_experience_years": "four"},  # wrong type
        {"title": "Bad Skills", "description": "d", "required_skills": [123, None]},  # non-string items
    ])
    async def test_post_job_validation_422(self, client, bad_payload, recruiter_headers):
        resp = await client.post("/api/v1/jobs", json=bad_payload, headers=recruiter_headers)
        assert resp.status_code == 422
        assert "detail" in resp.json()

    async def test_post_job_empty_strings_huge_desc_dup_skills_and_neg_exp_char(self, client, db_session, recruiter_headers):
        # Empty title / empty description accepted (no min_length)
        r_empty = await client.post("/api/v1/jobs", json={"title": "", "description": ""}, headers=recruiter_headers)
        assert r_empty.status_code == 200

        # Negative min_experience_years accepted (DEF-052)
        r_neg = await client.post("/api/v1/jobs", json={"title": "Neg Exp", "description": "d", "min_experience_years": -5.0}, headers=recruiter_headers)
        assert r_neg.status_code == 200
        assert r_neg.json()["min_experience_years"] == -5.0

        # Duplicate skills kept as-is
        r_dup = await client.post("/api/v1/jobs", json={"title": "Dup Skills", "description": "d", "required_skills": ["Python", "Python"]}, headers=recruiter_headers)
        assert r_dup.status_code == 200
        assert r_dup.json()["required_skills"] == ["Python", "Python"]

        # 1 MB description accepted
        huge_desc = "A" * (1024 * 1024)
        r_huge = await client.post("/api/v1/jobs", json={"title": "Huge Desc", "description": huge_desc}, headers=recruiter_headers)
        assert r_huge.status_code == 200
        assert len(r_huge.json()["description"]) == 1024 * 1024

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-052: negative min_experience_years accepted without validation")
    async def test_spec_post_job_rejects_negative_min_experience(self, client, recruiter_headers):
        resp = await client.post("/api/v1/jobs", json={"title": "Spec Neg", "description": "d", "min_experience_years": -1.0}, headers=recruiter_headers)
        assert resp.status_code in (400, 422)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-052: strings longer than varchar(255)/varchar(100) cause 500 DB truncation error instead of 422")
    async def test_spec_post_job_column_length_overflow_returns_4xx(self, db_session, recruiter_headers):
        from app.core.database import get_db

        async def _override_get_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_get_db
        try:
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                resp = await ac.post("/api/v1/jobs", json={
                    "title": "T" * 300,
                    "department": "D" * 150,
                    "description": "Overflow check",
                }, headers=recruiter_headers)
        finally:
            app.dependency_overrides.pop(get_db, None)
        assert 400 <= resp.status_code < 500, f"Expected 4xx for varchar overflow, got {resp.status_code}"

    async def test_sync_live_characterizes_html_and_title_dedup(self, client, db_session, recruiter_headers):
        fake_jobs = [
            {
                "title": "Backend Engineer",
                "department": "Live Opening",
                "description": "<p>Build <b>APIs</b> &amp; services</p>",
                "required_skills": ["Python"],
                "optional_skills": [],
                "min_experience_years": 2.0,
            },
            {
                "title": "Backend Engineer",  # same title, different company
                "department": "Live Opening",
                "description": "Different company role description",
                "required_skills": ["Go"],
                "optional_skills": [],
                "min_experience_years": 3.0,
            },
        ]
        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": fake_jobs}):
            resp = await client.post("/api/v1/jobs/sync-live", params={"limit": 2}, headers=recruiter_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "success"
        rows = (await db_session.execute(select(JobPosting).where(JobPosting.title == "Backend Engineer"))).scalars().all()
        assert len(rows) >= 1
        assert "<p>" in rows[0].description  # DEF-001 residue persisted

        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": [fake_jobs[1]]}):
            resp2 = await client.post("/api/v1/jobs/sync-live", params={"limit": 1}, headers=recruiter_headers)
        assert resp2.status_code == 200
        assert resp2.json()["skipped_duplicates"] == 1

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-001: sync-live persists raw HTML tags in description")
    async def test_spec_sync_live_strips_html_description(self, client, db_session, recruiter_headers):
        fake_jobs = [{"title": "HTML Strip Role", "description": "<p>Clean <b>text</b></p>", "required_skills": []}]
        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": fake_jobs}):
            resp = await client.post("/api/v1/jobs/sync-live", params={"limit": 1}, headers=recruiter_headers)
        assert resp.status_code == 200
        row = (await db_session.execute(select(JobPosting).where(JobPosting.title == "HTML Strip Role"))).scalar_one()
        assert "<p>" not in row.description and "<b>" not in row.description

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-003: sync-live dedupes by exact title only, dropping distinct companies")
    async def test_spec_sync_live_does_not_drop_same_title_different_company(self, client, db_session, make_job, recruiter_headers):
        await make_job(title="Staff SRE", department="Acme Corp", description="Acme SRE")
        fake_jobs = [{"title": "Staff SRE", "company": "Beta Corp", "description": "Beta SRE", "required_skills": []}]
        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": fake_jobs}):
            resp = await client.post("/api/v1/jobs/sync-live", params={"limit": 1}, headers=recruiter_headers)
        assert resp.status_code == 200
        assert resp.json()["synced_count"] == 1

    @pytest.mark.parametrize("limit_val", [0, -1, 100000])
    async def test_sync_live_limit_bounds_unvalidated_def_052(self, client, limit_val, recruiter_headers):
        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": []}) as mock_fetch:
            resp = await client.post("/api/v1/jobs/sync-live", params={"limit": limit_val}, headers=recruiter_headers)
        assert resp.status_code == 200
        mock_fetch.assert_called_once_with(limit=limit_val)


@pytest.mark.integration
class TestScreeningUploadAndOptimizeEndpoints:
    async def test_resumes_upload_pdf_docx_and_corrupt_empty(self, client, db_session, candidate_headers):
        pdf = build_minimal_pdf("Alice Python FastAPI 4 years experience")
        r_pdf = await client.post("/api/v1/resumes/upload", files={"file": ("alice.pdf", pdf, "application/pdf")}, data={"candidate_name": "Alice PDF"}, headers=candidate_headers)
        assert r_pdf.status_code == 200
        body = r_pdf.json()
        assert body["candidate_name"] == "Alice PDF"
        assert "Python" in body["skills"]
        assert "Alice Python FastAPI" in body["raw_text"]

        docx_bytes = build_docx(paragraphs=["Bob Docker PostgreSQL 5 years experience"])
        r_docx = await client.post("/api/v1/resumes/upload", files={"file": ("bob.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=candidate_headers)
        assert r_docx.status_code == 200
        assert "Docker" in r_docx.json()["skills"]

        # Missing file -> 422
        assert (await client.post("/api/v1/resumes/upload", headers=candidate_headers)).status_code == 422

        # Empty file & corrupt PDF/DOCX still save empty-text Resume rows (DEF-023)
        for fname, content in [("empty.txt", b""), ("corrupt.pdf", CORRUPT_PDF_BYTES), ("corrupt.docx", CORRUPT_DOCX_BYTES)]:
            r = await client.post("/api/v1/resumes/upload", files={"file": (fname, content, "application/octet-stream")}, headers=candidate_headers)
            assert r.status_code == 200
            row = (await db_session.execute(select(Resume).where(Resume.id == r.json()["id"]))).scalar_one()
            assert row.raw_text == ""

    async def test_resumes_upload_weird_extensions_and_hostile_filenames(self, client, db_session, tmp_path, candidate_headers):
        # Disallowed extensions rejected with 415 (DEF-051 FIXED)
        for bad_name in ["malware.exe", "noextension", "../../etc/passwd"]:
            r = await client.post("/api/v1/resumes/upload", files={"file": (bad_name, b"Python developer 3 years", "application/octet-stream")}, headers=candidate_headers)
            assert r.status_code == 415
        # Allowed .txt extensions with unusual filenames still succeed safely without writing to disk
        for ok_name in ["u" * 300 + ".txt", "résumé-日本語.txt", "evil\x00name.txt"]:
            r = await client.post("/api/v1/resumes/upload", files={"file": (ok_name, b"Python developer 3 years", "application/octet-stream")}, headers=candidate_headers)
            assert r.status_code == 200
            assert "Python" in r.json()["raw_text"]
        assert not os.path.exists("passwd")

    @pytest.mark.slow
    async def test_resumes_upload_10mb_rejected_def_050(self, client, candidate_headers):
        # DEF-050 FIXED: 5 MB upload cap rejects 10 MB file with 413
        big = b"Python backend engineer.\n" + b" " * (10 * 1024 * 1024 - 25)
        r = await client.post("/api/v1/resumes/upload", files={"file": ("huge.txt", big, "text/plain")}, headers=candidate_headers)
        assert r.status_code == 413

    @pytest.mark.slow
    async def test_spec_resumes_upload_rejects_10mb_file(self, client, candidate_headers):
        big = b"Python backend engineer.\n" + b" " * (10 * 1024 * 1024 - 25)
        r = await client.post("/api/v1/resumes/upload", files={"file": ("huge.txt", big, "text/plain")}, headers=candidate_headers)
        assert r.status_code in (400, 413)

    async def test_post_screen_valid_weights_errors_missing_and_row_counts(self, client, db_session, make_resume, make_job, recruiter_headers):
        r1 = await make_resume(candidate_name="Carol", email="carol@test.local")
        r2 = await make_resume(candidate_name="Other", email="other@test.local")
        job = await make_job(title="API Engineer")

        before_evals = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar()
        before_audits = (await db_session.execute(select(func.count(AuditLog.id)))).scalar()

        # Valid default + custom weight_config
        ok = await client.post("/api/v1/screen", data={"resume_id": r1.id, "job_id": job.id}, headers=recruiter_headers)
        assert ok.status_code == 200
        body = ok.json()
        for k in ("evaluation_id", "resume_id", "job_id", "overall_score", "factor_breakdown", "matched_skills", "missing_skills", "effective_weights"):
            assert k in body
        assert 0.0 <= body["overall_score"] <= 100.0
        for sk in ("semantic_similarity", "skill_match_score", "experience_score"):
            assert 0.0 <= body["factor_breakdown"][sk] <= 100.0

        after_evals = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar()
        after_audits = (await db_session.execute(select(func.count(AuditLog.id)))).scalar()
        assert after_evals == before_evals + 1
        assert after_audits == before_audits + 1

        # Valid custom weight_config
        custom = await client.post("/api/v1/screen", data={
            "resume_id": r2.id,
            "job_id": job.id,
            "weight_config": '{"semantic": 0.2, "skill": 0.5, "experience": 0.1, "projects": 0.1, "education": 0.1}',
        }, headers=recruiter_headers)
        assert custom.status_code == 200
        assert custom.json()["effective_weights"]["skill"] == 0.5

        # Invalid weight_config JSON / wrong sum / unknown key -> 400 {"detail": ...}
        for bad_wc in ["{not-json", '{"semantic": 0.5, "skill": 0.8}', '{"bogus": 1.0}']:
            bad = await client.post("/api/v1/screen", data={"resume_id": r1.id, "job_id": job.id, "weight_config": bad_wc}, headers=recruiter_headers)
            assert bad.status_code == 400
            assert "detail" in bad.json()

        # Missing resume/job -> 404
        assert (await client.post("/api/v1/screen", data={"resume_id": 999999, "job_id": job.id}, headers=recruiter_headers)).status_code == 404
        # Missing required fields / wrong types -> 422
        assert (await client.post("/api/v1/screen", data={"resume_id": "abc"}, headers=recruiter_headers)).status_code == 422

    async def test_screen_upload_valid_missing_and_unknown_job_id_def_053(self, client, db_session, recruiter_headers):
        assert (await client.post("/api/v1/screen-upload", headers=recruiter_headers)).status_code == 400

        # DEF-053 FIXED: unknown explicit job_id returns 404 without creating 'Target Position'
        before_jobs = (await db_session.execute(select(func.count(JobPosting.id)))).scalar()
        r = await client.post("/api/v1/screen-upload", data={
            "resume_text": "Python FastAPI engineer with 5 years experience.",
            "job_id": 999999,
            "job_description": "Need Python FastAPI developer",
        }, headers=recruiter_headers)
        assert r.status_code == 404
        after_jobs = (await db_session.execute(select(func.count(JobPosting.id)))).scalar()
        assert after_jobs == before_jobs

    async def test_spec_screen_upload_unknown_job_id_returns_404(self, client, recruiter_headers):
        r = await client.post("/api/v1/screen-upload", data={"resume_text": "Python 4 yrs", "job_id": 999999}, headers=recruiter_headers)
        assert r.status_code == 404

    async def test_candidate_optimize_valid_pdf_text_and_missing(self, client, db_session, make_job, candidate_headers):
        assert (await client.post("/api/v1/candidate/optimize", headers=candidate_headers)).status_code == 400
        job = await make_job(title="Platform Engineer")

        before_evals = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar()
        r_txt = await client.post("/api/v1/candidate/optimize", data={
            "resume_text": "Python FastAPI Docker 4 years experience.",
            "job_id": job.id,
        }, headers=candidate_headers)
        assert r_txt.status_code == 200
        body = r_txt.json()
        assert 0.0 <= body["overall_score"] <= 100.0
        assert body["job_id"] == job.id
        after_evals = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar()
        assert after_evals == before_evals + 1

        pdf = build_minimal_pdf("Python FastAPI Docker 4 years experience")
        r_pdf = await client.post("/api/v1/candidate/optimize", files={"file": ("cv.pdf", pdf, "application/pdf")}, data={"job_id": job.id}, headers=candidate_headers)
        assert r_pdf.status_code == 200
        assert "evaluation_id" in r_pdf.json()


@pytest.mark.integration
class TestSearchEndpoint:
    async def test_search_edge_cases_and_result_shape(self, client, recruiter_headers):
        assert (await client.post("/api/v1/search", headers=recruiter_headers)).status_code == 422
        assert (await client.post("/api/v1/search", data={"query": ""}, headers=recruiter_headers)).status_code == 422

        for data in [
            {"query": "Q" * 10000},
            {"query": "python", "min_experience": -5.0, "min_quality_score": 150.0},
            {"query": "python", "must_have_skills": "Python, ' OR 1=1 --, (.*)+[a-z]"},
        ]:
            resp = await client.post("/api/v1/search", data=data, headers=recruiter_headers)
            assert resp.status_code == 200
            body = resp.json()
            assert set(body.keys()) == {"query", "filters", "results"}
            assert isinstance(body["results"], list)
