"""
Phase 2 - Milestone 2.1: Scoring Math Unit Tests

Isolation notes:
- Every test is marked @pytest.mark.unit (no DB, no Qdrant network, no model inference).
- ScreeningService is instantiated via ScreeningService.__new__(ScreeningService)
  so SentenceTransformer is NOT loaded per instance; generate_embedding, get_qdrant_client,
  and qdrant_search are patched with deterministic fakes and hand-built 384-dim unit vectors.
- Importing app.services.screening_service still triggers the module-level singleton
  `screening_service = ScreeningService()` (line 631) once per pytest process — flagged
  as a testability finding in the Phase 2.1 report.
"""

import math
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.screening_service import (
    DEFAULT_FIVE_FACTOR_WEIGHTS,
    DEFAULT_THREE_FACTOR_WEIGHTS,
    ScreeningService,
)

DIM = 384


def _unit_vec(x: float, y: float) -> list[float]:
    """Return a 384-dim vector [x, y, 0, ...] (caller supplies x^2 + y^2 == 1)."""
    assert math.isclose(x * x + y * y, 1.0, abs_tol=1e-9), "Vector must have unit norm"
    return [x, y] + [0.0] * (DIM - 2)


# Hand-built unit vectors with exact cosine similarities against V_BASE:
V_BASE = _unit_vec(1.0, 0.0)     # dot(V_BASE, V_BASE)  =  1.0
V_08 = _unit_vec(0.8, 0.6)       # dot(V_08, V_BASE)    =  0.8  (0.64 + 0.36 = 1.0)
V_06 = _unit_vec(0.6, 0.8)       # dot(V_06, V_BASE)    =  0.6  (0.36 + 0.64 = 1.0)
V_ORTHO = _unit_vec(0.0, 1.0)    # dot(V_ORTHO, V_BASE) =  0.0
V_NEG06 = _unit_vec(-0.6, 0.8)   # dot(V_NEG06, V_BASE) = -0.6  (clamped to 0.0)

SEMANTIC_ONLY = {"semantic": 1.0, "skill": 0.0, "experience": 0.0, "projects": 0.0, "education": 0.0}
SKILL_ONLY = {"semantic": 0.0, "skill": 1.0, "experience": 0.0, "projects": 0.0, "education": 0.0}
EXP_ONLY = {"semantic": 0.0, "skill": 0.0, "experience": 1.0, "projects": 0.0, "education": 0.0}
PROJ_ONLY = {"semantic": 0.0, "skill": 0.0, "experience": 0.0, "projects": 1.0, "education": 0.0}
EDU_ONLY = {"semantic": 0.0, "skill": 0.0, "experience": 0.0, "projects": 0.0, "education": 1.0}


def _make_service() -> ScreeningService:
    svc = ScreeningService.__new__(ScreeningService)
    svc.model = None
    return svc


def _fake_qdrant(hits=None):
    fake_client = MagicMock()
    search_res = SimpleNamespace(points=hits or [])
    return fake_client, search_res


def _run_eval(
    svc: ScreeningService,
    *,
    resume_vec=None,
    jd_vec=None,
    proj_vec=None,
    blind_vec=None,
    qdrant_hits=None,
    resume_id=101,
    job_id=202,
    resume_text="Synthetic resume text",
    extracted_skills=None,
    experience_candidate=0.0,
    sections=None,
    job_description="Synthetic JD text",
    required_skills=None,
    optional_skills=None,
    min_experience_job=4.0,
    education_data=None,
    tampering_flags=None,
    authenticity_score=100.0,
    weights=None,
    scoring_path="five_factor",
):
    r_vec = resume_vec if resume_vec is not None else V_06
    j_vec = jd_vec if jd_vec is not None else V_BASE
    p_vec = proj_vec if proj_vec is not None else V_08
    b_vec = blind_vec if blind_vec is not None else r_vec

    # Call order in evaluate_candidate:
    # 1. resume_text, 2. JD weighted, [3. projects if len > 30], last. anonymized resume
    has_proj = bool((sections or {}).get("projects")) and len((sections or {}).get("projects", "")) > 30
    seq = [r_vec, j_vec] + ([p_vec] if has_proj else []) + [b_vec]
    fake_client, search_res = _fake_qdrant(qdrant_hits)

    screening_mod = sys.modules["app.services.screening_service"]
    with (
        patch.object(svc, "generate_embedding", side_effect=seq),
        patch.object(screening_mod, "get_qdrant_client", return_value=fake_client),
        patch.object(screening_mod, "qdrant_search", return_value=search_res),
    ):
        return svc.evaluate_candidate(
            resume_id=resume_id,
            job_id=job_id,
            candidate_name="Synthetic Candidate",
            job_title="Synthetic Role",
            resume_text=resume_text,
            extracted_skills=extracted_skills if extracted_skills is not None else [],
            experience_candidate=experience_candidate,
            sections=sections if sections is not None else {},
            job_description=job_description,
            required_skills=required_skills if required_skills is not None else [],
            optional_skills=optional_skills if optional_skills is not None else [],
            min_experience_job=min_experience_job,
            education_data=education_data,
            tampering_flags=tampering_flags,
            authenticity_score=authenticity_score,
            weights=weights,
            scoring_path=scoring_path,
        )


