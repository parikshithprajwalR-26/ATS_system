"""
Phase 2 - Milestone 2.3 (Unit): Embeddings Fallback, Cosine Math, Evidence Grounding,
Resume Highlights, and Roadmap Generation.

Every test is marked @pytest.mark.unit (no DB, no Qdrant network, no ML model calls).
"""

import math
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.services.resume_highlight_service import ResumeHighlightService
from app.services.roadmap_service import RoadmapService
from app.services.screening_service import ScreeningService

DIM = 384


def _unit_vec(x: float, y: float) -> list[float]:
    assert math.isclose(x * x + y * y, 1.0, abs_tol=1e-9)
    return [x, y] + [0.0] * (DIM - 2)


V_BASE = _unit_vec(1.0, 0.0)
V_06 = _unit_vec(0.6, 0.8)
V_ORTHO = _unit_vec(0.0, 1.0)
V_NEG = _unit_vec(-1.0, 0.0)
V_ZERO = [0.0] * DIM

SEMANTIC_ONLY = {"semantic": 1.0, "skill": 0.0, "experience": 0.0, "projects": 0.0, "education": 0.0}


def _make_screening() -> ScreeningService:
    svc = ScreeningService.__new__(ScreeningService)
    svc.model = None
    return svc


def _run_eval(svc, *, resume_vec, jd_vec, resume_text="Built Python services.", extracted_skills=None, required_skills=None, skill_evidence=None):
    screening_mod = sys.modules["app.services.screening_service"]
    fake_client = MagicMock()
    empty_hits = SimpleNamespace(points=[])
    with (
        patch.object(svc, "generate_embedding", side_effect=[resume_vec, jd_vec, resume_vec]),
        patch.object(screening_mod, "get_qdrant_client", return_value=fake_client),
        patch.object(screening_mod, "qdrant_search", return_value=empty_hits),
    ):
        return svc.evaluate_candidate(
            resume_id=1,
            job_id=2,
            candidate_name="Synth",
            job_title="Role",
            resume_text=resume_text,
            extracted_skills=extracted_skills or [],
            experience_candidate=3.0,
            sections={},
            job_description="JD",
            required_skills=required_skills or [],
            optional_skills=[],
            min_experience_job=3.0,
            skill_evidence=skill_evidence,
            weights=SEMANTIC_ONLY,
        )


@pytest.mark.unit
class TestCosineMathAndFallbackEmbeddings:
    @pytest.mark.parametrize("a,b,expected_score", [
        # Identical unit vectors: dot = 1.0, denom = 1.0 * 1.0 + 1e-9 = 1.000000001
        # raw sim = 0.999999999 -> * 100 = 99.9999999 -> round(..., 1) = 100.0
        (V_BASE, V_BASE, 100.0),
        # Orthogonal: dot = 0.0 -> 0.0
        (V_BASE, V_ORTHO, 0.0),
        # Opposite: dot = -1.0 -> clamped max(0.0, -100.0) = 0.0
        (V_BASE, V_NEG, 0.0),
        # [0.6, 0.8] dot [1, 0] = 0.6 -> 60.0
        (V_06, V_BASE, 60.0),
        # Zero vector: dot = 0.0, denom = 0.0 + 1e-9 = 1e-9 -> 0.0 (no ZeroDivisionError)
        (V_ZERO, V_BASE, 0.0),
    ])
    def test_cosine_similarity_vectors_and_zero_vector(self, a, b, expected_score):
        svc = _make_screening()
        res = _run_eval(svc, resume_vec=a, jd_vec=b)
        assert res["factor_breakdown"]["semantic_similarity"] == expected_score

    def test_identical_unit_vectors_raw_sim_slightly_under_1_due_to_epsilon(self):
        # Explicit arithmetic showing screening_service.py:143 denominator:
        # 1.0 / (1.0 * 1.0 + 1e-9) = 0.999999999 < 1.0
        raw_sim = float(np.dot(V_BASE, V_BASE) / (np.linalg.norm(V_BASE) * np.linalg.norm(V_BASE) + 1e-9))
        assert raw_sim < 1.0
        assert math.isclose(raw_sim, 1.0 - 1e-9, rel_tol=0.0, abs_tol=1e-12)

    def test_fallback_embedding_shape_norm_determinism_and_empty_placeholder(self):
        svc = _make_screening()
        v1 = svc.generate_embedding("Python FastAPI PostgreSQL")
        v2 = svc.generate_embedding("Python FastAPI PostgreSQL")
        v3 = svc.generate_embedding("Java Spring Boot MySQL")

        assert len(v1) == DIM
        assert abs(float(np.linalg.norm(v1)) - 1.0) < 1e-6
        assert v1 == v2            # SHA-256 seeded RNG is deterministic
        assert v1 != v3            # distinct text -> distinct vector

        # Empty and whitespace-only both substitute "General software development candidate" (line 82)
        v_empty = svc.generate_embedding("")
        v_ws = svc.generate_embedding("   \n\t  ")
        v_placeholder = svc.generate_embedding("General software development candidate")
        assert v_empty == v_placeholder
        assert v_ws == v_placeholder


