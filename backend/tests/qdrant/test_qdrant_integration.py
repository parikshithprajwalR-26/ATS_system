"""
Phase 6 Step B — Real Qdrant integration, failure-mode, deletion, and 5k perf tests.

Rules enforced:
- Tests only; NO application source changes.
- Uses ONLY 'resumes_test' and 'resumes_test_<case>' collections under the autouse guard.
- Real 'resumes' collection (73 points) is never written to and is verified unchanged.
- Hand-built vectors with hand-derived expected values stated in comments.
- No personal data; synthetic payloads only.
"""

import importlib
import logging
import math
import statistics
import time

import numpy as np
import pytest
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.http.models import Distance, FieldCondition, Filter, PointStruct, Range
from sqlalchemy import func, select, text

from app.models.db_models import JobPosting, Resume, ScreeningEvaluation

# Obtain REAL module objects via importlib (avoids DEF-021 singleton shadowing)
qdrant_mod = importlib.import_module("app.core.qdrant")
screening_mod = importlib.import_module("app.services.screening_service")
svc = screening_mod.screening_service

TEST_COL = "resumes_test"
UNUSED_HOST = "127.0.0.1"
UNUSED_PORT = 1  # Refused quickly with short timeout; never stops any container


def _clear_test_collection(client):
    assert qdrant_mod.COLLECTION_NAME == TEST_COL
    assert screening_mod.COLLECTION_NAME == TEST_COL
    offset = None
    ids = []
    while True:
        pts, offset = client.scroll(
            collection_name=TEST_COL, limit=500, offset=offset, with_payload=False, with_vectors=False
        )
        ids.extend(p.id for p in pts)
        if offset is None:
            break
    if ids:
        for i in range(0, len(ids), 500):
            client.delete(collection_name=TEST_COL, points_selector=ids[i : i + 500])


def _vec(x: float, y: float = 0.0) -> list[float]:
    return [x, y] + [0.0] * (qdrant_mod.VECTOR_SIZE - 2)


def _modern_payload(
    rid: int,
    name: str,
    skills: list[str] | None = None,
    exp: float = 3.0,
    edu: int = 3,
    quality: float = 80.0,
    text_body: str = "synthetic resume text",
) -> dict:
    return {
        "resume_id": rid,
        "candidate_name": name,
        "skills": skills if skills is not None else ["Python"],
        "experience_years": exp,
        "education_level": edu,
        "quality_score": quality,
        "resume_text": text_body[:600],
    }


def _eval_kwargs(resume_id: int, name: str = "Synthetic Cand"):
    return dict(
        resume_id=resume_id,
        job_id=9001,
        candidate_name=name,
        job_title="Synthetic Role",
        resume_text="Synthetic resume with Python and FastAPI.",
        extracted_skills=["Python", "FastAPI"],
        experience_candidate=4.0,
        sections={},
        job_description="Hiring Python FastAPI engineer.",
        required_skills=["Python", "FastAPI"],
        optional_skills=[],
        min_experience_job=4.0,
        education_data={"degree_level": 3},
        projects_data=[],
    )


