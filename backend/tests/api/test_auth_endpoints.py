"""
Phase 3 - API tests for auth endpoints (/api/v1/auth/*).

Runs strictly against ats_test (SAVEPOINT rollback) and resumes_test Qdrant.
"""

import importlib

import pytest
from sqlalchemy import select

from app.models.db_models import User

auth_mod = importlib.import_module("app.services.auth_service")


@pytest.mark.integration
class TestAuthEndpoints:
    async def test_signup_stores_hashed_password_and_rejects_duplicate(self, client, db_session):
        resp = await client.post("/api/v1/auth/signup", json={
            "name": "Dana Test",
            "email": "Dana@Test.Local",
            "password": "StrongPassword!42",
            "role": "candidate",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["token"].startswith("ats_")
        assert body["user"]["email"] == "dana@test.local"

        stored = (await db_session.execute(select(User).where(User.email == "dana@test.local"))).scalar_one()
        assert stored.password_hash != "StrongPassword!42"
        assert "$" in stored.password_hash
        assert auth_mod.verify_password("StrongPassword!42", stored.password_hash) is True

        dup = await client.post("/api/v1/auth/signup", json={
            "name": "Dana Two",
            "email": "dana@test.local",
            "password": "StrongPassword!42",
            "role": "candidate",
        })
        assert dup.status_code in (400, 409)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-040: signup accepts arbitrary role='recruiter' from request body")
    async def test_spec_signup_must_not_allow_self_assigned_recruiter_role(self, client):
        resp = await client.post("/api/v1/auth/signup", json={
            "name": "Eve Escalate",
            "email": "eve@test.local",
            "password": "StrongPassword!42",
            "role": "recruiter",
        })
        assert resp.status_code in (400, 403, 422) or resp.json()["user"]["role"] != "recruiter"

    async def test_login_valid_wrong_password_and_unknown_email(self, client, db_session):
        u = User(name="Frank Test", email="frank@test.local", password_hash=auth_mod.hash_password("ValidPass!9"), role="candidate")
        db_session.add(u)
        await db_session.flush()

        ok = await client.post("/api/v1/auth/login", json={"email": "FRANK@test.local", "password": "ValidPass!9"})
        assert ok.status_code == 200
        assert auth_mod.verify_auth_token(ok.json()["token"])["uid"] == u.id

        bad_pw = await client.post("/api/v1/auth/login", json={"email": "frank@test.local", "password": "wrong"})
        assert bad_pw.status_code == 401

        unknown = await client.post("/api/v1/auth/login", json={"email": "nobody@test.local", "password": "ValidPass!9"})
        assert unknown.status_code == 401

    async def test_auth_me_and_own_profile_update(self, client, db_session):
        u = User(name="Grace Test", email="grace@test.local", password_hash=auth_mod.hash_password("ValidPass!9"), role="candidate")
        db_session.add(u)
        await db_session.flush()
        tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")

        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await client.get("/api/v1/auth/me", params={"token": "ats_bad.sig"})).status_code == 401

        me = await client.get("/api/v1/auth/me", params={"token": tok})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "grace@test.local"

        upd = await client.put(
            "/api/v1/auth/profile",
            params={"token": tok},
            json={"headline": "Updated Engineer", "experience_years": 5.5},
        )
        assert upd.status_code == 200
        assert upd.json()["profile"]["headline"] == "Updated Engineer"

        got = await client.get("/api/v1/auth/profile", params={"token": tok})
        assert got.status_code == 200
        assert got.json()["profile"]["headline"] == "Updated Engineer"
