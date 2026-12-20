"""
Phase 3 - Complete OpenAPI Access-Policy Matrix (47 of 47 routes).

- Dynamically asserts every (method, path) in app.openapi() is classified in POLICY_TABLE.
- Runs strictly against ats_test (SAVEPOINT rollback) and resumes_test Qdrant under the autouse guard.
- External live fetches are mocked so zero outbound network calls occur.
"""

import importlib
import os
import sys
from unittest.mock import patch

import pytest
import pytest_asyncio

UNIT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "unit"))
if UNIT_DIR not in sys.path:
    sys.path.insert(0, UNIT_DIR)

from fixtures_files import build_minimal_pdf

from app.models.db_models import (
    JobApplication,
    JobPosting,
    Resume,
    ScreeningDispute,
    ScreeningEvaluation,
    User,
)
from main import app

auth_mod = importlib.import_module("app.services.auth_service")
router_mod = importlib.import_module("app.api.v1.router")

# Confirmed access policy classification for ALL 47 OpenAPI operations:
# Categories: PUBLIC | AUTH | RECRUITER | REMOVED
POLICY_TABLE: dict[tuple[str, str], str] = {
    ("GET", "/health"): "PUBLIC",
    ("GET", "/api/v1/health"): "PUBLIC",
    ("POST", "/api/v1/screening/weights/validate"): "PUBLIC",
    ("POST", "/api/v1/auth/signup"): "PUBLIC",
    ("POST", "/api/v1/auth/login"): "PUBLIC",
    ("GET", "/api/v1/jobs"): "PUBLIC",
    ("GET", "/api/v1/jobs/live-discovery"): "PUBLIC",

    ("GET", "/api/v1/auth/me"): "AUTH",
    ("GET", "/api/v1/auth/profile"): "AUTH",
    ("PUT", "/api/v1/auth/profile"): "AUTH",
    ("POST", "/api/v1/resumes/upload"): "AUTH",
    ("POST", "/api/v1/screen-upload"): "AUTH",
    ("POST", "/api/v1/candidate/optimize"): "AUTH",
    ("POST", "/api/v1/candidate/skill-roadmap"): "AUTH",
    ("GET", "/api/v1/applications"): "AUTH",
    ("GET", "/api/v1/applications/stats"): "AUTH",
    ("POST", "/api/v1/applications"): "AUTH",
    ("GET", "/api/v1/applications/{app_id}"): "AUTH",
    ("PUT", "/api/v1/applications/{app_id}"): "AUTH",
    ("PATCH", "/api/v1/applications/{app_id}/status"): "AUTH",
    ("PATCH", "/api/v1/applications/{app_id}/toggle-reminder"): "AUTH",
    ("PATCH", "/api/v1/applications/{app_id}/notes"): "AUTH",
    ("DELETE", "/api/v1/applications/{app_id}"): "AUTH",
    ("POST", "/api/v1/disputes"): "AUTH",
    ("GET", "/api/v1/disputes/my"): "AUTH",

    ("POST", "/api/v1/jobs"): "RECRUITER",
    ("POST", "/api/v1/jobs/sync-live"): "RECRUITER",
    ("GET", "/api/v1/jobs/with-stats"): "RECRUITER",
    ("GET", "/api/v1/jobs/{job_id}/screenings"): "RECRUITER",
    ("GET", "/api/v1/screenings"): "RECRUITER",
    ("DELETE", "/api/v1/screenings/clear"): "RECRUITER",
    ("POST", "/api/v1/screenings/clear"): "RECRUITER",
    ("GET", "/api/v1/screenings/{evaluation_id}/resume-highlight"): "RECRUITER",
    ("GET", "/api/v1/resumes/{resume_id}/highlight"): "RECRUITER",
    ("POST", "/api/v1/screen"): "RECRUITER",
    ("POST", "/api/v1/search"): "RECRUITER",
    ("GET", "/api/v1/stats"): "RECRUITER",
    ("POST", "/api/v1/recruiter/executive-summary"): "RECRUITER",
    ("POST", "/api/v1/recruiter/record-decision"): "RECRUITER",
    ("POST", "/api/v1/recruiter/generate-email"): "RECRUITER",
    ("POST", "/api/v1/recruiter/rank-candidates"): "RECRUITER",
    ("GET", "/api/v1/benchmark/comparative"): "RECRUITER",
    ("GET", "/api/v1/audit-logs"): "RECRUITER",
    ("GET", "/api/v1/disputes"): "RECRUITER",
    ("PUT", "/api/v1/disputes/{dispute_id}/review"): "RECRUITER",

    ("POST", "/api/v1/applications/seed-demo"): "REMOVED",
    ("POST", "/api/v1/auth/switch-role"): "REMOVED",
}


