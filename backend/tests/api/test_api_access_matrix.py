"""
Phase 3 - API Access Matrix & Auth/Authorization Integration Tests.

Runs strictly against ats_test (rolled back via SAVEPOINT) and resumes_test Qdrant.
External live job fetches are mocked so no outbound network calls occur.
Access policy source: project owner's confirmed policy (PUBLIC / ANY LOGGED-IN / RECRUITER ONLY / REMOVED).
"""

import base64
import hashlib
import hmac
import importlib
import json
import time
from unittest.mock import patch

import pytest
import pytest_asyncio

from app.models.db_models import (
    JobApplication,
    JobPosting,
    Resume,
    ScreeningDispute,
    ScreeningEvaluation,
    User,
)

auth_mod = importlib.import_module("app.services.auth_service")
router_mod = importlib.import_module("app.api.v1.router")


def _make_expired_token(user_id: int, email: str, role: str) -> str:
    payload = {"uid": user_id, "email": email, "role": role, "exp": int(time.time()) - 60, "rnd": "deadbeef"}
    b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(auth_mod.SECRET_KEY.encode(), b64.encode(), hashlib.sha256).hexdigest()
    return f"ats_{b64}.{sig}"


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
    }


def _mock_sync_live():
    return patch.object(
        router_mod.live_job_fetcher_service,
        "fetch_remote_tech_jobs",
        return_value={"status": "success", "jobs": []},
    )


# =====================================================================
# PART 1: WORKING PUBLIC, AUTH & RECRUITER-GATED BEHAVIORS (PASS)
# =====================================================================

@pytest.mark.integration
class TestPublicAndWorkingAuth:
    async def test_public_health_jobs_and_weight_validation(self, client, seeded_api):
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/api/v1/health")).status_code == 200

        r3 = await client.get("/api/v1/jobs")
        assert r3.status_code == 200
        assert any(j["title"] == "Test Backend Engineer" for j in r3.json())

        r4 = await client.post("/api/v1/screening/weights/validate", json={
            "scoring_path": "three_factor",
            "weights": {"semantic": 0.40, "skill": 0.35, "experience": 0.25},
        })
        assert r4.status_code == 200

        r5 = await client.post("/api/v1/screening/weights/validate", json={
            "scoring_path": "three_factor",
            "weights": {"semantic": 0.90, "skill": 0.35, "experience": 0.25},
        })
        assert r5.status_code == 400 and "detail" in r5.json()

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

        ok = await client.put(f"/api/v1/disputes/{d_id}/review", data={
            "new_status": "under_review",
            "reviewer_response": "Recruiter is reviewing the omitted skill claim.",
            "token": rec_tok,
        })
        assert ok.status_code == 200 and ok.json()["dispute_status"] == "under_review"

        bad_tx = await client.put(f"/api/v1/disputes/{d_id}/review", data={
            "new_status": "submitted",
            "reviewer_response": "Trying invalid backward transition.",
            "token": rec_tok,
        })
        assert bad_tx.status_code == 422

    async def test_exploit_proof_switch_role_mints_recruiter_token_for_audit_logs(self, client, seeded_api):
        """Characterization test proving DEF-037 bypasses recruiter-only /audit-logs."""
        sw = await client.post("/api/v1/auth/switch-role", params={
            "email": "alice@test.local",
            "target_role": "recruiter",
        })
        assert sw.status_code == 200
        escalated_token = sw.json()["token"]
        audit = await client.get("/api/v1/audit-logs", params={"token": escalated_token})
        assert audit.status_code == 200


# =====================================================================
# PART 2: ACCESS POLICY SPEC MATRIX (XFAIL — DEF-037..041)
# =====================================================================