@pytest.mark.unit
class TestEvidenceCitations:
    def test_evidence_with_stored_sentence_is_substring(self):
        svc = _make_screening()
        resume = "Engineered FastAPI microservices backed by PostgreSQL."
        stored = {"Python": "Built Python CLI tools.", "FastAPI": "Engineered FastAPI microservices"}
        res = _run_eval(
            svc,
            resume_vec=V_06, jd_vec=V_BASE,
            resume_text=resume,
            extracted_skills=["FastAPI"],
            required_skills=["FastAPI"],
            skill_evidence=stored,
        )
        cite = res["evidence_citations"][0]
        assert cite["status"] == "MATCHED"
        assert cite["citation"] in resume

    def test_evidence_without_stored_sentence_fabricates_text_characterization(self):
        svc = _make_screening()
        res = _run_eval(
            svc,
            resume_vec=V_06, jd_vec=V_BASE,
            resume_text="Senior developer.",
            extracted_skills=["Python"],
            required_skills=["Python"],
            skill_evidence={},
        )
        cite = res["evidence_citations"][0]
        assert cite["status"] == "MATCHED"
        assert cite["citation"] == "Verified skill: 'Python'"
        assert cite["confidence"] == 0.95

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-031: missing skill_evidence fabricates non-verbatim citation")
    def test_spec_every_matched_evidence_span_appears_verbatim_in_resume(self):
        svc = _make_screening()
        resume = "Senior developer working on Python backend services."
        res = _run_eval(
            svc,
            resume_vec=V_06, jd_vec=V_BASE,
            resume_text=resume,
            extracted_skills=["Python"],
            required_skills=["Python"],
            skill_evidence=None,
        )
        for cite in res["evidence_citations"]:
            if cite["status"] == "MATCHED":
                assert cite["citation"] in resume


@pytest.mark.unit
class TestResumeHighlights:
    def test_verbatim_slices_and_xss_escaping(self):
        hl = ResumeHighlightService()
        raw = "Built Python services <script>alert(1)</script> improving latency by 40%."
        res = hl.generate_highlights(raw, matched_skills=["Python"], missing_skills=["Docker"])
        out_html = res["highlighted_html"]
        assert "<script>" not in out_html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out_html
        assert res["counts"]["matched"] == 1
        assert res["counts"]["missing"] == 1
        assert "40%" in res["metrics_detected"]

    def test_empty_text_returns_placeholder(self):
        hl = ResumeHighlightService()
        res = hl.generate_highlights("", matched_skills=["Python"], missing_skills=["Docker"])
        assert "No resume text available." in res["highlighted_html"]
        assert res["counts"]["matched"] == 0
        assert res["counts"]["missing"] == 1

    def test_overlapping_spans_keep_matched_skill_once(self):
        hl = ResumeHighlightService()
        # "Machine Learning" (matched) overlaps with "Learning" (other_skill)
        res = hl.generate_highlights(
            "Applied Machine Learning models in production.",
            matched_skills=["Machine Learning"],
            missing_skills=[],
            all_candidate_skills=["Machine Learning", "Learning"],
        )
        assert res["counts"]["matched"] == 1
        assert res["counts"]["other_skills"] == 0

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-033: alias-only skill 'k8s' is not highlighted when matched_skills holds canonical 'Kubernetes'")
    def test_spec_alias_only_skill_k8s_is_highlighted(self):
        hl = ResumeHighlightService()
        res = hl.generate_highlights(
            "Deployed microservices on k8s clusters.",
            matched_skills=["Kubernetes"],
            missing_skills=[],
        )
        assert res["counts"]["matched"] >= 1


@pytest.mark.unit
class TestRoadmapService:
    def test_determinism_and_count_formulas(self):
        rm = RoadmapService()
        gaps = ["Kubernetes", "Docker", "PostgreSQL", "kafka"]
        # 4 unique gaps:
        # checklist = 2 * 4 = 8
        # boost_potential = min(35, 4 * 8) = min(35, 32) = 32
        r1 = rm.generate_skill_roadmap(gaps, target_role="Backend Engineer")
        r2 = rm.generate_skill_roadmap(gaps, target_role="Backend Engineer")
        assert r1 == r2
        assert r1["total_gaps"] == 4
        assert len(r1["actionable_checklist"]) == 8
        assert r1["readiness_score_boost"] == "+32% Fit Potential"

        # 5 gaps: boost caps at min(35, 5 * 8) = min(35, 40) = 35
        r5 = rm.generate_skill_roadmap(["Python", "Docker", "Kafka", "Redis", "AWS"])
        assert len(r5["actionable_checklist"]) == 10
        assert r5["readiness_score_boost"] == "+35% Fit Potential"

    def test_empty_missing_skills_triggers_leveling_roadmap(self):
        rm = RoadmapService()
        res = rm.generate_skill_roadmap([], target_role="Senior Data Scientist")
        assert res["is_leveling_roadmap"] is True
        assert res["total_gaps"] == 6  # data/ml/ai branch injects 6 curated skills

    def test_case_insensitive_dedup_and_unknown_skill_dynamic_generator(self):
        rm = RoadmapService()
        res = rm.generate_skill_roadmap(["python", "Python", "PYTHON", "QuantumWidget"])
        assert res["total_gaps"] == 2
        dyn = next(s for s in res["all_skills"] if s["original_name"] == "QuantumWidget")
        urls = [r["url"] for r in dyn["resources"]]
        assert any("devdocs.io" in u for u in urls)
        assert any("github.com/topics/quantumwidget" in u for u in urls)
        assert any("youtube.com/results" in u for u in urls)
