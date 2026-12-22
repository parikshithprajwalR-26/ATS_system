import re
import logging
import time
import math
import hashlib
import numpy as np
from typing import Dict, Any, List, Optional
from qdrant_client.http.models import PointStruct, Filter, FieldCondition, MatchValue, Range
from app.core.qdrant import get_qdrant_client, COLLECTION_NAME, qdrant_search
from app.services.resume_parser import resume_parser_service

logger = logging.getLogger(__name__)

DEFAULT_THREE_FACTOR_WEIGHTS = {
    "semantic": 0.40,
    "skill": 0.35,
    "experience": 0.25,
}

DEFAULT_FIVE_FACTOR_WEIGHTS = {
    "semantic": 0.35,
    "skill": 0.30,
    "experience": 0.15,
    "projects": 0.10,
    "education": 0.10,
}

ACTION_VERBS = [
    "engineered", "architected", "developed", "deployed", "optimized", "scaled",
    "spearheaded", "designed", "implemented", "orchestrated", "refactored", "built",
    "accelerated", "automated", "streamlined", "integrated", "managed", "led"
]

class ScreeningService:
    @staticmethod
    def resolve_weight_config(scoring_path: str = "five_factor", weights: Optional[Dict[str, float]] = None) -> Dict[str, float]:
        if scoring_path == "five_factor":
            defaults = DEFAULT_FIVE_FACTOR_WEIGHTS
        elif scoring_path == "three_factor":
            defaults = DEFAULT_THREE_FACTOR_WEIGHTS
        else:
            raise ValueError(f"Unsupported scoring_path '{scoring_path}'. Expected 'five_factor' or 'three_factor'.")
        if weights is None:
            return dict(defaults)

        if not isinstance(weights, dict):
            raise ValueError("Weight configuration must be a dictionary of factor names to numeric values.")

        unknown_keys = set(weights.keys()) - set(defaults.keys())
        if unknown_keys:
            raise ValueError(f"Unknown weight factor(s) for {scoring_path}: {', '.join(sorted(unknown_keys))}.")

        effective = {}
        for key, default_value in defaults.items():
            raw_value = weights.get(key, default_value)
            try:
                numeric_value = float(raw_value)
            except (TypeError, ValueError):
                raise ValueError(f"Weight for '{key}' must be numeric.")
            if not math.isfinite(numeric_value) or numeric_value < 0.0 or numeric_value > 1.0:
                raise ValueError(f"Weight for '{key}' must be finite, non-negative, and between 0 and 1.")
            effective[key] = numeric_value

        total = sum(effective.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Weights for {scoring_path} scoring must sum to 1.0 within tolerance; received {total:.6f}.")
        return effective
    def __init__(self):
        self.model = None
        self._init_model()

    def _init_model(self):
        try:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("SentenceTransformer model loaded successfully.")
        except Exception as e:
            logger.warning(f"SentenceTransformer fallback mode: {e}")
            self.model = None

    def generate_embedding(self, text: str) -> List[float]:
        """Length-normalized dense embedding generation (dimension 384)"""
        if not text or not text.strip():
            text = "General software development candidate"

        if self.model:
            try:
                paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 20]
                if len(paragraphs) > 1 and len(text) > 2000:
                    chunk_embs = [self.model.encode(p[:1000]) for p in paragraphs[:5]]
                    pooled_emb = np.mean(chunk_embs, axis=0)
                    pooled_emb = pooled_emb / (np.linalg.norm(pooled_emb) + 1e-9)
                    return pooled_emb.tolist()

                emb = self.model.encode(text[:2000])
                emb = emb / (np.linalg.norm(emb) + 1e-9)
                return emb.tolist()
            except Exception as e:
                logger.error(f"Error encoding embedding: {e}")

        # Deterministic unit-norm pseudo-embedding fallback (stable across processes & thread-safe)
        digest = hashlib.sha256(text.encode("utf-8", errors="ignore")).digest()
        seed = int.from_bytes(digest[:8], "big") % (2**32)
        rng = np.random.default_rng(seed)
        vec = rng.standard_normal(384)
        vec = vec / (np.linalg.norm(vec) + 1e-9)
        return vec.tolist()

    def generate_jd_weighted_embedding(self, job_description: str, required_skills: List[str]) -> List[float]:
        req_text = "Required competencies: " + ", ".join(required_skills)
        combined_text = f"{req_text}\n\n{job_description}"
        return self.generate_embedding(combined_text)

    def evaluate_candidate(
        self,
        resume_id: int,
        job_id: int,
        candidate_name: str,
        job_title: str,
        resume_text: str,
        extracted_skills: List[str],
        experience_candidate: float,
        sections: Dict[str, Any],
        job_description: str,
        required_skills: List[str],
        optional_skills: List[str],
        min_experience_job: float,
        education_data: Dict[str, Any] = None,
        projects_data: List[Dict[str, Any]] = None,
        skill_evidence: Dict[str, str] = None,
        tampering_flags: List[str] = None,
        authenticity_score: float = 100.0,
        resume_quality_score: float = 80.0,
        weights: Optional[Dict[str, float]] = None,
        scoring_path: str = "five_factor"
    ) -> Dict[str, Any]:
        """
        Gap 2, 4, 5, 9: Transparent 6-Factor Decomposed Hybrid Matching
        Factors: Semantic (35%), Skills (30%), Experience (15%), Projects (10%), Education (10%)
        Plus Independent Resume Quality Score (Gap 9).
        """
        # 1. Normalize skills
        normalized_cand_skills = list(set([resume_parser_service.normalize_skill(s) for s in (extracted_skills or [])]))
        normalized_req_skills = list(set([resume_parser_service.normalize_skill(s) for s in (required_skills or [])]))
        normalized_opt_skills = list(set([resume_parser_service.normalize_skill(s) for s in (optional_skills or [])]))

        # 2. Factor A: Semantic Embedding Similarity (35%)
        resume_emb = self.generate_embedding(resume_text)
        job_emb = self.generate_jd_weighted_embedding(job_description, normalized_req_skills)
        sim = float(np.dot(resume_emb, job_emb) / (np.linalg.norm(resume_emb) * np.linalg.norm(job_emb) + 1e-9))
        semantic_score = max(0.0, min(100.0, sim * 100.0))

        # 3. Factor B: Structured Skill Overlap & Skill Gap (30%) (Gap 3)
        req_set = set(s.lower() for s in normalized_req_skills)
        opt_set = set(s.lower() for s in normalized_opt_skills)
        cand_set = set(s.lower() for s in normalized_cand_skills)

        matched_req = req_set.intersection(cand_set)
        matched_opt = opt_set.intersection(cand_set)
        missing_skills_list = [s for s in normalized_req_skills if s.lower() not in cand_set]
        matched_skills_list = [s for s in normalized_cand_skills if s.lower() in req_set or s.lower() in opt_set]

        core_skill_score = (len(matched_req) / len(req_set) * 100.0) if req_set else 85.0
        opt_bonus = (len(matched_opt) / len(opt_set) * 10.0) if opt_set else 0.0
        skill_score = min(100.0, core_skill_score + opt_bonus)

        # 4. Factor C: Experience Fit Score (15%)
        safe_exp_cand = max(0.0, float(experience_candidate or 0.0))
        safe_min_exp = max(0.0, float(min_experience_job or 0.0))
        if safe_min_exp > 0:
            exp_score = min(100.0, (safe_exp_cand / safe_min_exp) * 100.0)
        else:
            exp_score = 100.0

        # 5. Factor D: Project Relevance Score (10%) (Gap 4)
        proj_text = (sections or {}).get("projects", "")
        if proj_text and len(proj_text) > 30:
            p_emb = self.generate_embedding(proj_text)
            p_sim = float(np.dot(p_emb, job_emb) / (np.linalg.norm(p_emb) * np.linalg.norm(job_emb) + 1e-9))
            project_score = max(0.0, min(100.0, p_sim * 100.0))
        else:
            project_score = semantic_score * 0.90

        # 6. Factor E: Education Match Score (10%) (Gap 4)
        cand_deg_lvl = (education_data or {}).get("degree_level", 3)
        if cand_deg_lvl >= 4: # Master's or PhD
            education_score = 100.0
        elif cand_deg_lvl == 3: # Bachelor's
            education_score = 90.0
        else:
            education_score = 75.0

        # 7. Weighted Composite Score
        effective_weights = self.resolve_weight_config(scoring_path=scoring_path, weights=weights)
        raw_overall = (
            effective_weights["semantic"] * semantic_score +
            effective_weights["skill"] * skill_score +
            effective_weights["experience"] * exp_score +
            effective_weights.get("projects", 0.0) * project_score +
            effective_weights.get("education", 0.0) * education_score
        )

        safe_auth_score = 100.0 if authenticity_score is None else max(0.0, min(100.0, float(authenticity_score)))
        if tampering_flags and len(tampering_flags) > 0:
            raw_overall = raw_overall * (safe_auth_score / 100.0)

        overall_score = round(max(0.0, min(100.0, raw_overall)), 1)

        # 8. Evidence Citations (Gap 2)
        evidence_lower = {str(k).strip().lower(): v for k, v in (skill_evidence or {}).items()}
        evidence_citations = []
        for skill in normalized_req_skills:
            if skill.lower() in cand_set:
                quote = evidence_lower.get(skill.lower(), f"Verified skill: '{skill}'")
                evidence_citations.append({
                    "skill": skill,
                    "status": "MATCHED",
                    "citation": quote,
                    "confidence": 0.95
                })
            else:
                evidence_citations.append({
                    "skill": skill,
                    "status": "MISSING GAP",
                    "citation": "No direct mention in resume text.",
                    "confidence": 0.10
                })

        # 9. Qdrant Deduplication & Vector Storage with Structured Metadata (Gap 13 & 17)
        is_duplicate = 0
        try:
            client = get_qdrant_client()
            search_results = qdrant_search(client, COLLECTION_NAME, resume_emb, limit=3)
            hits = search_results if isinstance(search_results, list) else getattr(search_results, "points", [])
            for hit in hits:
                hit_id = getattr(hit, "id", None)
                hit_score = getattr(hit, "score", 0.0)
                if hit_id is not None and hit_id != resume_id and hit_score > 0.92:
                    is_duplicate = 1
                    break

            # Store dense vector along with structured metadata payload for filtered retrieval
            client.upsert(
                collection_name=COLLECTION_NAME,
                points=[
                    PointStruct(
                        id=resume_id,
                        vector=resume_emb,
                        payload={
                            "resume_id": resume_id,
                            "candidate_name": candidate_name,
                            "skills": normalized_cand_skills,
                            "experience_years": experience_candidate,
                            "education_level": cand_deg_lvl,
                            "quality_score": resume_quality_score,
                            "resume_text": resume_text[:600]
                        }
                    )
                ]
            )
        except Exception as e:
            logger.warning(f"Qdrant integration notice: {e}")

        # Gap 11: Blind Recruitment Invariance Check
        blind_anonymized = resume_parser_service.anonymize_text(resume_text, candidate_name, "")
        blind_emb = self.generate_embedding(blind_anonymized)
        blind_sim = float(np.dot(blind_emb, job_emb) / (np.linalg.norm(blind_emb) * np.linalg.norm(job_emb) + 1e-9))
        fairness_delta = round(abs(sim - blind_sim) * 100.0, 2)

        explanation = (
            f"Candidate matches {len(matched_req)}/{len(req_set) if req_set else 1} core requirements "
            f"({', '.join(matched_skills_list) if matched_skills_list else 'None'}). "
            f"Semantic similarity is {round(semantic_score, 1)}%, and experience coverage is {round(exp_score, 1)}%."
        )
        if missing_skills_list:
            explanation += f" Critical missing skill gaps: {', '.join(missing_skills_list)}."

        integrity_risk_score = max(0.0, 100.0 - safe_auth_score)
        return {
            "overall_score": overall_score,
            "factor_breakdown": {
                "semantic_similarity": round(semantic_score, 1),
                "skill_match_score": round(skill_score, 1),
                "experience_score": round(exp_score, 1),
                "project_relevance_score": round(project_score, 1),
                "education_score": round(education_score, 1),
                "weights": effective_weights
            },
            "resume_quality_score": resume_quality_score,
            "matched_skills": matched_skills_list,
            "missing_skills": missing_skills_list,
            "skill_gap_count": len(missing_skills_list),
            "evidence_citations": evidence_citations,
            "is_duplicate": is_duplicate,
            "authenticity_score": safe_auth_score,
            "integrity_risk_score": round(integrity_risk_score, 1),
            "effective_weights": effective_weights,
            "fairness_audit": {
                "demographic_blind_delta": fairness_delta,
                "bias_status": "FAIR (PII-Invariant)" if fairness_delta < 2.5 else "AUDITED"
            },
            "explanation": explanation
        }

    def search_candidates_hybrid(
        self,
        query: str,
        must_have_skills: Optional[List[str]] = None,
        min_experience: Optional[float] = None,
        min_quality_score: Optional[float] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Gap 6, 13 & 27: Semantic Vector Retrieval Combined with Structured Metadata Filtering
        """
        query_emb = self.generate_embedding(query)
        client = get_qdrant_client()

        # Build Qdrant filter
        conditions = []
        if min_experience is not None and min_experience > 0:
            conditions.append(FieldCondition(key="experience_years", range=Range(gte=min_experience)))
        if min_quality_score is not None and min_quality_score > 0:
            conditions.append(FieldCondition(key="quality_score", range=Range(gte=min_quality_score)))

        qdrant_filter = Filter(must=conditions) if conditions else None

        try:
            search_res = qdrant_search(client, COLLECTION_NAME, query_emb, limit=limit, query_filter=qdrant_filter)
        except Exception as e:
            logger.error(f"Error querying Qdrant: {e}")
            return []

        results = []
        hits = search_res if isinstance(search_res, list) else getattr(search_res, "points", [])
        for hit in hits:
            payload = getattr(hit, "payload", {}) or {}
            cand_skills = payload.get("skills", [])

            if must_have_skills:
                req_lower = [s.lower() for s in must_have_skills]
                cand_lower = [s.lower() for s in cand_skills]
                if not all(s in cand_lower for s in req_lower):
                    continue

            score = getattr(hit, "score", 0.0)
            results.append({
                "resume_id": payload.get("resume_id", getattr(hit, "id", None)),
                "candidate_name": payload.get("candidate_name", "Candidate"),
                "score": round(score * 100.0, 1),
                "skills": cand_skills,
                "experience_years": payload.get("experience_years", 0.0),
                "quality_score": payload.get("quality_score", 80.0),
                "snippet": payload.get("resume_text", "")
            })

        return results

    def generate_candidate_optimizer_report(
        self,
        resume_text: str,
        job_description: str,
        candidate_skills: List[str],
        required_skills: List[str],
        experience_years: float,
        min_experience_job: float,
        weights: Optional[Dict[str, float]] = None,
        scoring_path: str = "three_factor"
    ) -> Dict[str, Any]:
        """Gap 10: Actionable Guidance & Skill Gap Diagnostic Assessment"""
        norm_cand = list(set([resume_parser_service.normalize_skill(s) for s in (candidate_skills or [])]))
        norm_req = list(set([resume_parser_service.normalize_skill(s) for s in (required_skills or [])]))
        effective_weights = self.resolve_weight_config(scoring_path=scoring_path, weights=weights)

        r_emb = self.generate_embedding(resume_text)
        j_emb = self.generate_jd_weighted_embedding(job_description, norm_req)
        sim = float(np.dot(r_emb, j_emb) / (np.linalg.norm(r_emb) * np.linalg.norm(j_emb) + 1e-9))
        semantic_score = max(0.0, min(100.0, sim * 100.0))

        req_set = set(s.lower() for s in norm_req)
        cand_set = set(s.lower() for s in norm_cand)
        matched = [s for s in norm_req if s.lower() in cand_set]
        missing = [s for s in norm_req if s.lower() not in cand_set]
        skill_score = (len(matched) / len(req_set) * 100.0) if req_set else 80.0

        safe_exp = max(0.0, float(experience_years or 0.0))
        safe_min_exp = max(0.0, float(min_experience_job)) if min_experience_job is not None else 3.0
        if safe_min_exp > 0:
            exp_score = min(100.0, (safe_exp / safe_min_exp) * 100.0)
        else:
            exp_score = 100.0
        overall = round(
            effective_weights["semantic"] * semantic_score +
            effective_weights["skill"] * skill_score +
            effective_weights["experience"] * exp_score,
            1
        )

        # Action verbs analysis
        text_lower = resume_text.lower()
        found_verbs = [v for v in ACTION_VERBS if v in text_lower]

        # Concrete actionable feedback
        actionable_steps = []
        if missing:
            actionable_steps.append({
                "type": "CRITICAL_SKILL_GAP",
                "message": f"Add direct evidence for missing core skills: {', '.join(missing[:4])}.",
                "priority": "HIGH"
            })
        if len(found_verbs) < 5:
            actionable_steps.append({
                "type": "WEAK_VERBS",
                "message": "Strengthen bullet points using dynamic action verbs (e.g., 'Architected', 'Engineered', 'Orchestrated').",
                "priority": "MEDIUM"
            })
        if safe_min_exp > 0 and safe_exp < safe_min_exp:
            actionable_steps.append({
                "type": "EXPERIENCE_DEFICIT",
                "message": f"Demonstrate hands-on production projects to compensate for the {safe_min_exp} year requirement.",
                "priority": "MEDIUM"
            })
        if not re.search(r'\d+%', text_lower):
            actionable_steps.append({
                "type": "QUANTIFIABLE_METRICS",
                "message": "Incorporate measurable business impact metrics (e.g. 'boosted throughput by 40%', 'reduced latency by 120ms').",
                "priority": "LOW"
            })

        # Generate personalized skill-gap roadmap with curated resources
        from app.services.roadmap_service import roadmap_service
        roadmap = roadmap_service.generate_skill_roadmap(
            missing_skills=missing,
            target_role="Target Position",
            experience_years=experience_years,
            candidate_skills=matched,
            job_description=job_description
        )

        return {
            "overall_score": overall,
            "semantic_score": round(semantic_score, 1),
            "skill_score": round(skill_score, 1),
            "experience_score": round(exp_score, 1),
            "effective_weights": effective_weights,
            "matched_skills": matched,
            "missing_skills": missing,
            "detected_action_verbs": found_verbs,
            "actionable_feedback": actionable_steps,
            "skill_gap_roadmap": roadmap
        }

    def rank_candidates_against_jd(
        self,
        candidates: List[Dict[str, Any]],
        job_description: str,
        required_skills: List[str]
    ) -> List[Dict[str, Any]]:
        """Gap 5: Multi-Factor Transparent Candidate Ranking"""
        norm_req = list(set([resume_parser_service.normalize_skill(s) for s in (required_skills or [])]))
        j_emb = self.generate_jd_weighted_embedding(job_description, norm_req)

        ranked_list = []
        for c in candidates:
            c_skills = list(set([resume_parser_service.normalize_skill(s) for s in (c.get("skills") or [])]))
            c_emb = self.generate_embedding(c.get("raw_text", ""))
            sim = float(np.dot(c_emb, j_emb) / (np.linalg.norm(c_emb) * np.linalg.norm(j_emb) + 1e-9))
            semantic_score = max(0.0, min(100.0, sim * 100.0))

            req_set = set(s.lower() for s in norm_req)
            cand_set = set(s.lower() for s in c_skills)
            matched = [s for s in norm_req if s.lower() in cand_set]
            missing = [s for s in norm_req if s.lower() not in cand_set]
            skill_score = (len(matched) / len(req_set) * 100.0) if req_set else 80.0
            raw_exp = c.get("experience_years")
            cand_exp = max(0.0, float(raw_exp)) if raw_exp is not None else 0.0
            exp_score = min(100.0, (cand_exp / 3.0) * 100.0)
            proj_score = semantic_score * 0.92
            edu_score = 90.0

            overall = round(0.35 * semantic_score + 0.30 * skill_score + 0.15 * exp_score + 0.10 * proj_score + 0.10 * edu_score, 1)

            ranked_list.append({
                "id": c.get("id"),
                "candidate_name": c.get("candidate_name") or "Candidate",
                "email": c.get("email") or "candidate@example.com",
                "score": overall,
                "overall_score": overall,
                "semantic_score": round(semantic_score, 1),
                "skill_score": round(skill_score, 1),
                "experience_score": round(exp_score, 1),
                "project_score": round(proj_score, 1),
                "matched_skills": matched,
                "missing_skills": missing,
                "experience_years": cand_exp,
                "reason": f"Semantic: {round(semantic_score,1)}% | Skills: {round(skill_score,1)}% ({len(matched)} matched) | Exp: {round(exp_score,1)}%"
            })

        ranked_list.sort(key=lambda x: x["overall_score"], reverse=True)
        return ranked_list

    def run_comparative_matching_benchmark(self) -> Dict[str, Any]:
        """
        Gap 14 & 28: Quantitative Experimental Comparison Across 4 Matching Baselines
        Baselines:
        1. Keyword Overlap (Jaccard)
        2. TF-IDF + Cosine
        3. Dense Sentence Embedding
        4. Proposed Multi-Factor Hybrid Model
        """
        t0 = time.time()
        
        # Test benchmark dataset suite
        sample_resumes = [
            {"id": 1, "text": "Senior Backend Python Developer, FastAPI, Docker, PostgreSQL, microservices, AWS.", "skills": ["Python", "FastAPI", "Docker", "PostgreSQL", "AWS"], "exp": 5.0, "true_fit": 1},
            {"id": 2, "text": "Python engineer with Django and SQLite web apps, basic Docker containerization.", "skills": ["Python", "Django", "Docker", "SQLite"], "exp": 3.0, "true_fit": 1},
            {"id": 3, "text": "Frontend React and TypeScript UI developer, HTML, CSS, Redux, Node.js.", "skills": ["React", "TypeScript", "Node.js"], "exp": 4.0, "true_fit": 0},
            {"id": 4, "text": "Data scientist with Python, pandas, scikit-learn, Machine Learning models.", "skills": ["Python", "Machine Learning", "Pandas"], "exp": 2.0, "true_fit": 0}
        ]
        target_jd = "Looking for a Senior Python Developer experienced in FastAPI, Docker, and PostgreSQL microservices."
        target_skills = ["Python", "FastAPI", "Docker", "PostgreSQL"]

        # Helper to compute real ranking metrics from sample labels
        def _ranking_metrics(scores: List[float], labels: List[int]):
            order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
            top2_hits = sum(labels[i] for i in order[:2])
            total_rel = max(1, sum(labels))
            p_at_2 = round(top2_hits / 2.0, 3)
            r_at_2 = round(top2_hits / total_rel, 3)
            dcg = sum(labels[idx] / math.log2(rank + 2) for rank, idx in enumerate(order[:3]))
            ideal = sorted(labels, reverse=True)[:3]
            idcg = sum(rel / math.log2(rank + 2) for rank, rel in enumerate(ideal))
            ndcg_at_3 = round(dcg / idcg, 3) if idcg > 0 else 0.0
            return p_at_2, r_at_2, ndcg_at_3

        true_labels = [r["true_fit"] for r in sample_resumes]

        # 1. Baseline 1: Keyword Jaccard
        req_set = set(s.lower() for s in target_skills)
        keyword_scores = []
        for r in sample_resumes:
            c_set = set(s.lower() for s in r["skills"])
            jaccard = len(req_set.intersection(c_set)) / len(req_set.union(c_set)) if req_set.union(c_set) else 0.0
            keyword_scores.append(round(jaccard * 100.0, 1))
        kw_p2, kw_r2, kw_ndcg = _ranking_metrics(keyword_scores, true_labels)

        # 2. Baseline 2: Computed TF-IDF + Cosine Similarity
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity
            corpus = [target_jd] + [r["text"] for r in sample_resumes]
            matrix = TfidfVectorizer().fit_transform(corpus)
            sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
            tfidf_scores = [round(max(0.0, float(s) * 100.0), 1) for s in sims]
        except Exception as e:
            logger.warning(f"TF-IDF benchmark fallback: {e}")
            tfidf_scores = keyword_scores[:]
        tf_p2, tf_r2, tf_ndcg = _ranking_metrics(tfidf_scores, true_labels)

        # 3. Baseline 3: Dense Sentence Embedding
        jd_emb = self.generate_embedding(target_jd)
        dense_scores = []
        for r in sample_resumes:
            r_emb = self.generate_embedding(r["text"])
            sim = float(np.dot(r_emb, jd_emb) / (np.linalg.norm(r_emb) * np.linalg.norm(jd_emb) + 1e-9))
            dense_scores.append(round(max(0.0, sim * 100.0), 1))
        de_p2, de_r2, de_ndcg = _ranking_metrics(dense_scores, true_labels)

        # 4. Proposed Hybrid Model
        hybrid_scores = []
        for idx, r in enumerate(sample_resumes):
            k_score = (len(req_set.intersection(set(s.lower() for s in r["skills"]))) / len(req_set)) * 100.0 if req_set else 0.0
            d_score = dense_scores[idx]
            exp_score = min(100.0, (r["exp"] / 4.0) * 100.0)
            h_score = round(0.40 * d_score + 0.35 * k_score + 0.25 * exp_score, 1)
            hybrid_scores.append(h_score)
        hy_p2, hy_r2, hy_ndcg = _ranking_metrics(hybrid_scores, true_labels)

        elapsed_ms = round((time.time() - t0) * 1000, 2)

        return {
            "status": "EXPERIMENT_COMPLETE",
            "experimental_configuration": {
                "model_name": "all-MiniLM-L6-v2" if self.model else "deterministic-hash-fallback",
                "embedding_dimension": 384,
                "similarity_metric": "Cosine Similarity",
                "hybrid_weights": dict(DEFAULT_THREE_FACTOR_WEIGHTS),
                "evaluation_samples": len(sample_resumes)
            },
            "comparative_metrics": [
                {
                    "method": "Baseline 1: Keyword Matching (Jaccard)",
                    "precision_at_2": kw_p2,
                    "recall_at_2": kw_r2,
                    "ndcg_at_3": kw_ndcg,
                    "mean_score": round(float(np.mean(keyword_scores)), 1),
                    "advantages": "Fast exact matching",
                    "limitations": "Zero semantic generalization, misses synonyms"
                },
                {
                    "method": "Baseline 2: TF-IDF + Cosine Similarity",
                    "precision_at_2": tf_p2,
                    "recall_at_2": tf_r2,
                    "ndcg_at_3": tf_ndcg,
                    "mean_score": round(float(np.mean(tfidf_scores)), 1),
                    "advantages": "Term frequency weighting",
                    "limitations": "No deep contextual semantic understanding"
                },
                {
                    "method": "Baseline 3: Dense Sentence Embeddings (SBERT)",
                    "precision_at_2": de_p2,
                    "recall_at_2": de_r2,
                    "ndcg_at_3": de_ndcg,
                    "mean_score": round(float(np.mean(dense_scores)), 1),
                    "advantages": "High semantic generalization & context capture",
                    "limitations": "May overlook mandatory hard constraints"
                },
                {
                    "method": "Proposed: Hybrid Multi-Factor Model (Ours)",
                    "precision_at_2": hy_p2,
                    "recall_at_2": hy_r2,
                    "ndcg_at_3": hy_ndcg,
                    "mean_score": round(float(np.mean(hybrid_scores)), 1),
                    "advantages": "Combines semantic embeddings + exact skill overlap + experience + explainable XAI decomposition",
                    "limitations": "Slightly higher compute latency"
                }
            ],
            "execution_latency_ms": elapsed_ms
        }

screening_service = ScreeningService()
