"""
Phase 2 - Milestone 2.3 (ML): Real SentenceTransformer Embedding Model Tests.

Rules:
- Marked @pytest.mark.ml.
- Reuses the already-loaded model singleton; NEVER downloads weights.
- Skips clearly if model weights are unavailable.
- Thresholds for ranking assertions were written BEFORE running (do NOT tune post-hoc).
"""

import numpy as np
import pytest

from app.services.screening_service import screening_service


def _cosine(a, b) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


@pytest.fixture(scope="module")
def loaded_model():
    if screening_service.model is None:
        pytest.skip("Real sentence-transformers model is not loaded locally; skipping without downloading.")
    return screening_service.model


@pytest.mark.ml
class TestRealEmbeddingModel:
    def test_shape_unit_norm_and_determinism(self, loaded_model):
        v1 = screening_service.generate_embedding("Python FastAPI PostgreSQL backend engineer")
        v2 = screening_service.generate_embedding("Python FastAPI PostgreSQL backend engineer")
        assert len(v1) == 384
        assert abs(float(np.linalg.norm(v1)) - 1.0) < 1e-5
        assert np.allclose(v1, v2, atol=1e-6)

    def test_report_max_seq_length(self, loaded_model):
        max_len = loaded_model.max_seq_length
        print(f"model.max_seq_length = {max_len}")
        assert isinstance(max_len, int) and max_len > 0

    def test_truncation_past_2000_chars_produces_identical_vectors_def_032(self, loaded_model):
        # Single paragraph (no "\n\n") enters screening_service.py:93 branch: `self.model.encode(text[:2000])`.
        # Prefix length = 2000 chars of 'a'. Everything after index 2000 is silently discarded before encoding.
        prefix = "python backend fastapi postgresql " * 60  # 34 * 60 = 2040 chars
        assert len(prefix) >= 2000
        text_a = prefix[:2000] + " restaurant chef french cuisine pastry baking"
        text_b = prefix[:2000] + " astrophysics quantum gravity black holes"
        va = screening_service.generate_embedding(text_a)
        vb = screening_service.generate_embedding(text_b)
        assert np.allclose(va, vb, atol=1e-6)

    def test_semantic_ranking_properties(self, loaded_model):
        # Pre-committed thresholds (written BEFORE first run; do NOT tune after seeing results):
        # - sim(JD, python_resume) > sim(JD, java_resume) > sim(JD, cooking_resume)
        # - sim(JD, python_resume) - sim(JD, cooking_resume) > 0.25
        # - sim(JD, python_resume) - sim(JD, java_resume) > 0.05
        jd = "Python backend developer with FastAPI and PostgreSQL"
        python_resume = "Senior Python backend developer experienced in FastAPI REST APIs and PostgreSQL databases."
        java_resume = "Senior Java backend developer experienced in Spring Boot microservices and MySQL databases."
        cooking_resume = "Head chef experienced in French cuisine, pastry baking, knife skills, and restaurant kitchen management."

        v_jd = screening_service.generate_embedding(jd)
        s_py = _cosine(v_jd, screening_service.generate_embedding(python_resume))
        s_java = _cosine(v_jd, screening_service.generate_embedding(java_resume))
        s_cook = _cosine(v_jd, screening_service.generate_embedding(cooking_resume))
        print(f"sims: python={s_py:.4f}, java={s_java:.4f}, cooking={s_cook:.4f}")

        assert s_py > s_java > s_cook
        assert (s_py - s_cook) > 0.25
        assert (s_py - s_java) > 0.05

    @pytest.mark.parametrize("text", [
        "Développeur Python backend avec expérience FastAPI et PostgreSQL",
        "🚀🐍🔥💻🎯",
    ])
    def test_non_english_and_emoji_only_return_unit_norm_vectors(self, loaded_model, text):
        vec = screening_service.generate_embedding(text)
        assert len(vec) == 384
        assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-5