def _openapi_operations() -> set[tuple[str, str]]:
    spec = app.openapi()
    ops = set()
    for path, methods in spec.get("paths", {}).items():
        for m in methods.keys():
            if m.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                ops.add((m.upper(), path))
    return ops


@pytest_asyncio.fixture
async def seeded_api(db_session):
    alice = User(name="Alice Test", email="alice@test.local", password_hash=auth_mod.hash_password("Pass1234!"), role="candidate")
    bob = User(name="Bob Test", email="bob@test.local", password_hash=auth_mod.hash_password("Pass1234!"), role="candidate")
    rec = User(name="Rec Test", email="rec@test.local", password_hash=auth_mod.hash_password("Pass1234!"), role="recruiter")
    db_session.add_all([alice, bob, rec])
    await db_session.flush()

    job = JobPosting(
        title="Test Backend Engineer",
        department="Engineering",
        description="Build FastAPI and PostgreSQL services.",
        required_skills=["Python", "FastAPI"],
        optional_skills=["Docker"],
        min_experience_years=3.0,
    )
    resume = Resume(
        candidate_name="Alice Test",
        email="alice@test.local",
        skills=["Python", "FastAPI"],
        experience_years=4.0,
        raw_text="Alice Test\nPython FastAPI developer with 4 years experience.",
        extracted_data={"skills": ["Python", "FastAPI"], "experience_years": 4.0},
    )
    db_session.add_all([job, resume])
    await db_session.flush()

    ev = ScreeningEvaluation(
        resume_id=resume.id,
        job_id=job.id,
        candidate_name="Alice Test",
        job_title=job.title,
        overall_score=82.5,
        semantic_similarity=80.0,
        skill_match_score=90.0,
        experience_score=75.0,
        authenticity_score=100.0,
        integrity_risk_score=0.0,
        integrity_flags=[],
        matched_skills=["Python", "FastAPI"],
        missing_skills=[],
        is_duplicate=0,
        explanation="Matched core skills.",
    )
    app_row = JobApplication(
        user_id=alice.id,
        user_email="alice@test.local",
        company_name="Acme",
        job_title="Backend Engineer",
        status="applied",
    )
    db_session.add_all([ev, app_row])
    await db_session.flush()

    dispute = ScreeningDispute(
        evaluation_id=ev.id,
        candidate_email="alice@test.local",
        reason_category="omitted_skill",
        explanation="I listed FastAPI under my backend experience section.",
        status="submitted",
    )
    db_session.add(dispute)
    await db_session.flush()

    return {
        "alice": alice,
        "bob": bob,
        "rec": rec,
        "alice_token": auth_mod.generate_auth_token(alice.id, alice.email, "candidate"),
        "bob_token": auth_mod.generate_auth_token(bob.id, bob.email, "candidate"),
        "rec_token": auth_mod.generate_auth_token(rec.id, rec.email, "recruiter"),
        "job": job,
        "resume": resume,
        "ev": ev,
        "app": app_row,
        "dispute": dispute,
        "pdf_bytes": build_minimal_pdf("Alice Test Python FastAPI 4 years"),
    }


@pytest.mark.unit
def test_openapi_policy_table_covers_all_routes():
    openapi_ops = _openapi_operations()
    table_ops = set(POLICY_TABLE.keys())
    covered = len(openapi_ops & table_ops)
    print(f"covered {covered} of {len(openapi_ops)}")
    missing = sorted(openapi_ops - table_ops)
    extra = sorted(table_ops - openapi_ops)
    assert not missing, f"Routes in OpenAPI missing from POLICY_TABLE: {missing}"
    assert not extra, f"Stale routes in POLICY_TABLE not in OpenAPI: {extra}"