# =====================================================================
# PART 1: CHARACTERIZATION TESTS OF ACTUAL CODE
# =====================================================================

@pytest.mark.unit
class TestWeightValidation:
    def test_defaults_five_factor_and_three_factor(self):
        # Actual defaults defined at screening_service.py:14-26
        assert ScreeningService.resolve_weight_config("five_factor") == {
            "semantic": 0.35, "skill": 0.30, "experience": 0.15, "projects": 0.10, "education": 0.10,
        }
        assert ScreeningService.resolve_weight_config("three_factor") == {
            "semantic": 0.40, "skill": 0.35, "experience": 0.25,
        }

    def test_valid_custom_and_partial_override(self):
        custom = {"semantic": 0.50, "skill": 0.20, "experience": 0.10, "projects": 0.10, "education": 0.10}
        # 0.50 + 0.20 + 0.10 + 0.10 + 0.10 = 1.00
        assert ScreeningService.resolve_weight_config("five_factor", custom) == custom

        # Partial override keeps defaults for omitted keys:
        # defaults(five_factor) projects=0.10, education=0.10, experience=0.15 -> sum(omitted)=0.35
        # overriding semantic=0.45, skill=0.20 -> 0.45 + 0.20 + 0.15 + 0.10 + 0.10 = 1.00
        resolved = ScreeningService.resolve_weight_config("five_factor", {"semantic": 0.45, "skill": 0.20})
        assert resolved == {
            "semantic": 0.45, "skill": 0.20, "experience": 0.15, "projects": 0.10, "education": 0.10,
        }

    @pytest.mark.parametrize("bad_weights,match_text", [
        ({"semantic": 0.50, "skill": 0.50, "experience": 0.25}, "must sum to 1.0"),
        ({"semantic": -0.10, "skill": 0.60, "experience": 0.50}, "finite, non-negative"),
        ({"semantic": 1.20, "skill": -0.10, "experience": -0.10}, "between 0 and 1"),
        ({"semantic": 0.40, "skill": 0.35, "experience": 0.25, "bogus": 0.0}, "Unknown weight factor"),
        ({"semantic": float("nan"), "skill": 0.50, "experience": 0.50}, "finite"),
        ({"semantic": float("inf"), "skill": 0.0, "experience": 0.0}, "finite"),
        ({"semantic": "abc", "skill": 0.50, "experience": 0.50}, "must be numeric"),
    ])
    def test_invalid_weights_raise_value_error(self, bad_weights, match_text):
        with pytest.raises(ValueError, match=match_text):
            ScreeningService.resolve_weight_config("three_factor", bad_weights)

    def test_invalid_scoring_path_and_non_dict_weights(self):
        with pytest.raises(ValueError, match="Unsupported scoring_path"):
            ScreeningService.resolve_weight_config("four_factor")
        with pytest.raises(ValueError, match="must be a dictionary"):
            ScreeningService.resolve_weight_config("three_factor", [0.4, 0.35, 0.25])  # type: ignore[arg-type]


