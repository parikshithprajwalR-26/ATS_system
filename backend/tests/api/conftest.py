"""
Shared fixtures for tests/api/ (Milestone 3.2+).

- block_network (autouse): blocks urllib.request.urlopen and socket.create_connection
  to any host other than the configured test Postgres DB and Qdrant hosts, unless a
  test is marked @pytest.mark.external.
- fake_embedding (autouse): patches generate_embedding on the REAL screening_service
  module (via importlib.import_module, avoiding singleton shadowing DEF-021) to return
  a deterministic 384-dim unit vector derived from SHA-256 of the text.
- Factory fixtures (make_user, make_job, make_resume, make_evaluation) insert rows
  directly into ats_test through db_session (rolled back after each test).
"""

import hashlib
import importlib
import socket
import urllib.parse
import urllib.request

import numpy as np
import pytest

from app.core.config import settings
from app.models.db_models import JobPosting, Resume, ScreeningEvaluation, User

auth_mod = importlib.import_module("app.services.auth_service")
screening_mod = importlib.import_module("app.services.screening_service")


def _deterministic_hash_embedding(text: str) -> list[float]:
    """
    Deterministic 384-dim unit vector derived from SHA-256 of UTF-8 text.

    Working:
      1. Take raw = (text or "").strip().encode("utf-8").
      2. Expand 384 signed floats by repeatedly hashing SHA-256(raw + counter_byte)
         (12 blocks * 32 bytes = 384 bytes), mapping each byte b in [0..255] to (b - 127.5).
      3. Divide by L2 norm (falling back to e_0 if norm == 0) so ||v||_2 == 1.0.
    """
    raw = (text or "").strip().encode("utf-8")
    buf = bytearray()
    counter = 0
    while len(buf) < 384:
        buf.extend(hashlib.sha256(raw + counter.to_bytes(2, "big")).digest())
        counter += 1
    arr = np.frombuffer(bytes(buf[:384]), dtype=np.uint8).astype(np.float64) - 127.5
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        arr[0] = 1.0
        norm = 1.0
    return (arr / norm).tolist()


def _resolve_allowed_hosts() -> set[str]:
    allowed: set[str] = set()
    for host in (settings.POSTGRES_SERVER, settings.QDRANT_HOST):
        if not host:
            continue
        allowed.add(host.lower())
        try:
            for info in socket.getaddrinfo(host, None):
                ip = info[4][0]
                if ip:
                    allowed.add(str(ip).lower())
        except OSError:
            pass
    return allowed


@pytest.fixture(autouse=True)
def block_network(request, monkeypatch):
    if request.node.get_closest_marker("external"):
        return

    allowed = _resolve_allowed_hosts()
    real_urlopen = urllib.request.urlopen
    real_create_conn = socket.create_connection

    def _check_host(host: str | None, context: str):
        h = (host or "").strip().lower()
        if h not in allowed:
            raise RuntimeError(f"Outbound network blocked in tests/api ({context}): host={h!r} not in {sorted(allowed)}")

    def guarded_urlopen(url, *args, **kwargs):
        raw_url = url.full_url if hasattr(url, "full_url") else str(url)
        parsed = urllib.parse.urlparse(raw_url)
        _check_host(parsed.hostname, f"urlopen {raw_url}")
        return real_urlopen(url, *args, **kwargs)

    def guarded_create_connection(address, *args, **kwargs):
        host = address[0] if isinstance(address, (tuple, list)) and address else str(address)
        _check_host(host, f"socket.create_connection {address!r}")
        return real_create_conn(address, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", guarded_urlopen)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)


@pytest.fixture(autouse=True)
def fake_embedding(monkeypatch):
    # Patch the real module attribute (screening_mod), NOT the singleton instance.
    monkeypatch.setattr(screening_mod.screening_service, "generate_embedding", _deterministic_hash_embedding)
    return _deterministic_hash_embedding


@pytest.fixture
def make_user(db_session):
    async def _make(
        *,
        name: str = "Test User",
        email: str = "user@test.local",
        password: str = "TestPass!123",
        role: str = "candidate",
    ) -> User:
        u = User(
            name=name,
            email=email.strip().lower(),
            password_hash=auth_mod.hash_password(password),
            role=role,
        )
        db_session.add(u)
        await db_session.flush()
        return u

    return _make


@pytest.fixture
def make_job(db_session):
    async def _make(
        *,
        title: str = "Backend Engineer",
        department: str = "Engineering",
        description: str = "Build FastAPI and PostgreSQL services.",
        required_skills: list[str] | None = None,
        optional_skills: list[str] | None = None,
        min_experience_years: float = 3.0,
    ) -> JobPosting:
        j = JobPosting(
            title=title,
            department=department,
            description=description,
            required_skills=["Python", "FastAPI"] if required_skills is None else required_skills,
            optional_skills=["Docker"] if optional_skills is None else optional_skills,
            min_experience_years=min_experience_years,
        )
        db_session.add(j)
        await db_session.flush()
        return j

    return _make


@pytest.fixture
def make_resume(db_session):
    async def _make(
        *,
        candidate_name: str = "Alice Test",
        email: str | None = "alice@test.local",
        phone: str | None = "555-0100",
        skills: list[str] | None = None,
        experience_years: float = 4.0,
        raw_text: str = "Alice Test\nPython FastAPI PostgreSQL developer with 4 years experience.",
        extracted_data: dict | None = None,
    ) -> Resume:
        r = Resume(
            candidate_name=candidate_name,
            email=email,
            phone=phone,
            skills=["Python", "FastAPI"] if skills is None else skills,
            experience_years=experience_years,
            raw_text=raw_text,
            extracted_data=extracted_data if extracted_data is not None else {
                "skills": ["Python", "FastAPI"] if skills is None else skills,
                "experience_years": experience_years,
                "education": {"degree_level": 3},
                "resume_quality_score": 80.0,
            },
        )
        db_session.add(r)
        await db_session.flush()
        return r

    return _make


@pytest.fixture
def make_evaluation(db_session):
    async def _make(
        *,
        resume: Resume,
        job: JobPosting,
        overall_score: float = 82.5,
        semantic_similarity: float = 80.0,
        skill_match_score: float = 90.0,
        experience_score: float = 75.0,
        matched_skills: list[str] | None = None,
        missing_skills: list[str] | None = None,
        explanation: str = "Matched core skills.",
    ) -> ScreeningEvaluation:
        ev = ScreeningEvaluation(
            resume_id=resume.id,
            job_id=job.id,
            candidate_name=resume.candidate_name,
            job_title=job.title,
            overall_score=overall_score,
            semantic_similarity=semantic_similarity,
            skill_match_score=skill_match_score,
            experience_score=experience_score,
            authenticity_score=100.0,
            integrity_risk_score=0.0,
            integrity_flags=[],
            matched_skills=["Python", "FastAPI"] if matched_skills is None else matched_skills,
            missing_skills=[] if missing_skills is None else missing_skills,
            is_duplicate=0,
            explanation=explanation,
        )
        db_session.add(ev)
        await db_session.flush()
        return ev

    return _make
