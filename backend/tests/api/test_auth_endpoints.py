"""
Phase 3 - API tests for auth endpoints (/api/v1/auth/*).

Runs strictly against ats_test (SAVEPOINT rollback) and resumes_test Qdrant.
Expired-token tests patch auth_service.time.time (no sleep).
"""

import importlib

import pytest
from sqlalchemy import select

from app.models.db_models import User

auth_mod = importlib.import_module("app.services.auth_service")


def _assert_no_password_hash_in_body(resp_json, known_hash: str | None = None):
    raw = str(resp_json)
    assert "password_hash" not in raw
    if known_hash:
        assert known_hash not in raw


@pytest.mark.integration
class TestAuthSignupValidationAndRole:
    async def test_signup_stores_hashed_password_hides_hash_and_rejects_duplicate(self, client, db_session):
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
        assert body["user"]["role"] == "candidate"

        stored = (await db_session.execute(select(User).where(User.email == "dana@test.local"))).scalar_one()
        assert stored.password_hash != "StrongPassword!42"
        assert "$" in stored.password_hash
        assert auth_mod.verify_password("StrongPassword!42", stored.password_hash) is True
        _assert_no_password_hash_in_body(body, stored.password_hash)

        dup = await client.post("/api/v1/auth/signup", json={
            "name": "Dana Two",
            "email": "dana@test.local",
            "password": "StrongPassword!42",
            "role": "candidate",
        })
        assert dup.status_code == 400
        _assert_no_password_hash_in_body(dup.json(), stored.password_hash)

    @pytest.mark.parametrize("bad_payload", [
        {},                                                                    # empty body
        {"name": "Only Name"},                                                 # missing fields
        {"name": "Bad Email", "email": "not-an-email", "password": "pw"},      # invalid email
        {"name": 123, "email": "type@test.local", "password": ["not-a-str"]},  # wrong types
    ])
    async def test_signup_validation_rejects_bad_inputs(self, client, bad_payload):
        resp = await client.post("/api/v1/auth/signup", json=bad_payload)
        assert resp.status_code == 422

    async def test_signup_role_from_body_characterization_def_040(self, client, db_session):
        resp = await client.post("/api/v1/auth/signup", json={
            "name": "Eve Role",
            "email": "everole@test.local",
            "password": "StrongPassword!42",
            "role": "recruiter",
        })
        assert resp.status_code == 200
        stored = (await db_session.execute(select(User).where(User.email == "everole@test.local"))).scalar_one()
        assert stored.role == "recruiter"
        _assert_no_password_hash_in_body(resp.json(), stored.password_hash)

    async def test_signup_omitted_role_defaults_to_recruiter_db_row(self, client, db_session):
        resp = await client.post("/api/v1/auth/signup", json={
            "name": "Omit Role",
            "email": "omitrole@test.local",
            "password": "StrongPassword!42",
        })
        assert resp.status_code == 200
        stored_omit = (await db_session.execute(select(User).where(User.email == "omitrole@test.local"))).scalar_one()
        assert stored_omit.role == "recruiter"
        _assert_no_password_hash_in_body(resp.json(), stored_omit.password_hash)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-040: omitted role defaults to recruiter instead of candidate, and recruiter is self-assignable")
    async def test_spec_signup_default_role_must_be_candidate_and_not_recruiter(self, client, db_session):
        resp_default = await client.post("/api/v1/auth/signup", json={
            "name": "Default Cand Spec",
            "email": "defcand@test.local",
            "password": "StrongPassword!42",
        })
        assert resp_default.status_code == 200
        assert resp_default.json()["user"]["role"] == "candidate"

        resp_rec = await client.post("/api/v1/auth/signup", json={
            "name": "Eve Escalate",
            "email": "eve@test.local",
            "password": "StrongPassword!42",
            "role": "recruiter",
        })
        assert resp_rec.status_code in (400, 403, 422) or resp_rec.json()["user"]["role"] != "recruiter"


