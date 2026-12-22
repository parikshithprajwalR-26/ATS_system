"""
Profile accuracy, clearing, validation, and name-matched resume-to-profile sync tests.
Runs strictly against ats_test and resumes_test under the autouse guard.
"""

import importlib
import pytest
from sqlalchemy import select

from app.models.db_models import User

auth_mod = importlib.import_module("app.services.auth_service")


def _hdr(user: User) -> dict[str, str]:
    tok = auth_mod.generate_auth_token(user.id, user.email, user.role)
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.integration
class TestProfileAccuracyAndUpdate:
    async def test_profile_get_update_clear_and_validation(self, client, db_session, make_user):
        u = await make_user(name="Jordan Blake", email="jordan.blake@test.local", role="candidate")
        hdr = _hdr(u)

        # Fresh user has honest empty fields
        got = await client.get("/api/v1/auth/profile", headers=hdr)
        assert got.status_code == 200
        prof = got.json()["profile"]
        assert prof["email"] == "jordan.blake@test.local"
        assert prof["name"] == "Jordan Blake"
        assert prof["headline"] is None
        assert prof["phone"] is None
        assert prof["skills"] == []

        # Update fields and confirm persistence
        upd = await client.put("/api/v1/auth/profile", headers=hdr, json={
            "name": "Jordan M. Blake",
            "headline": "Backend Engineer",
            "company": "Acme",
            "location": "Bengaluru, IN",
            "phone": "+91-9876543210",
            "experience_years": 4.5,
            "bio": "Python & FastAPI developer.",
            "skills": ["Python", " FastAPI ", ""],
            "linkedin_url": "https://linkedin.com/in/jordanblake",
            "github_url": "https://github.com/jordanblake",
        })
        assert upd.status_code == 200
        p2 = upd.json()["profile"]
        assert p2["name"] == "Jordan M. Blake"
        assert p2["skills"] == ["Python", "FastAPI"]
        assert p2["experience_years"] == 4.5
        assert p2["linkedin_url"] == "https://linkedin.com/in/jordanblake"

        # Clearing optional fields with "" stores None in DB
        clr = await client.put("/api/v1/auth/profile", headers=hdr, json={
            "headline": "",
            "company": "   ",
            "phone": "",
            "location": "",
            "bio": "",
            "linkedin_url": "",
            "github_url": "",
        })
        assert clr.status_code == 200
        p3 = clr.json()["profile"]
        for field in ("headline", "company", "phone", "location", "bio", "linkedin_url", "github_url"):
            assert p3[field] is None, f"Expected {field} cleared to None, got {p3[field]!r}"

        # Validation: blank name & negative experience rejected with 422
        assert (await client.put("/api/v1/auth/profile", headers=hdr, json={"name": "   "})).status_code == 422
        assert (await client.put("/api/v1/auth/profile", headers=hdr, json={"experience_years": -1.0})).status_code == 422


