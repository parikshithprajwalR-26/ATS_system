"""
Milestone 3.2 - Business endpoint tests: Applications CRUD & Disputes workflow.

Reads DISPUTE_STATUS_TRANSITIONS directly from db_models so every transition
is derived and asserted against the real lifecycle map.
"""

import pytest
from sqlalchemy import select

from app.models.db_models import (
    AuditLog,
    DISPUTE_STATUS_TRANSITIONS,
    JobApplication,
    ScreeningDispute,
)


@pytest.mark.integration
class TestApplicationsEndpoints:
    async def test_application_full_crud_lifecycle_and_db_verification(self, client, db_session, make_user):
        import importlib
        auth_mod = importlib.import_module("app.services.auth_service")
        user = await make_user(name="App Alice", email="appalice@test.local", role="candidate")
        hdr = {"Authorization": f"Bearer {auth_mod.generate_auth_token(user.id, user.email, 'candidate')}"}

        # CREATE (with timezone-aware datetime -> converted to naive)
        create_payload = {
            "company_name": "Acme Corp",
            "job_title": "Backend Developer",
            "location": "Remote",
            "status": "applied",
            "applied_date": "2026-12-01T10:30:00+05:30",
            "reminder_task": "Follow up",
            "user_email": user.email,
        }
        r_create = await client.post("/api/v1/applications", json=create_payload, headers=hdr)
        assert r_create.status_code == 200
        app_id = r_create.json()["id"]
        assert r_create.json()["status"] == "applied"
        assert len(r_create.json()["status_history"]) == 1

        row = (await db_session.execute(select(JobApplication).where(JobApplication.id == app_id))).scalar_one()
        assert row.user_id == user.id
        assert row.applied_date.tzinfo is None  # aware stripped to naive

        # READ
        r_get = await client.get(f"/api/v1/applications/{app_id}", headers=hdr)
        assert r_get.status_code == 200
        assert r_get.json()["company_name"] == "Acme Corp"

        # UPDATE (PUT with naive datetime)
        r_put = await client.put(f"/api/v1/applications/{app_id}", json={
            "company_name": "Acme Updated",
            "status": "interview",
            "interview_date": "2026-12-10T14:00:00",
            "status_note": "Round 1 booked",
        }, headers=hdr)
        assert r_put.status_code == 200
        assert r_put.json()["company_name"] == "Acme Updated"
        assert r_put.json()["status"] == "interview"
        assert len(r_put.json()["status_history"]) == 2

        # PATCH status (any transition allowed — INFO note)
        r_st = await client.patch(f"/api/v1/applications/{app_id}/status", json={"status": "applied", "note": "Back to applied"}, headers=hdr)
        assert r_st.status_code == 200
        assert r_st.json()["status"] == "applied"
        assert len(r_st.json()["status_history"]) == 3

        # PATCH toggle-reminder twice returns to original value (0 -> 1 -> 0)
        t1 = await client.patch(f"/api/v1/applications/{app_id}/toggle-reminder", headers=hdr)
        t2 = await client.patch(f"/api/v1/applications/{app_id}/toggle-reminder", headers=hdr)
        assert t1.status_code == 200 and t1.json()["reminder_completed"] == 1
        assert t2.status_code == 200 and t2.json()["reminder_completed"] == 0

        # PATCH notes (very long 50k chars)
        long_notes = "N" * 50_000
        r_notes = await client.patch(f"/api/v1/applications/{app_id}/notes", json={"notes": long_notes}, headers=hdr)
        assert r_notes.status_code == 200
        assert len(r_notes.json()["notes"]) == 50_000

        # DELETE twice (second returns 404)
        d1 = await client.delete(f"/api/v1/applications/{app_id}", headers=hdr)
        d2 = await client.delete(f"/api/v1/applications/{app_id}", headers=hdr)
        assert d1.status_code == 200
        assert d2.status_code == 404

    async def test_application_defaults_invalid_status_and_404s(self, client, candidate_headers):
        # Owner defaults to authenticated caller's email (no longer hardcoded candidate@ats.ai)
        r_def = await client.post("/api/v1/applications", json={"company_name": "DefaultCo", "job_title": "Eng"}, headers=candidate_headers)
        assert r_def.status_code == 200
        assert r_def.json()["user_email"] == "__fixture_candidate__@test.local"

        # Invalid status & missing required fields -> 422
        assert (await client.post("/api/v1/applications", json={"company_name": "X", "job_title": "Y", "status": "hired"}, headers=candidate_headers)).status_code == 422
        assert (await client.post("/api/v1/applications", json={}, headers=candidate_headers)).status_code == 422

        # Unknown ID -> 404 on every item endpoint
        unknown = 999999
        assert (await client.get(f"/api/v1/applications/{unknown}", headers=candidate_headers)).status_code == 404
        assert (await client.put(f"/api/v1/applications/{unknown}", json={"company_name": "X"}, headers=candidate_headers)).status_code == 404
        assert (await client.patch(f"/api/v1/applications/{unknown}/status", json={"status": "offer"}, headers=candidate_headers)).status_code == 404
        assert (await client.patch(f"/api/v1/applications/{unknown}/toggle-reminder", headers=candidate_headers)).status_code == 404
        assert (await client.patch(f"/api/v1/applications/{unknown}/notes", json={"notes": "n"}, headers=candidate_headers)).status_code == 404
        assert (await client.delete(f"/api/v1/applications/{unknown}", headers=candidate_headers)).status_code == 404


