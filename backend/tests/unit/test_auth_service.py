"""
Phase 3 - Unit tests for backend/app/services/auth_service.py.

Pure unit tests (@pytest.mark.unit): no DB, no Qdrant, no network, no model, no sleep.
"""

import base64
import hashlib
import hmac
import importlib
import json
import time

import pytest

auth_mod = importlib.import_module("app.services.auth_service")


def _sign_payload(payload: dict, secret: str) -> str:
    b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"ats_{b64}.{sig}"


@pytest.mark.unit
class TestPasswordHashing:
    def test_hash_password_format_and_salt_uniqueness(self):
        hashes = [auth_mod.hash_password("MyTestPass!99") for _ in range(20)]
        salts = [h.split("$", 1)[0] for h in hashes]
        dks = [h.split("$", 1)[1] for h in hashes]
        # 16 random bytes hex-encoded = 32 hex chars; SHA-256 digest = 64 hex chars
        assert all(len(s) == 32 for s in salts)
        assert all(len(d) == 64 for d in dks)
        assert len(set(salts)) == 20
        assert len(set(hashes)) == 20

    def test_hash_uses_pbkdf2_hmac_sha256_100000_iterations(self):
        h = auth_mod.hash_password("CheckIter#1")
        salt, expected_dk = h.split("$", 1)
        manual_dk = hashlib.pbkdf2_hmac("sha256", b"CheckIter#1", salt.encode("utf-8"), 100000).hex()
        assert hmac.compare_digest(manual_dk, expected_dk)

    @pytest.mark.parametrize("pw,hashed,expected", [
        ("MyTestPass!99", None, False),
        ("MyTestPass!99", "", False),
        ("MyTestPass!99", "no-dollar-separator", False),
        ("MyTestPass!99", "$deadbeef", False),
        ("MyTestPass!99", "saltonly$", False),
        ("MyTestPass!99", "abc$not-valid-hex", False),
    ])
    def test_verify_password_invalid_and_malformed_stored_hash(self, pw, hashed, expected):
        assert auth_mod.verify_password(pw, hashed) is expected

    def test_verify_password_correct_and_wrong(self):
        stored = auth_mod.hash_password("CorrectHorseBatteryStaple")
        assert auth_mod.verify_password("CorrectHorseBatteryStaple", stored) is True
        assert auth_mod.verify_password("WrongPassword", stored) is False

    def test_very_long_and_unicode_passwords(self):
        long_pw = "A" * 2000 + "!"
        stored_long = auth_mod.hash_password(long_pw)
        assert auth_mod.verify_password(long_pw, stored_long) is True
        assert auth_mod.verify_password(long_pw[:-1], stored_long) is False

        uni_pw = "pässwörd-🚀-日本語-ключ"
        stored_uni = auth_mod.hash_password(uni_pw)
        assert auth_mod.verify_password(uni_pw, stored_uni) is True
        assert auth_mod.verify_password("passwörd-🚀-日本語-ключ", stored_uni) is False


