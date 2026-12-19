"""
Phase 3 - Unit tests for backend/app/services/auth_service.py.

Pure unit tests (@pytest.mark.unit): no DB, no Qdrant, no network, no model.
"""

import base64
import hashlib
import hmac
import importlib
import json
import time

import pytest

auth_mod = importlib.import_module("app.services.auth_service")


@pytest.mark.unit
class TestPasswordHashing:
    def test_hash_password_format_and_random_salt(self):
        h1 = auth_mod.hash_password("MyTestPass!99")
        h2 = auth_mod.hash_password("MyTestPass!99")
        assert "$" in h1 and "$" in h2
        salt1, dk1 = h1.split("$", 1)
        salt2, _ = h2.split("$", 1)
        # 16 random bytes hex-encoded = 32 hex chars; SHA-256 digest = 64 hex chars
        assert len(salt1) == 32
        assert len(dk1) == 64
        assert salt1 != salt2
        assert h1 != h2

    def test_hash_uses_pbkdf2_hmac_sha256_100000_iterations(self):
        h = auth_mod.hash_password("CheckIter#1")
        salt, expected_dk = h.split("$", 1)
        manual_dk = hashlib.pbkdf2_hmac("sha256", b"CheckIter#1", salt.encode("utf-8"), 100000).hex()
        assert hmac.compare_digest(manual_dk, expected_dk)

    @pytest.mark.parametrize("pw,hashed,expected", [
        ("MyTestPass!99", None, False),
        ("MyTestPass!99", "", False),
        ("MyTestPass!99", "no-dollar-separator", False),
    ])
    def test_verify_password_invalid_stored_hash(self, pw, hashed, expected):
        assert auth_mod.verify_password(pw, hashed) is expected

    def test_verify_password_correct_and_wrong(self):
        stored = auth_mod.hash_password("CorrectHorseBatteryStaple")
        assert auth_mod.verify_password("CorrectHorseBatteryStaple", stored) is True
        assert auth_mod.verify_password("WrongPassword", stored) is False


@pytest.mark.unit
class TestTokenGenerationAndVerification:
    def test_token_round_trip_and_payload_fields(self):
        before = int(time.time())
        tok = auth_mod.generate_auth_token(42, "alice@test.local", "candidate")
        after = int(time.time())

        assert tok.startswith("ats_")
        assert "." in tok
        payload = auth_mod.verify_auth_token(tok)
        assert payload is not None
        assert payload["uid"] == 42
        assert payload["email"] == "alice@test.local"
        assert payload["role"] == "candidate"
        assert isinstance(payload["rnd"], str) and len(payload["rnd"]) == 16
        # 7 days = 604800 seconds
        assert before + 604800 <= payload["exp"] <= after + 604800

    def test_tampered_payload_and_signature_rejected(self):
        tok = auth_mod.generate_auth_token(7, "alice@test.local", "candidate")
        body = tok[4:]
        b64, sig = body.split(".", 1)

        # Flip role inside payload without re-signing
        forged_payload = {"uid": 7, "email": "alice@test.local", "role": "recruiter", "exp": int(time.time()) + 3600}
        forged_b64 = base64.urlsafe_b64encode(json.dumps(forged_payload).encode()).decode().rstrip("=")
        assert auth_mod.verify_auth_token(f"ats_{forged_b64}.{sig}") is None

        # Flip last character of signature
        bad_sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
        assert auth_mod.verify_auth_token(f"ats_{b64}.{bad_sig}") is None

    @pytest.mark.parametrize("bad_token", [
        "",
        None,
        "Bearer abc.def",
        "ats_nodotseparator",
        "ats_invalid.sig",
    ])
    def test_malformed_tokens_return_none(self, bad_token):
        assert auth_mod.verify_auth_token(bad_token) is None

    def test_expired_token_returns_none(self):
        payload = {"uid": 1, "email": "alice@test.local", "role": "candidate", "exp": int(time.time()) - 10, "rnd": "00112233"}
        b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        sig = hmac.new(auth_mod.SECRET_KEY.encode(), b64.encode(), hashlib.sha256).hexdigest()
        assert auth_mod.verify_auth_token(f"ats_{b64}.{sig}") is None


@pytest.mark.unit
class TestAuthSecuritySpecs:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-036: hardcoded fallback signing secret active when AUTH_SECRET_KEY unset")
    def test_spec_no_hardcoded_fallback_secret(self):
        assert auth_mod.SECRET_KEY != "ats-super-secret-production-auth-key-2026"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-043: PBKDF2 uses 100,000 iterations instead of OWASP 600,000+")
    def test_spec_pbkdf2_meets_owasp_600000_iterations(self):
        h = auth_mod.hash_password("SpecPass!1")
        salt, expected_dk = h.split("$", 1)
        owasp_dk = hashlib.pbkdf2_hmac("sha256", b"SpecPass!1", salt.encode("utf-8"), 600000).hex()
        assert hmac.compare_digest(owasp_dk, expected_dk)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-044: token payload omits 'iat' claim")
    def test_spec_token_includes_iat_claim(self):
        tok = auth_mod.generate_auth_token(1, "alice@test.local", "candidate")
        payload = auth_mod.verify_auth_token(tok)
        assert payload is not None and "iat" in payload
