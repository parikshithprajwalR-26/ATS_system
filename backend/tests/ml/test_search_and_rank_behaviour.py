"""
Phase 5.1 - Search, ranking, what-if persistence, and comparative benchmark behaviour tests.

- Uses resumes_test Qdrant collection under the autouse isolation guard (real "resumes" untouched).
- Patches generate_embedding / generate_jd_weighted_embedding on the REAL screening_service
  module from sys.modules (avoids DEF-021 singleton shadowing).
- Hand-derived expected values stated in comments BEFORE assertions.
"""

import importlib
import json
import sys
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from qdrant_client.http.models import PointStruct
from sqlalchemy import func, select

from app.models.db_models import JobPosting, Resume, ScreeningEvaluation

qdrant_mod = importlib.import_module("app.core.qdrant")
screening_mod = sys.modules["app.services.screening_service"]
svc = screening_mod.screening_service

TEST_COL = "resumes_test"


def _unit_vec(x: float, y: float) -> list[float]:
    return [x, y] + [0.0] * 382


def _clear_test_collection(client):
    assert qdrant_mod.COLLECTION_NAME == TEST_COL
    assert screening_mod.COLLECTION_NAME == TEST_COL
    # Delete any points left in resumes_test from prior tests (never touches "resumes")
    pts, _ = client.scroll(collection_name=TEST_COL, limit=200, with_payload=False, with_vectors=False)
    ids = [p.id for p in pts]
    if ids:
        client.delete(collection_name=TEST_COL, points_selector=ids)