@pytest.mark.integration
class TestAccessPolicyViolations:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-037: switch-role must be removed or admin-only")
    async def test_policy_switch_role_not_publicly_exposed(self, client, seeded_api):
        resp = await client.post("/api/v1/auth/switch-role", params={"email": "alice@test.local", "target_role": "recruiter"})
        assert resp.status_code in (403, 404, 405, 410)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: seed-demo must be removed or admin-only")
    async def test_policy_seed_demo_not_publicly_exposed(self, client, seeded_api):
        resp = await client.post("/api/v1/applications/seed-demo", params={"user_email": "alice@test.local"})
        assert resp.status_code in (403, 404, 405, 410)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-038: screenings/clear DELETE must require recruiter auth (401 unauth)")
    async def test_policy_screenings_clear_delete_requires_auth(self, client, seeded_api):
        resp = await client.delete("/api/v1/screenings/clear")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-038: screenings/clear POST must require recruiter auth (401 unauth)")
    async def test_policy_screenings_clear_post_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/screenings/clear")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /auth/profile must return 401 without token")
    async def test_policy_get_profile_requires_auth(self, client, seeded_api):
        resp = await client.get("/api/v1/auth/profile", params={"email": "alice@test.local"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /auth/profile must forbid reading another user's profile")
    async def test_policy_get_profile_idor_blocked(self, client, seeded_api):
        resp = await client.get("/api/v1/auth/profile", params={"email": "alice@test.local", "token": seeded_api["bob_token"]})
        assert resp.status_code in (403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: PUT /auth/profile must forbid updating another user's profile")
    async def test_policy_put_profile_idor_blocked(self, client, seeded_api):
        resp = await client.put(
            "/api/v1/auth/profile",
            params={"email": "alice@test.local", "token": seeded_api["bob_token"]},
            json={"headline": "Tampered"},
        )
        assert resp.status_code in (403, 404)

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api/v1/jobs/with-stats"),
        ("GET", "/api/v1/screenings"),
        ("GET", "/api/v1/stats"),
        ("GET", "/api/v1/benchmark/comparative"),
    ])
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: recruiter-only GET endpoints lack 401 auth check")
    async def test_policy_recruiter_get_endpoints_require_auth(self, client, seeded_api, method, path):
        resp = await client.request(method, path)
        assert resp.status_code == 401

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api/v1/jobs/with-stats"),
        ("GET", "/api/v1/screenings"),
        ("GET", "/api/v1/stats"),
        ("GET", "/api/v1/benchmark/comparative"),
    ])
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: recruiter-only GET endpoints lack 403 role check for candidates")
    async def test_policy_recruiter_get_endpoints_reject_candidate(self, client, seeded_api, method, path):
        resp = await client.request(method, path, params={"token": seeded_api["alice_token"]})
        assert resp.status_code == 403

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /jobs must require recruiter auth (401)")
    async def test_policy_post_jobs_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/jobs", json={"title": "Unauthorized Job", "description": "desc"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /jobs/sync-live must require recruiter auth (401)")
    async def test_policy_sync_live_requires_auth(self, client, seeded_api):
        with _mock_sync_live():
            resp = await client.post("/api/v1/jobs/sync-live")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /screen must require recruiter auth (401)")
    async def test_policy_post_screen_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/screen", data={"resume_id": seeded_api["resume"].id, "job_id": seeded_api["job"].id})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /search must require recruiter auth (401)")
    async def test_policy_post_search_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/search", data={"query": "python"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /jobs/{id}/screenings must require recruiter auth (401)")
    async def test_policy_job_screenings_requires_auth(self, client, seeded_api):
        resp = await client.get(f"/api/v1/jobs/{seeded_api['job'].id}/screenings")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /screenings/{id}/resume-highlight must require recruiter auth (401)")
    async def test_policy_eval_highlight_requires_auth(self, client, seeded_api):
        resp = await client.get(f"/api/v1/screenings/{seeded_api['ev'].id}/resume-highlight")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /resumes/{id}/highlight must require recruiter auth (401)")
    async def test_policy_resume_highlight_requires_auth(self, client, seeded_api):
        resp = await client.get(f"/api/v1/resumes/{seeded_api['resume'].id}/highlight")
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /recruiter/rank-candidates must require recruiter auth (401)")
    async def test_policy_recruiter_rank_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/recruiter/rank-candidates", data={"job_description": "Python", "required_skills": "Python"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-039: POST /candidate/skill-roadmap must require login (401)")
    async def test_policy_candidate_roadmap_requires_auth(self, client, seeded_api):
        resp = await client.post("/api/v1/candidate/skill-roadmap", data={"missing_skills": "Docker"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /applications exposes any user's rows without token (IDOR)")
    async def test_policy_applications_list_idor_blocked(self, client, seeded_api):
        resp = await client.get("/api/v1/applications", params={"user_email": "alice@test.local"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /applications/stats exposes any user's stats without token (IDOR)")
    async def test_policy_applications_stats_idor_blocked(self, client, seeded_api):
        resp = await client.get("/api/v1/applications/stats", params={"user_email": "alice@test.local"})
        assert resp.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /applications/{id} returns record without auth or ownership check")
    async def test_policy_application_detail_idor_blocked(self, client, seeded_api):
        resp = await client.get(f"/api/v1/applications/{seeded_api['app'].id}")
        assert resp.status_code in (401, 403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: GET /disputes/my returns disputes without token when candidate_email matches")
    async def test_policy_disputes_my_requires_token(self, client, seeded_api):
        resp = await client.get("/api/v1/disputes/my", params={"candidate_email": "alice@test.local"})
        assert resp.status_code == 401
