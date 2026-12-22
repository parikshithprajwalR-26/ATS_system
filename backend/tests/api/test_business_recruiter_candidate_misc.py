"""
Milestone 3.2 - Business endpoint tests: /recruiter/*, /candidate/skill-roadmap,
CORS headers (DEF-057), forced internal error leak check, and XSS data storage check.

Frontend XSS sinks (for Phase 10 UI testing): innerHTML is used across
app.js (37), candidate.js (38), job_discovery.js (9), profile.js (16),
results.js (8), resume_viewer.js (15), roadmap_viewer.js (8), search.js (5),
auth.js (2), theme.js (2). API tests verify raw storage only, NOT XSS safety.
"""

import importlib
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import select

from app.models.db_models import AuditLog, JobApplication, JobPosting, Resume, ScreeningDispute, ScreeningEvaluation
from main import app

auth_mod = importlib.import_module("app.services.auth_service")
router_mod = importlib.import_module("app.api.v1.router")
screening_mod = importlib.import_module("app.services.screening_service")


@pytest.mark.integration
class TestRecruiterEndpoints:
    async def test_executive_summary_out_of_range_scores_def_052(self, client, recruiter_headers):
        for sc in (-20.0, 150.0):
            resp = await client.post("/api/v1/recruiter/executive-summary", data={"overall_score": sc, "quality_score": sc}, headers=recruiter_headers)
            assert resp.status_code == 200
            assert "recommendation" in resp.json()

    async def test_record_decision_existing_and_nonexistent_eval_def_054(self, client, db_session, make_job, make_resume, make_evaluation, recruiter_headers):
        job = await make_job()
        resume = await make_resume()
        ev = await make_evaluation(resume=resume, job=job)

        ok = await client.post("/api/v1/recruiter/record-decision", data={"evaluation_id": ev.id, "decision": "SHORTLIST", "recruiter_notes": "Good"}, headers=recruiter_headers)
        assert ok.status_code == 200 and ok.json()["status"] == "HUMAN_DECISION_RECORDED"

        bad_dec = await client.post("/api/v1/recruiter/record-decision", data={"evaluation_id": ev.id, "decision": "MAYBE"}, headers=recruiter_headers)
        assert bad_dec.status_code == 422

        # DEF-054 FIXED: nonexistent evaluation_id returns 404 and writes no audit row
        missing_id = 987654321
        ghost = await client.post("/api/v1/recruiter/record-decision", data={"evaluation_id": missing_id, "decision": "INTERVIEW"}, headers=recruiter_headers)
        assert ghost.status_code == 404
        audit_row = (await db_session.execute(select(AuditLog).where(AuditLog.event_type == "human_decision_recorded", AuditLog.entity_id == missing_id))).scalar_one_or_none()
        assert audit_row is None

    async def test_spec_record_decision_nonexistent_eval_returns_404(self, client, recruiter_headers):
        resp = await client.post("/api/v1/recruiter/record-decision", data={"evaluation_id": 987654321, "decision": "SHORTLIST"}, headers=recruiter_headers)
        assert resp.status_code == 404

    async def test_generate_email_types_and_bad_email_def_055(self, client, recruiter_headers):
        r_short = await client.post("/api/v1/recruiter/generate-email", data={"candidate_email": "not-an-email", "email_type": "shortlist"}, headers=recruiter_headers)
        assert r_short.status_code == 200 and "Interview Invitation" in r_short.json()["subject"]

        # Any non-"shortlist" value renders rejection template (DEF-055)
        r_other = await client.post("/api/v1/recruiter/generate-email", data={"candidate_email": "not-an-email", "email_type": "anything_else"}, headers=recruiter_headers)
        assert r_other.status_code == 200 and "Update regarding your application" in r_other.json()["subject"]

        # FastAPI treats empty Form string "" for email_type: str = Form("shortlist") as omitted -> default "shortlist"
        r_empty = await client.post("/api/v1/recruiter/generate-email", data={"candidate_email": "not-an-email", "email_type": ""}, headers=recruiter_headers)
        assert r_empty.status_code == 200 and "Interview Invitation" in r_empty.json()["subject"]

    async def test_rank_candidates_empty_and_three_hand_derived_order(self, client, db_session, make_resume, monkeypatch, recruiter_headers):
        # Empty resumes table
        r_empty = await client.post("/api/v1/recruiter/rank-candidates", data={"job_description": "Python FastAPI"}, headers=recruiter_headers)
        assert r_empty.status_code == 200
        assert r_empty.json() == {"total_candidates": 0, "ranked_candidates": []}

        # Hand-built unit vectors for deterministic ranking in rank_candidates_against_jd:
        # Formula (screening_service.py:474-481, hardcoded):
        #   overall = 0.35*semantic + 0.30*skill + 0.15*exp + 0.10*(0.92*semantic) + 0.10*90
        #           = 0.442*semantic + 0.30*skill + 0.15*exp + 9.0
        #   where min_exp = 3.0 hardcoded, required_skills = ["Python", "FastAPI"]
        #   JD vector  = [1, 0, ...]
        #   Cand A     = [1, 0, ...]   -> sem=100, skills=2/2=100, exp=3/3=100 -> 44.2 + 30.0 + 15.0 + 9.0 = 98.2
        #   Cand B     = [0.6, 0.8,...]-> sem=60,  skills=1/2=50,  exp=3/3=100 -> 26.52 + 15.0 + 15.0 + 9.0 = 65.52 -> 65.5
        #   Cand C     = [0, 1, ...]   -> sem=0,   skills=0/2=0,   exp=0/3=0   -> 0.0 + 0.0 + 0.0 + 9.0 = 9.0
        # Expected order: [Cand A, Cand B, Cand C]
        vec_map = {
            "JD": [1.0, 0.0] + [0.0] * 382,
            "A": [1.0, 0.0] + [0.0] * 382,
            "B": [0.6, 0.8] + [0.0] * 382,
            "C": [0.0, 1.0] + [0.0] * 382,
        }
        monkeypatch.setattr(screening_mod.screening_service, "generate_jd_weighted_embedding", lambda jd, skills: vec_map[jd.strip()])
        monkeypatch.setattr(screening_mod.screening_service, "generate_embedding", lambda t: vec_map[t.strip()])

        await make_resume(candidate_name="Cand C", raw_text="C", skills=[], experience_years=0.0)
        await make_resume(candidate_name="Cand A", raw_text="A", skills=["Python", "FastAPI"], experience_years=3.0)
        await make_resume(candidate_name="Cand B", raw_text="B", skills=["Python"], experience_years=3.0)

        r = await client.post("/api/v1/recruiter/rank-candidates", data={"job_description": "JD", "required_skills": "Python,FastAPI"}, headers=recruiter_headers)
        assert r.status_code == 200
        ranked = r.json()["ranked_candidates"]
        assert [c["candidate_name"] for c in ranked] == ["Cand A", "Cand B", "Cand C"]
        assert [round(c["overall_score"], 1) for c in ranked] == [98.2, 65.5, 9.0]