@pytest.mark.integration
class TestSearchCandidatesHybridBehaviour:
    def test_score_math_descending_order_and_limit_respected(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)

        # Query vector = [1, 0, ...]
        # Point 1: [0.6, 0.8, ...] -> dot = 0.6 -> score = round(0.6 * 100.0, 1) = 60.0
        # Point 2: [0.8, 0.6, ...] -> dot = 0.8 -> score = round(0.8 * 100.0, 1) = 80.0
        # Point 3: [1.0, 0.0, ...] -> dot = 1.0 -> score = round(1.0 * 100.0, 1) = 100.0
        qc.upsert(
            collection_name=TEST_COL,
            points=[
                PointStruct(id=1, vector=_unit_vec(0.6, 0.8), payload={"resume_id": 1, "candidate_name": "P1", "skills": ["Python"], "experience_years": 2.0, "quality_score": 80.0, "resume_text": "p1"}),
                PointStruct(id=2, vector=_unit_vec(0.8, 0.6), payload={"resume_id": 2, "candidate_name": "P2", "skills": ["Python"], "experience_years": 4.0, "quality_score": 80.0, "resume_text": "p2"}),
                PointStruct(id=3, vector=_unit_vec(1.0, 0.0), payload={"resume_id": 3, "candidate_name": "P3", "skills": ["Python"], "experience_years": 5.0, "quality_score": 80.0, "resume_text": "p3"}),
            ],
        )
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))

        res_all = svc.search_candidates_hybrid("python", limit=10)
        assert [r["candidate_name"] for r in res_all] == ["P3", "P2", "P1"]
        assert [r["score"] for r in res_all] == [100.0, 80.0, 60.0]

        res_lim = svc.search_candidates_hybrid("python", limit=2)
        assert len(res_lim) == 2
        assert [r["candidate_name"] for r in res_lim] == ["P3", "P2"]

    def test_post_filter_drops_qualified_13th_candidate_char_def_070(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)

        points = []
        # Top 12 points closest to [1, 0] lack "Rust"
        for i in range(12):
            ang = 0.01 * i
            points.append(PointStruct(
                id=100 + i,
                vector=_unit_vec(float(np.cos(ang)), float(np.sin(ang))),
                payload={"resume_id": 100 + i, "candidate_name": f"NoRust{i}", "skills": ["Python"], "experience_years": 3.0, "quality_score": 80.0, "resume_text": "no rust"},
            ))
        # 13th point has slightly lower cosine similarity but DOES have "Rust"
        points.append(PointStruct(
            id=112,
            vector=_unit_vec(float(np.cos(0.5)), float(np.sin(0.5))),
            payload={"resume_id": 112, "candidate_name": "HasRust13", "skills": ["Rust"], "experience_years": 5.0, "quality_score": 90.0, "resume_text": "rust expert"},
        ))
        # Two more lower points lacking "Rust" (total 15 points)
        for i in range(2):
            ang = 0.8 + 0.1 * i
            points.append(PointStruct(
                id=113 + i,
                vector=_unit_vec(float(np.cos(ang)), float(np.sin(ang))),
                payload={"resume_id": 113 + i, "candidate_name": f"Low{i}", "skills": ["Java"], "experience_years": 1.0, "quality_score": 70.0, "resume_text": "low"},
            ))
        qc.upsert(collection_name=TEST_COL, points=points)
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))

        # limit=12 (same as POST /api/v1/search router.py:949) drops 13th candidate
        res = svc.search_candidates_hybrid("engineer", must_have_skills=["Rust"], limit=12)
        assert res == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-070: must_have_skills applied after Qdrant top-k drops qualified 13th candidate")
    def test_spec_must_have_skills_finds_13th_qualified_candidate(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        points = [
            PointStruct(id=200 + i, vector=_unit_vec(float(np.cos(0.01 * i)), float(np.sin(0.01 * i))),
                        payload={"resume_id": 200 + i, "candidate_name": f"NoRust{i}", "skills": ["Python"], "experience_years": 3.0, "quality_score": 80.0, "resume_text": "no"})
            for i in range(12)
        ]
        points.append(PointStruct(
            id=212, vector=_unit_vec(float(np.cos(0.5)), float(np.sin(0.5))),
            payload={"resume_id": 212, "candidate_name": "HasRust13", "skills": ["Rust"], "experience_years": 5.0, "quality_score": 90.0, "resume_text": "rust"},
        ))
        qc.upsert(collection_name=TEST_COL, points=points)
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))

        res = svc.search_candidates_hybrid("engineer", must_have_skills=["Rust"], limit=12)
        assert any(r["candidate_name"] == "HasRust13" for r in res)

    def test_alias_k8s_misses_kubernetes_char_def_071(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(collection_name=TEST_COL, points=[
            PointStruct(id=301, vector=_unit_vec(1.0, 0.0), payload={"resume_id": 301, "candidate_name": "K8sDev", "skills": ["Kubernetes"], "experience_years": 4.0, "quality_score": 85.0, "resume_text": "k8s"}),
        ])
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        assert svc.search_candidates_hybrid("cloud", must_have_skills=["k8s"], limit=10) == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-071: search skill filter skips normalize_skill so 'k8s' misses 'Kubernetes'")
    def test_spec_alias_k8s_matches_kubernetes(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(collection_name=TEST_COL, points=[
            PointStruct(id=302, vector=_unit_vec(1.0, 0.0), payload={"resume_id": 302, "candidate_name": "K8sDev", "skills": ["Kubernetes"], "experience_years": 4.0, "quality_score": 85.0, "resume_text": "k8s"}),
        ])
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        res = svc.search_candidates_hybrid("cloud", must_have_skills=["k8s"], limit=10)
        assert len(res) == 1

    def test_qdrant_error_swallowed_returns_empty_char_def_072(self, isolate_qdrant_collection, monkeypatch):
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        with patch.object(screening_mod, "qdrant_search", side_effect=RuntimeError("qdrant down")):
            assert svc.search_candidates_hybrid("python") == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-072: Qdrant errors are swallowed and return [] instead of signalling an error")
    def test_spec_qdrant_error_is_signalled(self, isolate_qdrant_collection, monkeypatch):
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        raised = False
        with patch.object(screening_mod, "qdrant_search", side_effect=RuntimeError("qdrant down")):
            try:
                svc.search_candidates_hybrid("python")
            except RuntimeError:
                raised = True
        assert raised, "Expected search_candidates_hybrid to raise/signal Qdrant error"

    def test_legacy_4key_payload_excluded_by_min_quality_score_char_def_073(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(collection_name=TEST_COL, points=[
            # Legacy 4-key payload (no quality_score key)
            PointStruct(id=401, vector=_unit_vec(1.0, 0.0), payload={"candidate_name": "Legacy4", "experience_years": 5.0, "resume_text": "legacy", "skills": ["Python"]}),
            # Modern payload with quality_score
            PointStruct(id=402, vector=_unit_vec(0.8, 0.6), payload={"resume_id": 402, "candidate_name": "Modern7", "experience_years": 5.0, "resume_text": "modern", "skills": ["Python"], "quality_score": 85.0, "education_level": 3}),
        ])
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        res = svc.search_candidates_hybrid("python", min_quality_score=50.0, limit=10)
        assert [r["candidate_name"] for r in res] == ["Modern7"]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-073: min_quality_score filter silently excludes legacy 4-key payload points")
    def test_spec_legacy_4key_payload_not_silently_dropped(self, isolate_qdrant_collection, monkeypatch):
        qc = isolate_qdrant_collection
        _clear_test_collection(qc)
        qc.upsert(collection_name=TEST_COL, points=[
            PointStruct(id=403, vector=_unit_vec(1.0, 0.0), payload={"candidate_name": "Legacy4", "experience_years": 5.0, "resume_text": "legacy", "skills": ["Python"]}),
        ])
        monkeypatch.setattr(svc, "generate_embedding", lambda _q: _unit_vec(1.0, 0.0))
        res = svc.search_candidates_hybrid("python", min_quality_score=50.0, limit=10)
        assert len(res) == 1


@pytest.mark.unit
class TestRankTieOrderBehaviour:
    def _three_equal_candidates(self, order_ids):
        by_id = {
            30: {"id": 30, "candidate_name": "C30", "raw_text": "x", "skills": ["Python"], "experience_years": 3.0},
            10: {"id": 10, "candidate_name": "C10", "raw_text": "x", "skills": ["Python"], "experience_years": 3.0},
            20: {"id": 20, "candidate_name": "C20", "raw_text": "x", "skills": ["Python"], "experience_years": 3.0},
        }
        return [by_id[i] for i in order_ids]

    def test_equal_scores_follow_input_order_char_def_076(self, monkeypatch):
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(1.0, 0.0))

        r1 = svc.rank_candidates_against_jd(self._three_equal_candidates([30, 10, 20]), "jd", ["Python"])
        r2 = svc.rank_candidates_against_jd(self._three_equal_candidates([20, 30, 10]), "jd", ["Python"])
        assert [c["id"] for c in r1] == [30, 10, 20]
        assert [c["id"] for c in r2] == [20, 30, 10]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-076: tied candidates have no deterministic secondary sort key (e.g. candidate id)")
    def test_spec_equal_scores_ordered_deterministically_by_id(self, monkeypatch):
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(1.0, 0.0))

        r1 = svc.rank_candidates_against_jd(self._three_equal_candidates([30, 10, 20]), "jd", ["Python"])
        r2 = svc.rank_candidates_against_jd(self._three_equal_candidates([20, 30, 10]), "jd", ["Python"])
        assert [c["id"] for c in r1] == [c["id"] for c in r2] == [10, 20, 30]


@pytest.mark.integration
class TestScreenPersistenceAndComparativeBenchmark:
    async def test_what_if_rescreen_persists_second_row_and_matches_hand_math_def_075(self, client, db_session, monkeypatch, recruiter_headers):
        # Hand-derived factor scores:
        #   resume_emb = [0.6, 0.8, 0...], job_emb = [1.0, 0.0, 0...] -> semantic = 60.0
        #   skills = 2/2 * 100 = 100.0, exp = 4.0/4.0 * 100 = 100.0
        #   no projects section -> project_score = 0.90 * 60.0 = 54.0
        #   education degree_level=3 -> 90.0
        # Call 1 (default 0.35/0.30/0.15/0.10/0.10):
        #   21.0 + 30.0 + 15.0 + 5.4 + 9.0 = 80.4
        # Call 2 (custom  0.10/0.60/0.10/0.10/0.10):
        #   6.0 + 60.0 + 10.0 + 5.4 + 9.0 = 90.4
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.6, 0.8))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        r = Resume(candidate_name="W", skills=["Python", "FastAPI"], experience_years=4.0, raw_text="cv", extracted_data={"education": {"degree_level": 3}})
        j = JobPosting(title="J", description="jd", required_skills=["Python", "FastAPI"], optional_skills=[], min_experience_years=4.0)
        db_session.add_all([r, j])
        await db_session.flush()

        resp1 = await client.post("/api/v1/screen", data={"resume_id": r.id, "job_id": j.id}, headers=recruiter_headers)
        resp2 = await client.post("/api/v1/screen", data={
            "resume_id": r.id,
            "job_id": j.id,
            "weight_config": json.dumps({"scoring_path": "five_factor", "weights": {"semantic": 0.10, "skill": 0.60, "experience": 0.10, "projects": 0.10, "education": 0.10}}),
        }, headers=recruiter_headers)
        assert resp1.status_code == 200 and resp1.json()["overall_score"] == 80.4
        assert resp2.status_code == 200 and resp2.json()["overall_score"] == 90.4

        cnt = (await db_session.execute(select(func.count(ScreeningEvaluation.id)).where(ScreeningEvaluation.resume_id == r.id))).scalar_one()
        assert cnt == 2  # DEF-075 characterization

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-075: re-screening with custom weights persists a new evaluation row instead of read-only recompute")
    async def test_spec_what_if_rescreen_does_not_persist_extra_row(self, client, db_session, monkeypatch, recruiter_headers):
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(0.6, 0.8))
        monkeypatch.setattr(svc, "generate_jd_weighted_embedding", lambda _jd, _sk: _unit_vec(1.0, 0.0))

        r = Resume(candidate_name="W2", skills=["Python"], experience_years=4.0, raw_text="cv")
        j = JobPosting(title="J2", description="jd", required_skills=["Python"], min_experience_years=4.0)
        db_session.add_all([r, j])
        await db_session.flush()

        await client.post("/api/v1/screen", data={"resume_id": r.id, "job_id": j.id}, headers=recruiter_headers)
        await client.post("/api/v1/screen", data={
            "resume_id": r.id,
            "job_id": j.id,
            "weight_config": json.dumps({"scoring_path": "five_factor", "weights": {"semantic": 0.2, "skill": 0.5, "experience": 0.1, "projects": 0.1, "education": 0.1}}),
        }, headers=recruiter_headers)
        cnt = (await db_session.execute(select(func.count(ScreeningEvaluation.id)).where(ScreeningEvaluation.resume_id == r.id))).scalar_one()
        assert cnt == 1

    async def test_benchmark_comparative_structure_determinism_and_tie_bias_def_074(self, client, monkeypatch, recruiter_headers):
        monkeypatch.setattr(svc, "generate_embedding", lambda _t: _unit_vec(1.0, 0.0))
        r1 = await client.get("/api/v1/benchmark/comparative", headers=recruiter_headers)
        r2 = await client.get("/api/v1/benchmark/comparative", headers=recruiter_headers)
        assert r1.status_code == 200 and r2.status_code == 200
        b1, b2 = r1.json(), r2.json()

        assert set(b1.keys()) == {"status", "experimental_configuration", "comparative_metrics", "execution_latency_ms"}
        assert b1["experimental_configuration"]["evaluation_samples"] == 4
        # Formula characterization: third path uses 0.40 / 0.35 / 0.25 (not production 5-factor)
        assert b1["experimental_configuration"]["hybrid_weights"] == {"semantic": 0.4, "skill": 0.35, "experience": 0.25}
        assert len(b1["comparative_metrics"]) == 4
        for m in b1["comparative_metrics"]:
            for k in ("precision_at_2", "recall_at_2", "ndcg_at_3"):
                assert 0.0 <= m[k] <= 1.0
        # Deterministic across calls (latency excluded)
        assert b1["comparative_metrics"] == b2["comparative_metrics"]

        # Prove Timsort tie bias without modifying source:
        # Patch TfidfVectorizer so ALL 4 resumes get identical cosine score (1.0).
        # Because true_fit=1 labels occupy indices 0 and 1 in sample_resumes, Timsort
        # keeps them at ranks 1 and 2 -> P@2 == 1.0, R@2 == 1.0, nDCG@3 == 1.0 purely from input order!
        fake_vec = MagicMock()
        fake_vec.fit_transform.return_value = np.ones((5, 1), dtype=np.float64)
        with patch("sklearn.feature_extraction.text.TfidfVectorizer", return_value=fake_vec):
            biased = svc.run_comparative_matching_benchmark()
        tfidf_row = biased["comparative_metrics"][1]
        assert tfidf_row["method"].startswith("Baseline 2: TF-IDF")
        assert tfidf_row["precision_at_2"] == 1.0
        assert tfidf_row["recall_at_2"] == 1.0
        assert tfidf_row["ndcg_at_3"] == 1.0


@pytest.mark.unit
def test_evaluate_with_ties_helper_precision_bounds_on_four_tied_items():
    # Tests the evaluate_with_ties HELPER (test-support ranking_metrics.py), NOT the
    # application benchmark run_comparative_matching_benchmark (whose sample_resumes
    # is a local literal and cannot be reordered without modifying source).
    # For 4 tied items with labels [1, 1, 0, 0] and K = 2:
    #   Best ordering  [1, 1, 0, 0] -> P@2 = 2 / 2 = 1.0
    #   Worst ordering [0, 0, 1, 1] -> P@2 = 0 / 2 = 0.0
    import os
    ml_dir = os.path.dirname(__file__)
    if ml_dir not in sys.path:
        sys.path.insert(0, ml_dir)
    from ranking_metrics import evaluate_with_ties

    tie_p2 = evaluate_with_ties([1.0, 1.0, 1.0, 1.0], [1, 1, 0, 0], 2, metric="precision")
    assert tie_p2["best"] == 1.0 and tie_p2["worst"] == 0.0
    assert tie_p2["best"] != tie_p2["worst"]