@pytest.mark.integration
class TestPublicAndEnforcedRoutes:
    async def test_all_public_routes_accessible_without_token(self, client, seeded_api):
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/api/v1/health")).status_code == 200
        assert (await client.get("/api/v1/jobs")).status_code == 200
        assert (await client.post("/api/v1/screening/weights/validate", json={"scoring_path": "three_factor", "weights": {"semantic": 0.4, "skill": 0.35, "experience": 0.25}})).status_code == 200
        with patch.object(router_mod.live_job_fetcher_service, "fetch_by_source", return_value={"status": "success", "source": "google", "count": 0, "jobs": []}):
            assert (await client.get("/api/v1/jobs/live-discovery")).status_code == 200

    async def test_enforced_recruiter_endpoints_audit_and_disputes(self, client, seeded_api):
        d_id = seeded_api["dispute"].id
        cand_tok = seeded_api["alice_token"]
        rec_tok = seeded_api["rec_token"]

        assert (await client.get("/api/v1/audit-logs")).status_code == 401
        assert (await client.get("/api/v1/audit-logs", params={"token": cand_tok})).status_code == 403
        assert (await client.get("/api/v1/audit-logs", params={"token": rec_tok})).status_code == 200

        assert (await client.get("/api/v1/disputes")).status_code == 401
        assert (await client.get("/api/v1/disputes", params={"token": cand_tok})).status_code == 403
        assert (await client.get("/api/v1/disputes", params={"token": rec_tok})).status_code == 200

        assert (await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "Reviewing now."})).status_code == 401
        assert (await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "Reviewing now.", "token": cand_tok})).status_code == 403
        ok = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "Reviewing omitted skill.", "token": rec_tok})
        assert ok.status_code == 200 and ok.json()["dispute_status"] == "under_review"
        bad_tx = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "submitted", "reviewer_response": "Backward transition.", "token": rec_tok})
        assert bad_tx.status_code == 422

    async def test_exploit_proof_switch_role_mints_recruiter_token_for_audit_logs(self, client, seeded_api):
        sw = await client.post("/api/v1/auth/switch-role", params={"email": "alice@test.local", "target_role": "recruiter"})
        assert sw.status_code == 200
        audit = await client.get("/api/v1/audit-logs", params={"token": sw.json()["token"]})
        assert audit.status_code == 200