# ─────────────────────────────────────────────────────────────────────────────
# (a) Collection creation, idempotency, schema mismatch, unreachable (DEF-079)
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantCollectionCreation:
    def test_init_creates_fresh_384_cosine_and_is_idempotent(
        self, extra_qdrant_collection, monkeypatch
    ):
        col = extra_qdrant_collection["track"]("create_fresh")
        monkeypatch.setattr(qdrant_mod, "COLLECTION_NAME", col)

        qdrant_mod.init_qdrant_collection()
        client = extra_qdrant_collection["client"]
        info = client.get_collection(col)
        assert info.config.params.vectors.size == 384
        assert info.config.params.vectors.distance == Distance.COSINE

        # Insert 1 point, then call init again -> must remain idempotent and keep point
        client.upsert(
            collection_name=col,
            points=[PointStruct(id=1, vector=_vec(1.0, 0.0), payload={"k": "v"})],
        )
        qdrant_mod.init_qdrant_collection()
        info2 = client.get_collection(col)
        assert info2.config.params.vectors.size == 384
        assert info2.config.params.vectors.distance == Distance.COSINE
        assert info2.points_count == 1

    def test_init_existing_dim128_undetected_and_upsert_384_fails_char_def_079(
        self, extra_qdrant_collection, monkeypatch
    ):
        col = extra_qdrant_collection["create"]("dim128", size=128, distance=Distance.COSINE)
        monkeypatch.setattr(qdrant_mod, "COLLECTION_NAME", col)

        # Characterization: init does NOT raise or recreate on size mismatch
        qdrant_mod.init_qdrant_collection()
        info = extra_qdrant_collection["client"].get_collection(col)
        assert info.config.params.vectors.size == 128

        # Upserting a 384-dim vector into the 128-dim collection raises UnexpectedResponse (400)
        with pytest.raises(UnexpectedResponse) as exc_info:
            extra_qdrant_collection["client"].upsert(
                collection_name=col,
                points=[PointStruct(id=1, vector=_vec(1.0, 0.0), payload={})],
            )
        assert "expected dim: 128, got 384" in str(exc_info.value)

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-079: init_qdrant_collection does not validate existing vector size/distance",
    )
    def test_spec_init_rejects_mismatched_dim128_collection_def_079(
        self, extra_qdrant_collection, monkeypatch
    ):
        col = extra_qdrant_collection["create"]("dim128_spec", size=128, distance=Distance.COSINE)
        monkeypatch.setattr(qdrant_mod, "COLLECTION_NAME", col)
        raised = False
        try:
            qdrant_mod.init_qdrant_collection()
        except Exception:
            raised = True
        assert raised, "Expected init_qdrant_collection to detect/fail on dim 128 != 384"

    def test_init_unreachable_only_logs_warning_char_def_079(self, monkeypatch, caplog):
        dead_client = QdrantClient(host=UNUSED_HOST, port=UNUSED_PORT, timeout=1.0)
        monkeypatch.setattr(qdrant_mod, "get_qdrant_client", lambda: dead_client)
        monkeypatch.setattr(qdrant_mod, "COLLECTION_NAME", "resumes_test_unreachable_init")

        with caplog.at_level(logging.WARNING, logger="app.core.qdrant"):
            qdrant_mod.init_qdrant_collection()  # Must not raise in current code

        warnings = [r.message for r in caplog.records if r.levelno >= logging.WARNING]
        assert any("Qdrant collection initialization warning" in m for m in warnings)

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-079: init_qdrant_collection swallows unreachable Qdrant instead of failing startup",
    )
    def test_spec_init_unreachable_raises_error_def_079(self, monkeypatch):
        dead_client = QdrantClient(host=UNUSED_HOST, port=UNUSED_PORT, timeout=1.0)
        monkeypatch.setattr(qdrant_mod, "get_qdrant_client", lambda: dead_client)
        monkeypatch.setattr(qdrant_mod, "COLLECTION_NAME", "resumes_test_unreachable_spec")
        raised = False
        try:
            qdrant_mod.init_qdrant_collection()
        except Exception:
            raised = True
        assert raised, "Expected init_qdrant_collection to raise when Qdrant is unreachable"