@pytest.mark.unit
class TestIndividualFactors:
    @pytest.mark.parametrize("vec,expected", [
        (V_BASE, 100.0),   # dot([1,0], [1,0]) = 1.0 -> 100.0
        (V_06, 60.0),      # dot([0.6,0.8], [1,0]) = 0.6 -> 60.0
        (V_ORTHO, 0.0),    # dot([0,1], [1,0]) = 0.0 -> 0.0
        (V_NEG06, 0.0),    # dot([-0.6,0.8], [1,0]) = -0.6 -> clamped max(0.0, -60.0) = 0.0
    ])
    def test_semantic_factor_only_and_negative_clamp(self, vec, expected):
        svc = _make_service()
        res = _run_eval(svc, resume_vec=vec, jd_vec=V_BASE, weights=SEMANTIC_ONLY)
        assert res["factor_breakdown"]["semantic_similarity"] == expected
        assert res["overall_score"] == expected

    @pytest.mark.parametrize("cand,req,opt,expected", [
        # 0/2 required + 0/0 optional = 0.0 + 0.0 = 0.0
        ([], ["Python", "Docker"], [], 0.0),
        # 1/2 required + 0/0 optional = 50.0
        (["Python"], ["Python", "Docker"], [], 50.0),
        # 2/2 required + 0/0 optional = 100.0
        (["Python", "Docker"], ["Python", "Docker"], [], 100.0),
        # Synonym normalization: "py"->"Python", "k8s"->"Kubernetes" => 2/2 = 100.0
        (["py", "k8s"], ["Python", "Kubernetes"], [], 100.0),
        # Empty required_skills base = 85.0 (no optional)
        (["Python"], [], [], 85.0),
        # 1/2 required (50.0) + 1/2 optional (0.5 * 10 = 5.0) = 55.0
        (["Python", "Redis"], ["Python", "Docker"], ["Redis", "AWS"], 55.0),
        # 2/2 required (100.0) + 2/2 optional (10.0) => min(100.0, 110.0) = 100.0 cap
        (["Python", "Docker", "Redis", "AWS"], ["Python", "Docker"], ["Redis", "AWS"], 100.0),
    ])
    def test_skills_factor_only(self, cand, req, opt, expected):
        svc = _make_service()
        res = _run_eval(
            svc,
            extracted_skills=cand,
            required_skills=req,
            optional_skills=opt,
            weights=SKILL_ONLY,
        )
        assert res["factor_breakdown"]["skill_match_score"] == expected
        assert res["overall_score"] == expected

    @pytest.mark.parametrize("exp_cand,min_exp,expected", [
        # 0 / 4 * 100 = 0.0
        (0.0, 4.0, 0.0),
        # 2 / 4 * 100 = 50.0 (half)
        (2.0, 4.0, 50.0),
        # 4 / 4 * 100 = 100.0 (equal)
        (4.0, 4.0, 100.0),
        # min(100.0, 8 / 4 * 100) = 100.0 (double, capped)
        (8.0, 4.0, 100.0),
        # max(0.0, -2.0) = 0.0 => 0.0 (negative candidate exp)
        (-2.0, 4.0, 0.0),
        # min_exp = 0.0 => 100.0
        (0.0, 0.0, 100.0),
        # min_exp = None => safe_min_exp = 0.0 => 100.0
        (1.0, None, 100.0),
        # exp_cand = None => safe_exp_cand = 0.0 => 0.0
        (None, 4.0, 0.0),
    ])
    def test_experience_factor_only(self, exp_cand, min_exp, expected):
        svc = _make_service()
        res = _run_eval(
            svc,
            experience_candidate=exp_cand,
            min_experience_job=min_exp,
            weights=EXP_ONLY,
        )
        assert res["factor_breakdown"]["experience_score"] == expected
        assert res["overall_score"] == expected

    def test_projects_factor_with_text_and_without_text(self):
        svc = _make_service()
        # len(projects) > 30: uses proj_vec (V_08 dot V_BASE = 0.8 => 80.0)
        res_with = _run_eval(
            svc,
            resume_vec=V_06,
            jd_vec=V_BASE,
            proj_vec=V_08,
            sections={"projects": "Built distributed microservices platform in Python and Docker."},
            weights=PROJ_ONLY,
        )
        assert res_with["factor_breakdown"]["project_relevance_score"] == 80.0
        assert res_with["overall_score"] == 80.0

        # Empty projects fallback: semantic_score * 0.90 = 60.0 * 0.90 = 54.0
        res_without = _run_eval(
            svc,
            resume_vec=V_06,
            jd_vec=V_BASE,
            sections={},
            weights=PROJ_ONLY,
        )
        assert res_without["factor_breakdown"]["project_relevance_score"] == 54.0
        assert res_without["overall_score"] == 54.0

    @pytest.mark.parametrize("edu_data,expected", [
        ({"degree_level": 5}, 100.0),  # PhD (>= 4) -> 100.0
        ({"degree_level": 4}, 100.0),  # Master's (>= 4) -> 100.0
        ({"degree_level": 3}, 90.0),   # Bachelor's (== 3) -> 90.0
        (None, 90.0),                  # Missing defaults to 3 -> 90.0
        ({"degree_level": 2}, 75.0),   # Associate (< 3) -> 75.0
    ])
    def test_education_factor_only(self, edu_data, expected):
        svc = _make_service()
        res = _run_eval(svc, education_data=edu_data, weights=EDU_ONLY)
        assert res["factor_breakdown"]["education_score"] == expected
        assert res["overall_score"] == expected