@pytest.mark.unit
class TestTokenGenerationAndVerification:
    def test_token_round_trip_and_payload_fields(self, monkeypatch):
        fixed_now = 1700000000
        monkeypatch.setattr(auth_mod.time, "time", lambda: fixed_now)

        tok = auth_mod.generate_auth_token(42, "alice@test.local", "candidate")
        assert tok.startswith("ats_") and "." in tok
        payload = auth_mod.verify_auth_token(tok)
        assert payload is not None
        assert payload["uid"] == 42
        assert payload["email"] == "alice@test.local"
        assert payload["role"] == "candidate"
        assert isinstance(payload["rnd"], str) and len(payload["rnd"]) == 16
        # 7 days = 86400 * 7 = 604800 seconds
        assert payload["exp"] == fixed_now + 604800

    def test_tampered_payload_signature_and_wrong_secret_rejected(self):
        tok = auth_mod.generate_auth_token(7, "alice@test.local", "candidate")
        b64, sig = tok[4:].split(".", 1)

        forged_payload = {"uid": 7, "email": "alice@test.local", "role": "recruiter", "exp": int(time.time()) + 3600}
        forged_b64 = base64.urlsafe_b64encode(json.dumps(forged_payload).encode()).decode().rstrip("=")
        assert auth_mod.verify_auth_token(f"ats_{forged_b64}.{sig}") is None

        bad_sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
        assert auth_mod.verify_auth_token(f"ats_{b64}.{bad_sig}") is None

        # Truncated token
        assert auth_mod.verify_auth_token(tok[:-5]) is None

        # Signed with wrong secret
        wrong_secret_tok = _sign_payload({"uid": 7, "email": "alice@test.local", "role": "candidate", "exp": int(time.time()) + 3600}, "wrong-secret")
        assert auth_mod.verify_auth_token(wrong_secret_tok) is None

    @pytest.mark.parametrize("bad_token", [
        "",
        None,
        "Bearer abc.def",
        "jwt_abc.def",
        "ats_nodotseparator",
        "ats_!!!notbase64!!!.sig",
        "ats_a.b.c",
    ])
    def test_malformed_and_wrong_prefix_tokens_return_none(self, bad_token):
        assert auth_mod.verify_auth_token(bad_token) is None

    def test_bad_base64_with_valid_signature_returns_none(self):
        bad_b64 = "%%%not-base64%%%"
        sig = hmac.new(auth_mod.SECRET_KEY.encode(), bad_b64.encode(), hashlib.sha256).hexdigest()
        assert auth_mod.verify_auth_token(f"ats_{bad_b64}.{sig}") is None

    def test_exp_boundaries_using_patched_time(self, monkeypatch):
        fixed_now = 1700000000
        monkeypatch.setattr(auth_mod.time, "time", lambda: fixed_now)

        # Generate at fixed_now -> exp = fixed_now + 604800
        tok = auth_mod.generate_auth_token(1, "alice@test.local", "candidate")
        exp_val = fixed_now + 604800

        # exp == now: auth_service.py:62 uses strict `<`, so STILL VALID at exact boundary
        monkeypatch.setattr(auth_mod.time, "time", lambda: exp_val)
        assert auth_mod.verify_auth_token(tok) is not None

        # now == exp + 1: expired -> None
        monkeypatch.setattr(auth_mod.time, "time", lambda: exp_val + 1)
        assert auth_mod.verify_auth_token(tok) is None

        # Missing exp claim -> payload.get("exp", 0) == 0 < now -> None
        no_exp_tok = _sign_payload({"uid": 1, "email": "alice@test.local", "role": "candidate"}, auth_mod.SECRET_KEY)
        assert auth_mod.verify_auth_token(no_exp_tok) is None


def _extract_auth_fallback_default() -> str:
    """Parse auth_service.py source at runtime to read os.getenv('AUTH_SECRET_KEY', <default>) without hardcoding it."""
    import inspect
    import re
    src = inspect.getsource(auth_mod)
    m = re.search(r'os\.getenv\(\s*["\']AUTH_SECRET_KEY["\']\s*,\s*["\']([^"\']+)["\']\s*\)', src)
    assert m is not None, "Could not locate os.getenv('AUTH_SECRET_KEY', <default>) in auth_service.py"
    return m.group(1)


@pytest.mark.unit
class TestAuthSecuritySpecs:
    def test_spec_no_hardcoded_fallback_secret(self):
        """DEF-036 FIXED: no hardcoded AUTH_SECRET_KEY fallback, and startup fails when unset."""
        import inspect, os, re, subprocess, sys
        src = inspect.getsource(auth_mod)
        assert not re.search(r'os\.getenv\(\s*["\']AUTH_SECRET_KEY["\']\s*,\s*["\'][^"\']+["\']', src), (
            "Non-empty hardcoded fallback found for AUTH_SECRET_KEY in auth_service.py"
        )
        env = os.environ.copy()
        env.pop("AUTH_SECRET_KEY", None)
        proc = subprocess.run(
            [sys.executable, "-c", "import app.services.auth_service"],
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        assert "AUTH_SECRET_KEY" in (proc.stdout + proc.stderr)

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