# ─────────────────────────────────────────────────────────────────────────────
# (b) Vector validation: dimensions, NaN, inf, all-zero, non-normalized
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantVectors:
    @pytest.mark.parametrize("bad_dim", [383, 385])
    def test_wrong_dimensions_rejected(self, isolate_qdrant_collection, bad_dim):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        bad_vec = [1.0] + [0.0] * (bad_dim - 1)
        with pytest.raises(UnexpectedResponse) as exc_info:
            qc.upsert(
                collection_name=TEST_COL,
                points=[PointStruct(id=bad_dim, vector=bad_vec, payload={})],
            )
        assert f"expected dim: 384, got {bad_dim}" in str(exc_info.value)

    @pytest.mark.parametrize("bad_val", [float("nan"), float("inf")])
    def test_nan_and_inf_vectors_rejected_by_qdrant_json_parser(self, isolate_qdrant_collection, bad_val):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        vec = [bad_val] + [0.0] * (qdrant_mod.VECTOR_SIZE - 1)
        with pytest.raises(UnexpectedResponse) as exc_info:
            qc.upsert(
                collection_name=TEST_COL,
                points=[PointStruct(id=10, vector=vec, payload={})],
            )
        assert "Format error in JSON body" in str(exc_info.value)

    def test_all_zero_vector_accepted_and_scores_zero(self, isolate_qdrant_collection):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[PointStruct(id=11, vector=[0.0] * qdrant_mod.VECTOR_SIZE, payload={})],
        )
        hits = qdrant_mod.qdrant_search(qc, TEST_COL, _vec(1.0, 0.0), limit=1)
        assert len(hits) == 1
        assert hits[0].id == 11
        assert hits[0].score == 0.0

    def test_non_normalized_3_4_vector_scores_0_6(self, isolate_qdrant_collection):
        # Hand-derived cosine similarity:
        #   v = [3, 4, 0, ...], q = [1, 0, 0, ...]
        #   dot(v, q) = 3*1 + 4*0 = 3.0
        #   ||v|| = sqrt(3^2 + 4^2) = sqrt(25) = 5.0
        #   ||q|| = sqrt(1^2) = 1.0
        #   cos(v, q) = 3.0 / (5.0 * 1.0) = 0.6
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[PointStruct(id=12, vector=_vec(3.0, 4.0), payload={})],
        )
        hits = qdrant_mod.qdrant_search(qc, TEST_COL, _vec(1.0, 0.0), limit=1)
        assert len(hits) == 1
        assert hits[0].score == pytest.approx(0.6, abs=1e-6)