@pytest.mark.integration
class TestDisputesEndpoints:
    async def test_submit_dispute_valid_boundaries_and_duplicate_409(self, client, db_session, make_user, make_job, make_resume, make_evaluation):
        import importlib
        auth_mod = importlib.import_module("app.services.auth_service")

        cand = await make_user(name="Disp Alice", email="dispalice@test.local", role="candidate")
        hdr = {"Authorization": f"Bearer {auth_mod.generate_auth_token(cand.id, cand.email, 'candidate')}"}
        job = await make_job()
        resume = await make_resume(candidate_name="Disp Alice", email=cand.email)
        ev = await make_evaluation(resume=resume, job=job)

        # Invalid reason_category -> 422
        r_bad_cat = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "invalid_cat", "explanation": "Valid explanation length",
        }, headers=hdr)
        assert r_bad_cat.status_code == 422 and "detail" in r_bad_cat.json()

        # Explanation boundary: 9 -> 422, 2001 -> 422
        r_9 = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "x" * 9,
        }, headers=hdr)
        assert r_9.status_code == 422
        r_2001 = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "x" * 2001,
        }, headers=hdr)
        assert r_2001.status_code == 422

        # Missing evaluation -> 404
        r_404 = await client.post("/api/v1/disputes", data={
            "evaluation_id": 999999, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "x" * 10,
        }, headers=hdr)
        assert r_404.status_code == 404

        # Explanation boundary: 10 chars -> 200
        r_10 = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "x" * 10,
        }, headers=hdr)
        assert r_10.status_code == 200
        d_id = r_10.json()["dispute_id"]
        d_row = (await db_session.execute(select(ScreeningDispute).where(ScreeningDispute.id == d_id))).scalar_one()
        assert d_row.status == "submitted"
        audit_row = (await db_session.execute(select(AuditLog).where(AuditLog.event_type == "dispute_submitted", AuditLog.entity_id == d_id))).scalar_one()
        assert audit_row.actor_email == cand.email

        # Duplicate open dispute -> 409 shape
        r_dup = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "Duplicate attempt text",
        }, headers=hdr)
        assert r_dup.status_code == 409
        assert "detail" in r_dup.json() and f"id={d_id}" in r_dup.json()["detail"]

        # Explanation boundary: 2000 chars -> 200 (separate evaluation)
        ev2 = await make_evaluation(resume=resume, job=job)
        r_2000 = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev2.id, "candidate_email": cand.email,
            "reason_category": "parsing_error", "explanation": "y" * 2000,
        }, headers=hdr)
        assert r_2000.status_code == 200

    async def test_dispute_review_transitions_and_response_length(self, client, db_session, make_user, make_job, make_resume, make_evaluation):
        import importlib
        auth_mod = importlib.import_module("app.services.auth_service")

        cand = await make_user(name="Rev Cand", email="revcand@test.local", role="candidate")
        rec = await make_user(name="Rev Rec", email="revrec@test.local", role="recruiter")
        cand_hdr = {"Authorization": f"Bearer {auth_mod.generate_auth_token(cand.id, cand.email, 'candidate')}"}
        rec_hdr = {"Authorization": f"Bearer {auth_mod.generate_auth_token(rec.id, rec.email, 'recruiter')}"}
        job = await make_job()
        resume = await make_resume(candidate_name="Rev Cand", email=cand.email)
        ev = await make_evaluation(resume=resume, job=job)

        d_resp = await client.post("/api/v1/disputes", data={
            "evaluation_id": ev.id, "candidate_email": cand.email,
            "reason_category": "omitted_skill", "explanation": "FastAPI missing from skills.",
        }, headers=cand_hdr)
        d_id = d_resp.json()["dispute_id"]

        # Candidate token on review -> 403
        r_cand = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "Trying"}, headers=cand_hdr)
        assert r_cand.status_code == 403

        # Hand-derived transition checks from DISPUTE_STATUS_TRANSITIONS:
        #   submitted    -> allowed: {under_review}; disallowed: {submitted, resolved, rejected}
        #   under_review -> allowed: {resolved, rejected}; disallowed: {submitted, under_review}
        #   resolved     -> allowed: set()
        assert DISPUTE_STATUS_TRANSITIONS["submitted"] == {"under_review"}
        assert DISPUTE_STATUS_TRANSITIONS["under_review"] == {"resolved", "rejected"}
        assert DISPUTE_STATUS_TRANSITIONS["resolved"] == set()
        assert DISPUTE_STATUS_TRANSITIONS["rejected"] == set()

        for bad_target in ("submitted", "resolved", "rejected"):
            r_bad = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": bad_target, "reviewer_response": "Valid resp"}, headers=rec_hdr)
            assert r_bad.status_code == 422

        # reviewer_response boundary: 4 chars -> 422, 5 chars -> 200
        r_4 = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "1234"}, headers=rec_hdr)
        assert r_4.status_code == 422
        r_5 = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "under_review", "reviewer_response": "12345"}, headers=rec_hdr)
        assert r_5.status_code == 200 and r_5.json()["dispute_status"] == "under_review"

        # under_review -> disallowed: submitted, under_review
        for bad_target in ("submitted", "under_review"):
            assert (await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": bad_target, "reviewer_response": "Valid resp"}, headers=rec_hdr)).status_code == 422

        # under_review -> resolved -> terminal
        r_res = await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": "resolved", "reviewer_response": "Verified and noted."}, headers=rec_hdr)
        assert r_res.status_code == 200 and r_res.json()["dispute_status"] == "resolved"
        for target in ("submitted", "under_review", "resolved", "rejected"):
            assert (await client.put(f"/api/v1/disputes/{d_id}/review", data={"new_status": target, "reviewer_response": "After close"}, headers=rec_hdr)).status_code == 422