@pytest.mark.integration
class TestResumeToProfileAutoSync:
    async def test_upload_matching_name_updates_profile_without_changing_email_or_role(
        self, client, db_session, make_user
    ):
        u = await make_user(name="Parikshith Prajwal", email="parik.test@test.local", role="candidate")
        hdr = _hdr(u)

        resume_text = (
            "Parikshith Prajwal\n"
            "Email: different-email@other.local | Phone: 555-123-4567\n"
            "https://linkedin.com/in/parikshith-dev | https://github.com/parikshith-dev\n\n"
            "SUMMARY:\n"
            "Full-stack Python engineer with 5 years experience building FastAPI and Docker apps.\n\n"
            "SKILLS:\n"
            "Python, FastAPI, Docker, PostgreSQL\n"
        ).encode("utf-8")

        resp = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("resume.txt", resume_text, "text/plain")},
            headers=hdr,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["profile_updated"] is True
        up = body["updated_profile"]
        assert up["email"] == "parik.test@test.local"  # never overwritten
        assert up["role"] == "candidate"               # never overwritten
        assert up["phone"] == "555-123-4567"
        assert up["experience_years"] == 5.0
        assert "Python" in up["skills"] and "FastAPI" in up["skills"]
        assert "Full-stack Python engineer" in (up["bio"] or "")
        assert up["linkedin_url"] == "https://linkedin.com/in/parikshith-dev"
        assert up["github_url"] == "https://github.com/parikshith-dev"

        # Confirm persisted in DB
        refreshed = (await db_session.execute(select(User).where(User.id == u.id))).scalar_one()
        assert refreshed.phone == "555-123-4567"
        assert refreshed.experience_years == 5.0

    async def test_upload_non_matching_or_generic_name_does_not_overwrite_profile(
        self, client, db_session, make_user
    ):
        u = await make_user(name="Alice Mercer", email="alice.mercer@test.local", role="candidate")
        u.phone = "111-222-3333"
        u.skills = ["SQL"]
        u.experience_years = 2.0
        await db_session.flush()
        hdr = _hdr(u)

        other_resume = (
            "Bob Johnson\n"
            "Phone: 999-888-7777\n"
            "10 years experience in Kubernetes, Go, Rust.\n"
        ).encode("utf-8")
        r_other = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("bob.txt", other_resume, "text/plain")},
            headers=hdr,
        )
        assert r_other.status_code == 200
        assert r_other.json()["profile_updated"] is False
        assert r_other.json()["updated_profile"] is None

        generic_resume = b"Candidate\nPhone: 777-666-5555\n8 years experience in Java.\n"
        r_gen = await client.post(
            "/api/v1/resumes/upload",
            files={"file": ("gen.txt", generic_resume, "text/plain")},
            headers=hdr,
        )
        assert r_gen.status_code == 200
        assert r_gen.json()["profile_updated"] is False

        refreshed = (await db_session.execute(select(User).where(User.id == u.id))).scalar_one()
        assert refreshed.phone == "111-222-3333"
        assert refreshed.skills == ["SQL"]
        assert refreshed.experience_years == 2.0

    async def test_candidate_optimize_syncs_profile_on_middle_name_match(
        self, client, db_session, make_user, make_job
    ):
        u = await make_user(name="Maya Rao", email="maya.rao@test.local", role="candidate")
        job = await make_job(title="ML Engineer")
        hdr = _hdr(u)

        resp = await client.post(
            "/api/v1/candidate/optimize",
            data={
                "resume_text": (
                    "Dr. Maya K. Rao\n"
                    "Phone: 415-555-0199\n"
                    "https://github.com/mayarao\n"
                    "6 years experience in Python, PyTorch, Docker.\n"
                ),
                "job_id": str(job.id),
            },
            headers=hdr,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["profile_updated"] is True
        assert body["updated_profile"]["phone"] == "415-555-0199"
        assert body["updated_profile"]["github_url"] == "https://github.com/mayarao"
        assert "PyTorch" in body["updated_profile"]["skills"]
        assert body["updated_profile"]["experience_years"] == 6.0

    async def test_screen_upload_syncs_recruiter_profile_only_when_name_matches(
        self, client, db_session, make_user, make_job
    ):
        rec = await make_user(name="Sam Taylor", email="sam.taylor@test.local", role="recruiter")
        job = await make_job(title="Engineer")
        hdr = _hdr(rec)

        r_other = await client.post(
            "/api/v1/screen-upload",
            data={
                "resume_text": "Other Person\nPhone: 222-333-4444\n4 years experience in Python.",
                "job_id": str(job.id),
            },
            headers=hdr,
        )
        assert r_other.status_code == 200
        assert r_other.json()["profile_updated"] is False

        r_self = await client.post(
            "/api/v1/screen-upload",
            data={
                "resume_text": "Sam Taylor\nPhone: 333-444-5555\n7 years experience in Python, SQL.",
                "job_id": str(job.id),
            },
            headers=hdr,
        )
        assert r_self.status_code == 200
        assert r_self.json()["profile_updated"] is True
        assert r_self.json()["updated_profile"]["phone"] == "333-444-5555"
        assert r_self.json()["updated_profile"]["role"] == "recruiter"