# ─────────────────────────────────────────────────────────────────────────────
# (c) Scores, DEF-020 empirical boundary, and real evaluate_candidate dup path
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantScoresAndDuplicates:
    def test_exact_cosines_1_0_0_6_0_0_minus_0_8(self, isolate_qdrant_collection):
        # Hand-derived cosines vs query q = [1.0, 0.0, 0...]:
        #   id=1: [1.0, 0.0]  -> dot=1.0,  norm=1.0 -> cos=1.0
        #   id=2: [0.6, 0.8]  -> dot=0.6,  norm=1.0 -> cos=0.6
        #   id=3: [0.0, 1.0]  -> dot=0.0,  norm=1.0 -> cos=0.0
        #   id=4: [-0.8, 0.6] -> dot=-0.8, norm=1.0 -> cos=-0.8
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[
                PointStruct(id=1, vector=_vec(1.0, 0.0), payload={}),
                PointStruct(id=2, vector=_vec(0.6, 0.8), payload={}),
                PointStruct(id=3, vector=_vec(0.0, 1.0), payload={}),
                PointStruct(id=4, vector=_vec(-0.8, 0.6), payload={}),
            ],
        )
        hits = qdrant_mod.qdrant_search(qc, TEST_COL, _vec(1.0, 0.0), limit=4)
        scores = {h.id: h.score for h in hits}
        assert scores[1] == pytest.approx(1.0, abs=1e-6)
        assert scores[2] == pytest.approx(0.6, abs=1e-6)
        assert scores[3] == pytest.approx(0.0, abs=1e-6)
        assert scores[4] == pytest.approx(-0.8, abs=1e-6)

    def test_nominal_0_92_float32_boundary_def_020(self, isolate_qdrant_collection):
        # Empirical check of DEF-020 on real Qdrant v1.8.0 (float32 storage):
        #   v_92 = [0.92, sqrt(1 - 0.92^2), 0...] vs [1.0, 0.0, 0...]
        #   Recorded result: hit.score == 0.92, (hit.score > 0.92) == False
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        v90 = _vec(0.90, math.sqrt(1.0 - 0.90 ** 2))
        v92 = _vec(0.92, math.sqrt(1.0 - 0.92 ** 2))
        v95 = _vec(0.95, math.sqrt(1.0 - 0.95 ** 2))
        qc.upsert(
            collection_name=TEST_COL,
            points=[
                PointStruct(id=90, vector=v90, payload={}),
                PointStruct(id=92, vector=v92, payload={}),
                PointStruct(id=95, vector=v95, payload={}),
            ],
        )
        hits = {h.id: h.score for h in qdrant_mod.qdrant_search(qc, TEST_COL, _vec(1.0, 0.0), limit=5)}
        print(f"DEF-020 empirical: s90={hits[90]!r} s92={hits[92]!r} (gt_0.92={hits[92] > 0.92}) s95={hits[95]!r}")
        assert hits[90] < 0.92
        assert hits[95] > 0.92
        assert hits[92] == pytest.approx(0.92, abs=1e-6)
        assert (hits[92] > 0.92) is False

    def test_evaluate_candidate_real_duplicate_0_95_and_self_match_exclusion(
        self, isolate_qdrant_collection, monkeypatch
    ):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        # Seed existing candidate id=501 with vector [1.0, 0.0, ...]
        qc.upsert(
            collection_name=TEST_COL,
            points=[PointStruct(id=501, vector=_vec(1.0, 0.0), payload=_modern_payload(501, "Existing"))],
        )
        # Vector at exact cosine 0.95 vs [1, 0]: [0.95, sqrt(1 - 0.95^2), 0...]
        v95 = _vec(0.95, math.sqrt(1.0 - 0.95 ** 2))
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: v95)
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _vec(1.0, 0.0))

        dup_res = svc.evaluate_candidate(**_eval_kwargs(502, "NearDup"))
        assert dup_res["is_duplicate"] == 1
        assert qc.count(TEST_COL).count == 2

        # Screen resume_id=501 twice with identical vector -> count stays 1, self-match excluded
        _clear_test_collection(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        r1 = svc.evaluate_candidate(**_eval_kwargs(501, "Self1"))
        r2 = svc.evaluate_candidate(**_eval_kwargs(501, "Self2"))
        assert r1["is_duplicate"] == 0
        assert r2["is_duplicate"] == 0
        assert qc.count(TEST_COL).count == 1

        # Verify clearly-below (0.90) is NOT duplicate
        v90 = _vec(0.90, math.sqrt(1.0 - 0.90 ** 2))
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: v90)
        non_dup = svc.evaluate_candidate(**_eval_kwargs(503, "NonDup"))
        assert non_dup["is_duplicate"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# (d) Point IDs: last write wins & distinct IDs do not collide
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantPointIds:
    def test_upsert_same_id_overwrites_last_write_wins(self, isolate_qdrant_collection):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[PointStruct(id=777, vector=_vec(1.0, 0.0), payload=_modern_payload(777, "First"))],
        )
        qc.upsert(
            collection_name=TEST_COL,
            points=[PointStruct(id=777, vector=_vec(0.0, 1.0), payload=_modern_payload(777, "Second"))],
        )
        assert qc.count(TEST_COL).count == 1
        pts = qc.retrieve(collection_name=TEST_COL, ids=[777], with_payload=True)
        assert len(pts) == 1
        assert pts[0].payload["candidate_name"] == "Second"

    def test_different_ids_do_not_collide(self, isolate_qdrant_collection):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[
                PointStruct(id=801, vector=_vec(1.0, 0.0), payload=_modern_payload(801, "Alpha")),
                PointStruct(id=802, vector=_vec(1.0, 0.0), payload=_modern_payload(802, "Beta")),
            ],
        )
        assert qc.count(TEST_COL).count == 2
        pts = {p.id: p.payload["candidate_name"] for p in qc.retrieve(collection_name=TEST_COL, ids=[801, 802], with_payload=True)}
        assert pts == {801: "Alpha", 802: "Beta"}