@pytest.mark.integration
class TestRoadmapCorsErrorsAndXssStorage:
    async def test_skill_roadmap_input_formats(self, client, candidate_headers):
        r_arr = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": '["Docker", "Redis"]'}, headers=candidate_headers)
        assert r_arr.status_code == 200 and r_arr.json()["total_gaps"] == 2

        r_csv = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": "Docker, Redis, Docker"}, headers=candidate_headers)
        assert r_csv.status_code == 200 and r_csv.json()["total_gaps"] == 2

        # Malformed JSON starting with '[' triggers bare except -> comma split fallback
        r_bad = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": "[Docker, Redis"}, headers=candidate_headers)
        assert r_bad.status_code == 200 and r_bad.json()["total_gaps"] == 2

        # Empty -> leveling roadmap
        r_empty = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": ""}, headers=candidate_headers)
        assert r_empty.status_code == 200 and r_empty.json().get("is_leveling_roadmap") is True

        # 500 skills
        many = ",".join(f"Skill{i}" for i in range(500))
        r_500 = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": many}, headers=candidate_headers)
        assert r_500.status_code == 200 and r_500.json()["total_gaps"] == 500

    async def test_cors_headers_recorded_def_057(self, client):
        origin = "https://evil.example"
        pre = await client.options("/api/v1/jobs", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        })
        simple = await client.get("/api/v1/health", headers={"Origin": origin})
        print(f"CORS_PREFLIGHT status={pre.status_code} acao={pre.headers.get('access-control-allow-origin')} acac={pre.headers.get('access-control-allow-credentials')}")
        print(f"CORS_SIMPLE status={simple.status_code} acao={simple.headers.get('access-control-allow-origin')} acac={simple.headers.get('access-control-allow-credentials')}")
        assert pre.headers.get("access-control-allow-origin") is not None
        assert simple.headers.get("access-control-allow-origin") is not None

    async def test_forced_internal_error_hides_traceback_and_paths(self, db_session):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        with patch.object(router_mod.live_job_fetcher_service, "fetch_by_source", side_effect=RuntimeError("boom /app/internal/secret.py")):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                resp = await ac.get("/api/v1/jobs/live-discovery")
        print(f"FORCED_ERROR_STATUS={resp.status_code} BODY={resp.text!r}")
        assert resp.status_code == 500
        assert "Traceback" not in resp.text
        assert "/app/" not in resp.text
        assert "secret.py" not in resp.text

    async def test_xss_payload_stored_unchanged_as_data(self, client, db_session, make_user, make_job, make_resume, make_evaluation, recruiter_headers, candidate_headers):
        xss = "<script>alert(1)</script>"

        r_job = await client.post("/api/v1/jobs", json={"title": xss, "description": "XSS test"}, headers=recruiter_headers)
        assert r_job.status_code == 200 and r_job.json()["title"] == xss

        r_up = await client.post("/api/v1/resumes/upload", files={"file": ("x.txt", b"Python 3 yrs", "text/plain")}, data={"candidate_name": xss}, headers=candidate_headers)
        assert r_up.status_code == 200 and r_up.json()["candidate_name"] == xss

        r_app = await client.post("/api/v1/applications", json={"company_name": "XCo", "job_title": "Eng", "notes": xss}, headers=candidate_headers)
        assert r_app.status_code == 200 and r_app.json()["notes"] == xss

        cand = await make_user(name="XSS Cand", email="xsscand@test.local", role="candidate")
        hdr = {"Authorization": f"Bearer {auth_mod.generate_auth_token(cand.id, cand.email, 'candidate')}"}
        job = await make_job()
        resume = await make_resume(candidate_name=xss, email=cand.email)
        ev = await make_evaluation(resume=resume, job=job)
        r_disp = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "other", "explanation": f"Note: {xss}",
        }, headers=hdr)
        assert r_disp.status_code == 200
        d_row = (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == r_disp.json()["dispute_id"]))).scalar_one()
        assert xss in d_row.explanation