@pytest.mark.integration
class TestAccessPolicyViolations:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-037: switch-role must be removed or admin-only")
    async def test_policy_switch_role_removed(self, client, seeded_api):
        resp = await client.post("/api/v1/auth/switch-role", params={"email": "alice@test.local", "target_role": "recruiter"})
        assert resp.status_code in (403, 404, 405, 410)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: seed-demo must be removed or admin-only")
    async def test_policy_seed_demo_removed(self, client, seeded_api):
        resp = await client.post("/api/v1/applications/seed-demo", params={"user_email": "alice@test.local"})
        assert resp.status_code in (403, 404, 405, 410)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-038: screenings/clear DELETE must require recruiter auth (401)")
    async def test_policy_screenings_clear_delete_401(self, client, seeded_api):
        assert (await client.delete("/api/v1/screenings/clear")).status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-038: screenings/clear POST must require recruiter auth (401)")
    async def test_policy_screenings_clear_post_401(self, client, seeded_api):
        assert (await client.post("/api/v1/screenings/clear")).status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /auth/profile must return 401 without token")
    async def test_policy_get_profile_401(self, client, seeded_api):
        assert (await client.get("/api/v1/auth/profile", params={"email": "alice@test.local"})).status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /auth/profile IDOR blocked")
    async def test_policy_get_profile_idor(self, client, seeded_api):
        resp = await client.get("/api/v1/auth/profile", params={"email": "alice@test.local", "token": seeded_api["bob_token"]})
        assert resp.status_code in (403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: PUT /auth/profile IDOR blocked")
    async def test_policy_put_profile_idor(self, client, seeded_api):
        resp = await client.put("/api/v1/auth/profile", params={"email": "alice@test.local", "token": seeded_api["bob_token"]}, json={"headline": "Tampered"})
        assert resp.status_code in (403, 404)

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api/v1/jobs/with-stats"),
        ("GET", "/api/v1/screenings"),
        ("GET", "/api/v1/stats"),
        ("GET", "/api/v1/benchmark/comparative"),
    ])
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: recruiter GET lacks 401")
    async def test_policy_recruiter_gets_401(self, client, seeded_api, method, path):
        assert (await client.request(method, path)).status_code == 401

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api/v1/jobs/with-stats"),
        ("GET", "/api/v1/screenings"),
        ("GET", "/api/v1/stats"),
        ("GET", "/api/v1/benchmark/comparative"),
    ])
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: recruiter GET lacks 403 for candidate")
    async def test_policy_recruiter_gets_403_candidate(self, client, seeded_api, method, path):
        assert (await client.request(method, path, params={"token": seeded_api["alice_token"]})).status_code == 403

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: write/upload/recruiter/candidate routes lack 401 unauth check")
    @pytest.mark.parametrize("key", [
        "post_jobs", "sync_live", "post_screen", "post_search", "job_screenings",
        "eval_highlight", "resume_highlight", "rank_candidates", "exec_summary",
        "record_decision", "gen_email", "resumes_upload", "screen_upload",
        "cand_optimize", "cand_roadmap", "post_disputes", "get_disputes_my",
        "apps_list", "apps_stats", "apps_create", "app_get", "app_put",
        "app_status", "app_reminder", "app_notes", "app_delete",
    ])
    async def test_policy_all_remaining_non_public_routes_require_401(self, client, seeded_api, key):
        job_id = seeded_api["job"].id
        res_id = seeded_api["resume"].id
        ev_id = seeded_api["ev"].id
        app_id = seeded_api["app"].id
        pdf = seeded_api["pdf_bytes"]

        with patch.object(router_mod.live_job_fetcher_service, "fetch_remote_tech_jobs", return_value={"status": "success", "jobs": []}):
            if key == "post_jobs":
                r = await client.post("/api/v1/jobs", json={"title": "Unauth Job", "description": "desc"})
            elif key == "sync_live":
                r = await client.post("/api/v1/jobs/sync-live")
            elif key == "post_screen":
                r = await client.post("/api/v1/screen", data={"resume_id": res_id, "job_id": job_id})
            elif key == "post_search":
                r = await client.post("/api/v1/search", data={"query": "python"})
            elif key == "job_screenings":
                r = await client.get(f"/api/v1/jobs/{job_id}/screenings")
            elif key == "eval_highlight":
                r = await client.get(f"/api/v1/screenings/{ev_id}/resume-highlight")
            elif key == "resume_highlight":
                r = await client.get(f"/api/v1/resumes/{res_id}/highlight")
            elif key == "rank_candidates":
                r = await client.post("/api/v1/recruiter/rank-candidates", data={"job_description": "Python", "required_skills": "Python"})
            elif key == "exec_summary":
                r = await client.post("/api/v1/recruiter/executive-summary", data={"candidate_name": "Alice"})
            elif key == "record_decision":
                r = await client.post("/api/v1/recruiter/record-decision", data={"evaluation_id": ev_id, "decision": "SHORTLIST"})
            elif key == "gen_email":
                r = await client.post("/api/v1/recruiter/generate-email", data={"candidate_name": "Alice"})
            elif key == "resumes_upload":
                r = await client.post("/api/v1/resumes/upload", files={"file": ("synth.pdf", pdf, "application/pdf")})
            elif key == "screen_upload":
                r = await client.post("/api/v1/screen-upload", files={"file": ("synth.pdf", pdf, "application/pdf")}, data={"job_id": str(job_id)})
            elif key == "cand_optimize":
                r = await client.post("/api/v1/candidate/optimize", files={"file": ("synth.pdf", pdf, "application/pdf")}, data={"job_id": str(job_id)})
            elif key == "cand_roadmap":
                r = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": "Docker"})
            elif key == "post_disputes":
                r = await client.post("/api/v1/disputes", data={
                    "evaluation_id": ev_id,
                    "candidate_email": "alice@test.local",
                    "reason_category": "parsing_error",
                    "explanation": "Unauthenticated dispute test explanation.",
                })
            elif key == "get_disputes_my":
                r = await client.get("/api/v1/disputes/my", params={"candidate_email": "alice@test.local"})
            elif key == "apps_list":
                r = await client.get("/api/v1/applications", params={"user_email": "alice@test.local"})
            elif key == "apps_stats":
                r = await client.get("/api/v1/applications/stats", params={"user_email": "alice@test.local"})
            elif key == "apps_create":
                r = await client.post("/api/v1/applications", json={"company_name": "Co", "job_title": "Dev", "user_email": "alice@test.local"})
            elif key == "app_get":
                r = await client.get(f"/api/v1/applications/{app_id}")
            elif key == "app_put":
                r = await client.put(f"/api/v1/applications/{app_id}", json={"notes": "unauth"})
            elif key == "app_status":
                r = await client.patch(f"/api/v1/applications/{app_id}/status", json={"status": "interview"})
            elif key == "app_reminder":
                r = await client.patch(f"/api/v1/applications/{app_id}/toggle-reminder")
            elif key == "app_notes":
                r = await client.patch(f"/api/v1/applications/{app_id}/notes", json={"notes": "unauth"})
            elif key == "app_delete":
                r = await client.delete(f"/api/v1/applications/{app_id}")
            else:
                raise AssertionError(f"Unhandled key: {key}")
        assert r.status_code == 401