# ─────────────────────────────────────────────────────────────────────────────
# (e) Metadata filters, legacy 4-key payload (DEF-073), missing key, empty
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantFilters:
    def _seed_filter_points(self, qc):
        _clear_test_collection(qc)
        qc.upsert(
            collection_name=TEST_COL,
            points=[
                PointStruct(id=1, vector=_vec(1.0, 0.0), payload=_modern_payload(1, "JuniorLowQ", exp=1.0, quality=50.0)),
                PointStruct(id=2, vector=_vec(1.0, 0.0), payload=_modern_payload(2, "SeniorLowQ", exp=6.0, quality=55.0)),
                PointStruct(id=3, vector=_vec(1.0, 0.0), payload=_modern_payload(3, "JuniorHighQ", exp=2.0, quality=90.0)),
                PointStruct(id=4, vector=_vec(1.0, 0.0), payload=_modern_payload(4, "SeniorHighQ", exp=7.0, quality=92.0)),
                # Legacy 4-key payload (missing resume_id, education_level, quality_score)
                PointStruct(
                    id=5,
                    vector=_vec(1.0, 0.0),
                    payload={"candidate_name": "Legacy4", "experience_years": 8.0, "resume_text": "legacy", "skills": ["Python"]},
                ),
            ],
        )

    def test_experience_quality_combined_missing_key_and_empty(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        self._seed_filter_points(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _vec(1.0, 0.0))

        exp_hits = svc.search_candidates_hybrid("python", min_experience=5.0, limit=10)
        assert {r["candidate_name"] for r in exp_hits} == {"SeniorLowQ", "SeniorHighQ", "Legacy4"}

        qual_hits = svc.search_candidates_hybrid("python", min_quality_score=80.0, limit=10)
        assert {r["candidate_name"] for r in qual_hits} == {"JuniorHighQ", "SeniorHighQ"}

        combo_hits = svc.search_candidates_hybrid("python", min_experience=5.0, min_quality_score=80.0, limit=10)
        assert [r["candidate_name"] for r in combo_hits] == ["SeniorHighQ"]

        # Filter on missing key returns []
        missing_key_hits = qdrant_mod.qdrant_search(
            qc, TEST_COL, _vec(1.0, 0.0), limit=10,
            query_filter=Filter(must=[FieldCondition(key="nonexistent_field", range=Range(gte=1.0))]),
        )
        assert missing_key_hits == []

        # Impossible filter returns []
        assert svc.search_candidates_hybrid("python", min_experience=99.0, limit=10) == []

    def test_legacy_4key_excluded_when_min_quality_gt_0_char_def_073(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        self._seed_filter_points(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _vec(1.0, 0.0))
        res = svc.search_candidates_hybrid("python", min_quality_score=1.0, limit=10)
        assert "Legacy4" not in {r["candidate_name"] for r in res}

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-073: min_quality_score range filter silently excludes legacy 4-key payload points on real Qdrant",
    )
    def test_spec_legacy_4key_retained_with_min_quality_filter_def_073(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        self._seed_filter_points(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _vec(1.0, 0.0))
        res = svc.search_candidates_hybrid("python", min_quality_score=1.0, limit=10)
        assert "Legacy4" in {r["candidate_name"] for r in res}


# ─────────────────────────────────────────────────────────────────────────────
# (f) Failure modes: nonexistent collection & unreachable host (DEF-072 / DEF-080)
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantFailureModes:
    def test_nonexistent_collection_swallowed_char_def_072_080(self, monkeypatch):
        missing = "resumes_test_does_not_exist"
        monkeypatch.setattr(screening_mod, "COLLECTION_NAME", missing)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _vec(1.0, 0.0))

        assert svc.search_candidates_hybrid("python") == []
        ev = svc.evaluate_candidate(**_eval_kwargs(601, "MissingCol"))
        assert ev["is_duplicate"] == 0

    def test_unreachable_host_swallowed_char_def_072_080(self, monkeypatch):
        dead_client = QdrantClient(host=UNUSED_HOST, port=UNUSED_PORT, timeout=1.0)
        monkeypatch.setattr(screening_mod, "get_qdrant_client", lambda: dead_client)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _vec(1.0, 0.0))

        assert svc.search_candidates_hybrid("python") == []
        ev = svc.evaluate_candidate(**_eval_kwargs(602, "DeadHost"))
        assert ev["is_duplicate"] == 0

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-072: search_candidates_hybrid swallows Qdrant failures and returns []",
    )
    def test_spec_search_unreachable_raises_def_072(self, monkeypatch):
        dead_client = QdrantClient(host=UNUSED_HOST, port=UNUSED_PORT, timeout=1.0)
        monkeypatch.setattr(screening_mod, "get_qdrant_client", lambda: dead_client)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        raised = False
        try:
            svc.search_candidates_hybrid("python")
        except Exception:
            raised = True
        assert raised, "Expected search_candidates_hybrid to surface Qdrant connection failure"

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-080: evaluate_candidate swallows Qdrant upsert/search failures silently",
    )
    def test_spec_evaluate_unreachable_raises_def_080(self, monkeypatch):
        dead_client = QdrantClient(host=UNUSED_HOST, port=UNUSED_PORT, timeout=1.0)
        monkeypatch.setattr(screening_mod, "get_qdrant_client", lambda: dead_client)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _vec(1.0, 0.0))
        raised = False
        try:
            svc.evaluate_candidate(**_eval_kwargs(603, "DeadHostSpec"))
        except Exception:
            raised = True
        assert raised, "Expected evaluate_candidate to surface Qdrant connection failure"