@pytest.mark.unit
class TestCombinedScoringAndEdgeCases:
    def test_combined_five_factor_default_weights(self):
        svc = _make_service()
        # Hand calculation:
        # semantic   = 60.0 (V_06 dot V_BASE = 0.6)
        # skills     = min(100, (3/4)*100 + (1/2)*10) = min(100, 75.0 + 5.0) = 80.0
        # experience = min(100, (2.0/4.0)*100) = 50.0
        # projects   = 80.0 (V_08 dot V_BASE = 0.8)
        # education  = 90.0 (degree_level = 3)
        # weighted   = 0.35*60.0 + 0.30*80.0 + 0.15*50.0 + 0.10*80.0 + 0.10*90.0
        #            = 21.0      + 24.0      + 7.5       + 8.0       + 9.0
        #            = 69.5
        res = _run_eval(
            svc,
            resume_vec=V_06,
            jd_vec=V_BASE,
            proj_vec=V_08,
            extracted_skills=["py", "docker", "k8s", "redis"],
            required_skills=["Python", "Docker", "Kubernetes", "PostgreSQL"],
            optional_skills=["Redis", "AWS"],
            experience_candidate=2.0,
            min_experience_job=4.0,
            sections={"projects": "Built distributed microservices platform in Python and Docker."},
            education_data={"degree_level": 3},
        )
        assert res["overall_score"] == 69.5
        assert res["effective_weights"] == DEFAULT_FIVE_FACTOR_WEIGHTS

    def test_combined_custom_weights(self):
        svc = _make_service()
        custom = {"semantic": 0.50, "skill": 0.20, "experience": 0.10, "projects": 0.10, "education": 0.10}
        # Same components as above: semantic=60, skill=80, exp=50, proj=80, edu=90
        # weighted = 0.50*60.0 + 0.20*80.0 + 0.10*50.0 + 0.10*80.0 + 0.10*90.0
        #          = 30.0      + 16.0      + 5.0       + 8.0       + 9.0
        #          = 68.0
        res = _run_eval(
            svc,
            resume_vec=V_06,
            jd_vec=V_BASE,
            proj_vec=V_08,
            extracted_skills=["py", "docker", "k8s", "redis"],
            required_skills=["Python", "Docker", "Kubernetes", "PostgreSQL"],
            optional_skills=["Redis", "AWS"],
            experience_candidate=2.0,
            min_experience_job=4.0,
            sections={"projects": "Built distributed microservices platform in Python and Docker."},
            education_data={"degree_level": 3},
            weights=custom,
        )
        assert res["overall_score"] == 68.0
        assert res["effective_weights"] == custom

    def test_tampering_multiplier_only_when_flags_present(self):
        svc = _make_service()
        # Base composite = 69.5 (same inputs as default 5-factor test above).
        # With tampering_flags non-empty and authenticity_score = 80.0:
        # 69.5 * (80.0 / 100.0) = 55.6; integrity_risk_score = 100.0 - 80.0 = 20.0
        flagged = _run_eval(
            svc,
            resume_vec=V_06, jd_vec=V_BASE, proj_vec=V_08,
            extracted_skills=["py", "docker", "k8s", "redis"],
            required_skills=["Python", "Docker", "Kubernetes", "PostgreSQL"],
            optional_skills=["Redis", "AWS"],
            experience_candidate=2.0, min_experience_job=4.0,
            sections={"projects": "Built distributed microservices platform in Python and Docker."},
            education_data={"degree_level": 3},
            tampering_flags=["zero_width_char"],
            authenticity_score=80.0,
        )
        assert flagged["overall_score"] == 55.6
        assert flagged["integrity_risk_score"] == 20.0

        # Without tampering_flags, authenticity_score=50.0 does NOT multiply raw_overall:
        unflagged = _run_eval(
            svc,
            resume_vec=V_06, jd_vec=V_BASE, proj_vec=V_08,
            extracted_skills=["py", "docker", "k8s", "redis"],
            required_skills=["Python", "Docker", "Kubernetes", "PostgreSQL"],
            optional_skills=["Redis", "AWS"],
            experience_candidate=2.0, min_experience_job=4.0,
            sections={"projects": "Built distributed microservices platform in Python and Docker."},
            education_data={"degree_level": 3},
            tampering_flags=[],
            authenticity_score=50.0,
        )
        assert unflagged["overall_score"] == 69.5
        assert unflagged["integrity_risk_score"] == 50.0

    def test_clamp_and_rounding_to_one_decimal(self):
        svc = _make_service()
        # skill = (1/3)*100 = 33.3333..., education = 90.0
        # weights = 0.50*skill + 0.50*education
        # raw = 0.50*(100/3) + 0.50*90.0 = 16.6666... + 45.0 = 61.6666... -> round(..., 1) = 61.7
        res = _run_eval(
            svc,
            extracted_skills=["Python"],
            required_skills=["Python", "Docker", "Kubernetes"],
            education_data={"degree_level": 3},
            weights={"semantic": 0.0, "skill": 0.50, "experience": 0.0, "projects": 0.0, "education": 0.50},
        )
        assert res["overall_score"] == 61.7

    @pytest.mark.parametrize("hit_id,hit_score,expected_dup", [
        (999, 0.9199, 0),  # strictly below 0.92 -> not duplicate
        (999, 0.92, 0),    # exact 0.92 with strict `>` -> not duplicate (actual code)
        (999, 0.9201, 1),  # strictly above 0.92 -> duplicate
        (101, 0.99, 0),    # same resume_id -> ignored
    ])
    def test_duplicate_boundary_actual_code(self, hit_id, hit_score, expected_dup):
        svc = _make_service()
        hit = SimpleNamespace(id=hit_id, score=hit_score)
        res = _run_eval(svc, resume_id=101, qdrant_hits=[hit])
        assert res["is_duplicate"] == expected_dup