@pytest.mark.integration
class TestAuthLoginMeProfileAndSwitchRole:
    async def test_login_cases_identical_error_and_sqli_strings(self, client, db_session):
        pw_hash = auth_mod.hash_password("ValidPass!9")
        u = User(name="Frank Test", email="frank@test.local", password_hash=pw_hash, role="candidate")
        db_session.add(u)
        await db_session.flush()

        ok = await client.post("/api/v1/auth/login", json={"email": "FRANK@test.local", "password": "ValidPass!9"})
        assert ok.status_code == 200
        assert auth_mod.verify_auth_token(ok.json()["token"])["uid"] == u.id
        _assert_no_password_hash_in_body(ok.json(), pw_hash)

        bad_pw = await client.post("/api/v1/auth/login", json={"email": "frank@test.local", "password": "wrong"})
        unknown = await client.post("/api/v1/auth/login", json={"email": "nobody@test.local", "password": "ValidPass!9"})
        assert bad_pw.status_code == 401
        assert unknown.status_code == 401
        # No user enumeration: identical error detail
        assert bad_pw.json() == unknown.json()
        _assert_no_password_hash_in_body(bad_pw.json(), pw_hash)

        # SQL-injection-like strings must fail cleanly with 401
        sqli = await client.post("/api/v1/auth/login", json={"email": "' OR 1=1 --", "password": "' OR '1'='1"})
        assert sqli.status_code == 401
        assert sqli.json() == bad_pw.json()

    async def test_auth_me_valid_expired_tampered_none(self, client, db_session, monkeypatch):
        pw_hash = auth_mod.hash_password("ValidPass!9")
        u = User(name="Grace Test", email="grace@test.local", password_hash=pw_hash, role="candidate")
        db_session.add(u)
        await db_session.flush()

        fixed_now = 1700000000
        monkeypatch.setattr(auth_mod.time, "time", lambda: fixed_now)
        tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")

        assert (await client.get("/api/v1/auth/me")).status_code == 401
        bad_sig = tok[:-1] + ("0" if tok[-1] != "0" else "1")
        assert (await client.get("/api/v1/auth/me", params={"token": bad_sig})).status_code == 401

        me = await client.get("/api/v1/auth/me", params={"token": tok})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "grace@test.local"
        _assert_no_password_hash_in_body(me.json(), pw_hash)

        # Fast-forward past 7-day expiry without sleeping
        monkeypatch.setattr(auth_mod.time, "time", lambda: fixed_now + 604801)
        assert (await client.get("/api/v1/auth/me", params={"token": tok})).status_code == 401

    async def test_own_profile_and_switch_role_hide_password_hash(self, client, db_session):
        pw_hash = auth_mod.hash_password("ValidPass!9")
        u = User(name="Heidi Test", email="heidi@test.local", password_hash=pw_hash, role="candidate")
        db_session.add(u)
        await db_session.flush()
        tok = auth_mod.generate_auth_token(u.id, u.email, "candidate")

        upd = await client.put("/api/v1/auth/profile", params={"token": tok}, json={"headline": "Updated Engineer", "experience_years": 5.5})
        assert upd.status_code == 200
        assert upd.json()["profile"]["headline"] == "Updated Engineer"
        _assert_no_password_hash_in_body(upd.json(), pw_hash)

        got = await client.get("/api/v1/auth/profile", params={"token": tok})
        assert got.status_code == 200
        _assert_no_password_hash_in_body(got.json(), pw_hash)

        sw = await client.post("/api/v1/auth/switch-role", params={"email": "heidi@test.local", "target_role": "recruiter"})
        assert sw.status_code == 200
        _assert_no_password_hash_in_body(sw.json(), pw_hash)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-041: profile without email/token silently defaults to candidate@ats.ai instead of 401")
    async def test_spec_profile_without_token_or_email_must_not_default(self, client, db_session):
        default_user = User(name="Default Cand", email="candidate@ats.ai", password_hash=auth_mod.hash_password("Pw1!"), role="candidate")
        db_session.add(default_user)
        await db_session.flush()
        resp = await client.get("/api/v1/auth/profile")
        assert resp.status_code == 401