# ─────────────────────────────────────────────────────────────────────────────
# (g) Deletion: orphan vectors remain after DB resume delete / screenings clear (DEF-078)
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.integration
class TestQdrantDeletionGap:
    async def _create_and_screen(self, client, db_session, qc, monkeypatch, name: str, recruiter_headers: dict):
        _clear_test_collection(qc)
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _vec(1.0, 0.0))

        r = Resume(candidate_name=name, skills=["Python"], experience_years=4.0, raw_text="cv")
        j = JobPosting(title="DelTestJob", description="jd", required_skills=["Python"], min_experience_years=4.0)
        db_session.add_all([r, j])
        await db_session.flush()
        resp = await client.post("/api/v1/screen", data={"resume_id": r.id, "job_id": j.id}, headers=recruiter_headers)
        assert resp.status_code == 200
        assert len(qc.retrieve(collection_name=TEST_COL, ids=[r.id])) == 1
        return r.id

    async def test_delete_resume_leaves_orphan_vector_char_def_078(
        self, client, db_session, isolate_qdrant_collection, monkeypatch, recruiter_headers
    ):
        qc = isolate_qdrant_collection
        rid = await self._create_and_screen(client, db_session, qc, monkeypatch, "OrphanResume", recruiter_headers)
        await db_session.execute(text("DELETE FROM resumes WHERE id = :rid"), {"rid": rid})
        await db_session.flush()
        # Characterization: vector in resumes_test is STILL present
        assert len(qc.retrieve(collection_name=TEST_COL, ids=[rid])) == 1

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-078: deleting a Resume does not delete its vector from Qdrant",
    )
    async def test_spec_delete_resume_removes_vector_def_078(
        self, client, db_session, isolate_qdrant_collection, monkeypatch, recruiter_headers
    ):
        qc = isolate_qdrant_collection
        rid = await self._create_and_screen(client, db_session, qc, monkeypatch, "OrphanResumeSpec", recruiter_headers)
        await db_session.execute(text("DELETE FROM resumes WHERE id = :rid"), {"rid": rid})
        await db_session.flush()
        assert qc.retrieve(collection_name=TEST_COL, ids=[rid]) == []

    async def test_screenings_clear_leaves_vector_char_def_078(
        self, client, db_session, isolate_qdrant_collection, monkeypatch, recruiter_headers
    ):
        qc = isolate_qdrant_collection
        rid = await self._create_and_screen(client, db_session, qc, monkeypatch, "ClearedEval", recruiter_headers)
        resp = await client.delete("/api/v1/screenings/clear", headers=recruiter_headers)
        assert resp.status_code == 200
        eval_cnt = (await db_session.execute(select(func.count(ScreeningEvaluation.id)))).scalar_one()
        assert eval_cnt == 0
        # Characterization: vector in resumes_test is STILL present
        assert len(qc.retrieve(collection_name=TEST_COL, ids=[rid])) == 1

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="DEF-078: screenings/clear deletes DB rows without removing vectors from Qdrant",
    )
    async def test_spec_screenings_clear_removes_vectors_def_078(
        self, client, db_session, isolate_qdrant_collection, monkeypatch, recruiter_headers
    ):
        qc = isolate_qdrant_collection
        rid = await self._create_and_screen(client, db_session, qc, monkeypatch, "ClearedEvalSpec", recruiter_headers)
        resp = await client.delete("/api/v1/screenings/clear", headers=recruiter_headers)
        assert resp.status_code == 200
        assert qc.retrieve(collection_name=TEST_COL, ids=[rid]) == []