@pytest.mark.unit
class TestOptimizerAndRankerCharacterization:
    def test_optimizer_three_factor_defaults_and_inconsistencies(self):
        svc = _make_service()
        # Default three_factor weights: 0.40 semantic + 0.35 skill + 0.25 experience
        # semantic = 60.0, skill = 1/2 = 50.0, experience = 2.0/4.0 = 50.0
        # overall = 0.40*60.0 + 0.35*50.0 + 0.25*50.0 = 24.0 + 17.5 + 12.5 = 54.0
        with patch.object(svc, "generate_embedding", side_effect=[V_06, V_BASE]):
            rep = svc.generate_candidate_optimizer_report(
                resume_text="Python developer",
                job_description="Python and Docker role",
                candidate_skills=["Python"],
                required_skills=["Python", "Docker"],
                experience_years=2.0,
                min_experience_job=4.0,
            )
        assert rep["overall_score"] == 54.0
        assert rep["effective_weights"] == DEFAULT_THREE_FACTOR_WEIGHTS

        # Empty required_skills -> 80.0 (DEF-014); min_experience_job=None -> 3.0 (DEF-015)
        # semantic = 0.0 (V_ORTHO), skill = 80.0, exp = 1.5/3.0 = 50.0
        # overall = 0.40*0.0 + 0.35*80.0 + 0.25*50.0 = 0.0 + 28.0 + 12.5 = 40.5
        with patch.object(svc, "generate_embedding", side_effect=[V_ORTHO, V_BASE]):
            rep_empty = svc.generate_candidate_optimizer_report(
                resume_text="Resume",
                job_description="JD",
                candidate_skills=[],
                required_skills=[],
                experience_years=1.5,
                min_experience_job=None,
            )
        assert rep_empty["skill_score"] == 80.0
        assert rep_empty["experience_score"] == 50.0
        assert rep_empty["overall_score"] == 40.5

    def test_ranker_hardcoded_formula_and_ordering(self):
        svc = _make_service()
        # Call order: JD, cand A, cand B
        # Cand A: sem=80.0, skill=100.0 (2/2), exp=100.0 (3.0/3.0), proj=0.92*80.0=73.6, edu=90.0
        #   overall = 0.35*80 + 0.30*100 + 0.15*100 + 0.10*73.6 + 0.10*90 = 28+30+15+7.36+9 = 89.36 -> 89.4
        # Cand B: sem=60.0, skill=50.0 (1/2), exp=50.0 (1.5/3.0), proj=0.92*60.0=55.2, edu=90.0
        #   overall = 0.35*60 + 0.30*50 + 0.15*50 + 0.10*55.2 + 0.10*90 = 21+15+7.5+5.52+9 = 58.02 -> 58.0
        cands = [
            {"id": 2, "candidate_name": "B", "skills": ["Python"], "experience_years": 1.5, "raw_text": "b"},
            {"id": 1, "candidate_name": "A", "skills": ["Python", "Docker"], "experience_years": 3.0, "raw_text": "a"},
        ]
        # Note input order is [B, A], so embedding order is [JD, B, A]
        with patch.object(svc, "generate_embedding", side_effect=[V_BASE, V_06, V_08]):
            ranked = svc.rank_candidates_against_jd(
                candidates=cands,
                job_description="Python and Docker engineer",
                required_skills=["Python", "Docker"],
            )
        assert [c["candidate_name"] for c in ranked] == ["A", "B"]
        assert ranked[0]["overall_score"] == 89.4
        assert ranked[1]["overall_score"] == 58.0