# ─────────────────────────────────────────────────────────────────────────────
# (h) @pytest.mark.slow: 5,000 random unit vectors perf & numpy top-10 parity
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.slow
@pytest.mark.integration
def test_qdrant_5k_perf_and_brute_force_top10_parity(isolate_qdrant_collection):
    qc = isolate_qdrant_collection
    _clear_test_collection(qc)
    try:
        rng = np.random.default_rng(42)
        n = 5000
        dim = qdrant_mod.VECTOR_SIZE
        raw = rng.standard_normal((n, dim)).astype(np.float32)
        vecs = raw / np.linalg.norm(raw, axis=1, keepdims=True)

        # Upsert 5,000 points in batches of 250 with 7-key payload
        t_up0 = time.perf_counter()
        batch_size = 250
        for start in range(0, n, batch_size):
            end = min(start + batch_size, n)
            pts = [
                PointStruct(
                    id=idx + 1,
                    vector=vecs[idx].tolist(),
                    payload=_modern_payload(
                        rid=idx + 1,
                        name=f"Cand{idx + 1}",
                        skills=["Python", "SQL"] if (idx % 2 == 0) else ["Java"],
                        exp=float((idx % 10) + 1),
                        edu=(idx % 5) + 1,
                        quality=float(50 + (idx % 50)),
                        text_body=f"synthetic resume {idx + 1}",
                    ),
                )
                for idx in range(start, end)
            ]
            qc.upsert(collection_name=TEST_COL, points=pts)
        upsert_elapsed = time.perf_counter() - t_up0
        throughput = n / upsert_elapsed
        assert qc.count(TEST_COL).count == n

        # 200 search queries: report median and p95 latency (no thresholds)
        q_raw = rng.standard_normal((200, dim)).astype(np.float32)
        queries = q_raw / np.linalg.norm(q_raw, axis=1, keepdims=True)
        lat_ms = []
        for i in range(200):
            t0 = time.perf_counter()
            hits = qdrant_mod.qdrant_search(qc, TEST_COL, queries[i].tolist(), limit=10)
            lat_ms.append((time.perf_counter() - t0) * 1000.0)
            assert len(hits) == 10
        lat_sorted = sorted(lat_ms)
        median_ms = statistics.median(lat_sorted)
        p95_ms = lat_sorted[int(0.95 * (len(lat_sorted) - 1))]

        # Single filtered query latency
        filt = Filter(
            must=[
                FieldCondition(key="experience_years", range=Range(gte=5.0)),
                FieldCondition(key="quality_score", range=Range(gte=70.0)),
            ]
        )
        t_f0 = time.perf_counter()
        filt_hits = qdrant_mod.qdrant_search(qc, TEST_COL, queries[0].tolist(), limit=10, query_filter=filt)
        filt_ms = (time.perf_counter() - t_f0) * 1000.0
        assert len(filt_hits) == 10

        # Exact brute-force numpy top-10 parity for 20 queries
        mismatches = 0
        for i in range(20):
            q = queries[i]
            sims = vecs @ q
            np_top10 = (np.argsort(-sims)[:10] + 1).tolist()
            qd_hits = qdrant_mod.qdrant_search(qc, TEST_COL, q.tolist(), limit=10)
            qd_top10 = [int(h.id) for h in qd_hits]
            if np_top10 != qd_top10:
                mismatches += 1
        print(
            f"\n[Qdrant 5k perf] upsert_total_s={upsert_elapsed:.3f} "
            f"upsert_pts_per_s={throughput:.1f} "
            f"search_median_ms={median_ms:.2f} search_p95_ms={p95_ms:.2f} "
            f"filtered_ms={filt_ms:.2f} top10_exact_matches={20 - mismatches}/20"
        )
        assert mismatches == 0, f"Expected 20/20 exact brute-force top-10 matches, got {20 - mismatches}/20"
    finally:
        _clear_test_collection(qc)