# =====================================================================
# PART 2: SPECIFICATION TESTS FOR DOCUMENTED DESIGN (EXPECTED TO XFAIL)
# =====================================================================

@pytest.mark.unit
class TestDocumentedDesignSpec:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-013: evaluate_candidate defaults to five-factor 0.35/0.30/0.15/0.10/0.10, not documented 0.40/0.35/0.25")
    def test_spec_main_screening_uses_three_factor_40_35_25(self):
        svc = _make_service()
        res = _run_eval(svc)
        assert res["effective_weights"] == {"semantic": 0.40, "skill": 0.35, "experience": 0.25}

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-012: skills uses 100% mandatory + up to +10 optional bonus instead of 70/30 split")
    def test_spec_skills_70_30_mandatory_preferred_split(self):
        svc = _make_service()
        # Under 70% mandatory + 30% preferred: 2/2 mandatory (70.0) + 0/2 preferred (0.0) = 70.0
        res = _run_eval(
            svc,
            extracted_skills=["Python", "Docker"],
            required_skills=["Python", "Docker"],
            optional_skills=["Redis", "AWS"],
            weights=SKILL_ONLY,
        )
        assert res["factor_breakdown"]["skill_match_score"] == 70.0

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="DEF-011: experience uses capped linear ratio instead of sigmoid")
    def test_spec_experience_sigmoid_properties(self):
        svc = _make_service()
        min_exp = 4.0

        # (a) Strictly increasing over ratios [0, 0.5, 1, 1.5, 2] of candidate/required years
        ratios_check = [0.0, 0.5, 1.0, 1.5, 2.0]
        scores_check = [
            _run_eval(svc, experience_candidate=r * min_exp, min_experience_job=min_exp, weights=EXP_ONLY)["factor_breakdown"]["experience_score"]
            for r in ratios_check
        ]
        for i in range(len(scores_check) - 1):
            assert scores_check[i + 1] - scores_check[i] > 1e-6, (
                f"Expected strict increase at ratio {ratios_check[i]}->{ratios_check[i+1]}: "
                f"{scores_check[i]} -> {scores_check[i+1]}"
            )

        # (b) S-shape over ratios 0.0..2.0 step 0.1:
        # second difference > 1e-6 at some grid point and < -1e-6 at a LATER grid point
        grid = [round(i * 0.1, 1) for i in range(21)]
        grid_scores = [
            _run_eval(svc, experience_candidate=r * min_exp, min_experience_job=min_exp, weights=EXP_ONLY)["factor_breakdown"]["experience_score"]
            for r in grid
        ]
        second_diffs = [
            (grid[i], grid_scores[i + 1] - 2.0 * grid_scores[i] + grid_scores[i - 1])
            for i in range(1, len(grid_scores) - 1)
        ]
        pos_idx = [idx for idx, (_, d2) in enumerate(second_diffs) if d2 > 1e-6]
        neg_idx = [idx for idx, (_, d2) in enumerate(second_diffs) if d2 < -1e-6]
        assert pos_idx and neg_idx and max(neg_idx) > min(pos_idx), (
            f"Expected convex (+d2) then concave (-d2) S-shape; pos={pos_idx}, neg={neg_idx}"
        )

    # Documentation note (DEF-020 — Specification ambiguity / Info):
    # The documented duplicate threshold ("0.92" / "92%") does not state whether exact equality
    # is inclusive (>=) or exclusive (>). Actual code at screening_service.py:238 uses strict `>`.
    # Exact boundary behavior (0.9199 -> 0, 0.92 -> 0, 0.9201 -> 1) is pinned by
    # TestCombinedScoringAndEdgeCases::test_duplicate_boundary_actual_code above.
