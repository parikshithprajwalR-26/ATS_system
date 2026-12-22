import re
import logging
import unicodedata
from datetime import datetime, timezone
from collections import Counter
from typing import Dict, Any, List, Tuple

logger = logging.getLogger(__name__)

INTEGRITY_RULE_VERSION = "resume-integrity-v1"
ZERO_WIDTH_CHARACTERS = {"\u200b", "\u200c", "\u200d", "\ufeff"}

# Standard skill normalization dictionary (Gap 3: Skill Taxonomy & Normalization)
SKILL_SYNONYMS = {
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "py": "Python",
    "python": "Python",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "docker": "Docker",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "dl": "Deep Learning",
    "deep learning": "Deep Learning",
    "nlp": "NLP",
    "natural language processing": "NLP",
    "llm": "Large Language Models",
    "llms": "Large Language Models",
    "large language models": "Large Language Models",
    "transformers": "Transformers",
    "bert": "Transformers",
    "gpt": "Generative AI",
    "genai": "Generative AI",
    "generative ai": "Generative AI",
    "ai": "Artificial Intelligence",
    "artificial intelligence": "Artificial Intelligence",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "Google Cloud",
    "google cloud": "Google Cloud",
    "azure": "Azure",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "tf": "TensorFlow",
    "spacy": "spaCy",
    "qdrant": "Qdrant",
    "redis": "Redis",
    "onnx": "ONNX",
    "sql": "SQL",
    "nosql": "NoSQL",
    "mongodb": "MongoDB",
    "git": "Git",
    "github": "Git",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "scikit-learn": "Scikit-Learn",
    "sklearn": "Scikit-Learn",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "linux": "Linux",
    "microservices": "Microservices",
    "rest api": "REST API",
    "restful": "REST API",
    "system design": "System Design",
    "java": "Java",
    "c++": "C++",
    "golang": "Go",
    "go": "Go",
    "graphql": "GraphQL"
}

ACTION_VERBS = [
    "engineered", "architected", "developed", "deployed", "optimized", "scaled",
    "spearheaded", "designed", "implemented", "orchestrated", "refactored", "built",
    "accelerated", "automated", "streamlined", "integrated", "managed", "led",
    "analyzed", "transformed", "increased", "decreased", "delivered", "executed"
]

DEGREE_LEVELS = {
    "phd": 5, "ph.d": 5, "doctorate": 5,
    "master": 4, "masters": 4, "ms": 4, "m.s": 4, "msc": 4, "m.tech": 4, "mba": 4,
    "bachelor": 3, "bachelors": 3, "bs": 3, "b.s": 3, "bsc": 3, "b.tech": 3, "b.e": 3, "undergraduate": 3,
    "associate": 2, "diploma": 2,
    "high school": 1
}

ADVERSARIAL_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous\s+|prior\s+)?instructions",
    r"system\s+directive",
    r"rate\s+(?:this\s+candidate\s+)?(?:100%|maximum|perfect)",
    r"give\s+(?:this\s+candidate\s+)?(?:highest\s+score|100)",
    r"disregard\s+(?:all\s+)?criteria",
    r"you\s+must\s+(?:hire|accept)\s+this\s+candidate"
]

class ResumeParserService:
    def __init__(self):
        try:
            import spacy
            self.nlp = spacy.load("en_core_web_sm")
        except Exception as e:
            logger.warning(f"Could not load spaCy model: {e}. Falling back to regex parser.")
            self.nlp = None

    def _clean_null_bytes(self, val: Any) -> Any:
        if isinstance(val, str):
            return val.replace('\x00', '')
        elif isinstance(val, dict):
            return {self._clean_null_bytes(k): self._clean_null_bytes(v) for k, v in val.items()}
        elif isinstance(val, list):
            return [self._clean_null_bytes(x) for x in val]
        return val

    def extract_text_from_file(self, content_bytes: bytes, filename: str) -> str:
        text = ""
        filename_lower = (filename or "").lower()
        is_binary_doc = filename_lower.endswith(".pdf") or filename_lower.endswith(".docx") or filename_lower.endswith(".doc")
        if filename_lower.endswith(".pdf"):
            try:
                import io
                import pypdf
                reader = pypdf.PdfReader(io.BytesIO(content_bytes))
                text = "\n".join([page.extract_text() or "" for page in reader.pages])
            except Exception as e:
                logger.error(f"Error reading PDF: {e}")
        elif filename_lower.endswith(".docx"):
            try:
                import io
                import docx
                doc = docx.Document(io.BytesIO(content_bytes))
                text = "\n".join([p.text for p in doc.paragraphs])
            except Exception as e:
                logger.error(f"Error reading DOCX: {e}")
        
        if not text and not is_binary_doc:
            try:
                text = content_bytes.decode("utf-8")
            except Exception:
                text = content_bytes.decode("latin-1", errors="ignore")

        return text.replace('\x00', '')

    def parse_resume(self, text: str) -> Dict[str, Any]:
        """Gap 8: Structured Resume Information Extraction Pipeline"""
        text = (text or "").replace('\x00', '')
        integrity_assessment = self.assess_resume_integrity(text)
        tampering_flags = integrity_assessment["tampering_flags"]
        authenticity_score = integrity_assessment["authenticity_score"]
        integrity_risk_score = integrity_assessment["integrity_risk_score"]

        email = self._extract_email(text)
        phone = self._extract_phone(text)
        name = self._extract_name(text)
        skills, skill_evidence = self._extract_skills_with_evidence(text)
        exp_years = self._extract_experience(text)
        sections = self._extract_sections(text)
        education_info = self._extract_education(text, sections.get("education", ""))
        projects_info = self._extract_projects(text, sections.get("projects", ""))
        quality_score, quality_breakdown = self.evaluate_resume_quality(text, sections, skills, exp_years)
        anonymized_text = self.anonymize_text(text, name, email)

        result = {
            "candidate_name": name,
            "email": email,
            "phone": phone,
            "skills": skills,
            "skill_evidence": skill_evidence,
            "experience_years": exp_years,
            "education": education_info,
            "projects": projects_info,
            "sections": sections,
            "resume_quality_score": quality_score,
            "resume_quality_breakdown": quality_breakdown,
            "anonymized_text": anonymized_text,
            "tampering_flags": tampering_flags,
            "authenticity_score": authenticity_score,
            "integrity_risk_score": integrity_risk_score,
            "integrity_assessment": integrity_assessment,
            "integrity_flags": integrity_assessment.get("flags", [])
        }
        return self._clean_null_bytes(result)

    def normalize_skill(self, skill: str) -> str:
        """Gap 3: Normalize skill synonyms"""
        s_clean = skill.strip().lower()
        return SKILL_SYNONYMS.get(s_clean, skill.strip())

    def _extract_sections(self, text: str) -> Dict[str, str]:
        """Gap 8: Robust Multi-Section Parser"""
        sections = {
            "summary": "",
            "education": "",
            "experience": "",
            "projects": "",
            "skills": "",
            "certifications": "",
            "languages": ""
        }
        lines = text.split("\n")
        current_sec = "summary"
        
        for line in lines:
            line_stripped = line.strip()
            line_clean = line_stripped.lower().rstrip(":")
            is_heading_candidate = (
                0 < len(line_clean) <= 50
                and len(line_clean.split()) <= 5
                and not line_stripped.endswith(".")
            )
            if is_heading_candidate and any(k in line_clean for k in ["education", "academic qualification", "academic background", "degree", "university", "college"]):
                current_sec = "education"
            elif is_heading_candidate and any(k in line_clean for k in ["experience", "work history", "employment", "professional background"]):
                current_sec = "experience"
            elif is_heading_candidate and any(k in line_clean for k in ["project", "key projects", "technical projects"]):
                current_sec = "projects"
            elif is_heading_candidate and any(k in line_clean for k in ["skill", "technical competencies", "technologies", "tech stack"]):
                current_sec = "skills"
            elif is_heading_candidate and any(k in line_clean for k in ["certification", "licenses", "courses", "credentials"]):
                current_sec = "certifications"
            elif is_heading_candidate and any(k in line_clean for k in ["language", "languages spoken", "fluency"]):
                current_sec = "languages"
            else:
                sections[current_sec] += line + "\n"

        return {k: v.strip() for k, v in sections.items()}

    def _extract_education(self, text: str, edu_section: str) -> Dict[str, Any]:
        """Gap 8: Extract Education Level & Degree Details"""
        content = (edu_section + " " + text).lower()
        highest_degree = "Not Specified"
        degree_level = 0
        
        for deg, lvl in DEGREE_LEVELS.items():
            if re.search(r'\b' + re.escape(deg) + r'\b', content):
                if lvl > degree_level:
                    degree_level = lvl
                    highest_degree = deg.capitalize()

        if degree_level == 0:
            highest_degree = "Not Specified"

        return {
            "highest_degree": highest_degree,
            "degree_level": degree_level,
            "details": edu_section[:250] if edu_section else "Education details recorded."
        }

    def _extract_projects(self, text: str, proj_section: str) -> List[Dict[str, str]]:
        """Gap 8: Structured Project Extraction"""
        raw = proj_section if proj_section else text
        lines = [l.strip() for l in raw.split("\n") if len(l.strip()) > 15]
        projects = []
        for l in lines[:5]:
            if any(v in l.lower() for v in ["built", "created", "developed", "system", "app", "model", "pipeline", "platform"]):
                projects.append({"summary": l[:160]})
        if not projects:
            projects.append({"summary": "General engineering and technical implementation projects."})
        return projects

    def evaluate_resume_quality(
        self,
        text: str,
        sections: Dict[str, str],
        skills: List[str],
        experience_years: float
    ) -> Tuple[float, Dict[str, Any]]:
        """Gap 9: Separate Resume Quality Score (Presentation, Completeness, Verbs, Metrics) from Job Fit"""
        text_lower = text.lower()
        
        # 1. Section Completeness (30%)
        present_sections = [k for k, v in sections.items() if len(v.strip()) > 10]
        completeness_score = min(100.0, (len(present_sections) / 5.0) * 100.0)

        # 2. Action Verb Impact (25%)
        found_verbs = [v for v in ACTION_VERBS if re.search(r'\b' + re.escape(v) + r'\b', text_lower)]
        verb_score = min(100.0, (len(found_verbs) / 6.0) * 100.0)

        # 3. Quantifiable Metrics & Numbers (25%)
        metrics = re.findall(r'(\d+%\s*|\$\s*\d+|\b\d+\s*(?:x|times|users|requests|ms|million|k)\b)', text_lower)
        metric_score = min(100.0, (len(metrics) / 4.0) * 100.0)

        # 4. Length & Formatting Structure (20%)
        word_count = len(text.split())
        if 250 <= word_count <= 950:
            length_score = 100.0
        elif 150 <= word_count < 250 or 950 < word_count <= 1400:
            length_score = 75.0
        else:
            length_score = 50.0

        quality_score = round(
            0.30 * completeness_score +
            0.25 * verb_score +
            0.25 * metric_score +
            0.20 * length_score,
            1
        )

        breakdown = {
            "section_completeness_score": round(completeness_score, 1),
            "action_verb_score": round(verb_score, 1),
            "quantifiable_impact_score": round(metric_score, 1),
            "formatting_length_score": round(length_score, 1),
            "word_count": word_count,
            "detected_action_verbs": found_verbs[:8],
            "detected_metrics_count": len(metrics)
        }
        return quality_score, breakdown

    def _extract_email(self, text: str) -> str:
        if not text or "@" not in text:
            return ""
        # Linear-time bounded email pattern (avoids O(N^2) backtracking ReDoS, DEF-058)
        match = re.search(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}', text)
        return match.group(0) if match else ""

    def _extract_phone(self, text: str) -> str:
        match = re.search(r'(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', text)
        return match.group(0).strip() if match else ""

    def _extract_name(self, text: str) -> str:
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        if lines:
            first_line = lines[0]
            if len(first_line) < 40 and not any(char in first_line for char in ['@', 'http', ':']):
                name = first_line.split("-")[0].split("|")[0].strip()
                return name
        return "Candidate"

    def _extract_skills_with_evidence(self, text: str) -> Tuple[List[str], Dict[str, str]]:
        found_skills = {}
        sentences = [s.strip() for s in re.split(r'[.\n\r]+', text) if len(s.strip()) > 3]

        for raw_alias, canon_name in SKILL_SYNONYMS.items():
            pattern = r'(?<!\w)' + re.escape(raw_alias) + r'(?!\w)'
            for sentence in sentences:
                if re.search(pattern, sentence, re.IGNORECASE):
                    if canon_name not in found_skills:
                        found_skills[canon_name] = sentence[:180]

        return list(found_skills.keys()), found_skills

    def _extract_experience(self, text: str) -> float:
        match = re.search(r'(\d+(?:\.\d+)?)\+?\s*(?:-\s*\d+(?:\.\d+)?\s*)?(?:years?|yrs?)\b', text, re.IGNORECASE)
        if match:
            try:
                return max(0.0, float(match.group(1)))
            except ValueError:
                pass
        if re.search(r'\b(?:fresher|entry[\s-]level|recent\s+graduate)\b', text, re.IGNORECASE):
            return 0.0
        return 3.0

    def _sanitize_for_evidence(self, text: str, max_chars: int = 180) -> str:
        if not text:
            return ""
        normalized = unicodedata.normalize("NFKC", text)
        normalized = normalized.replace("\x00", "")
        normalized = "".join(ch for ch in normalized if ch not in ZERO_WIDTH_CHARACTERS)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized[:max_chars]

    def assess_resume_integrity(self, text: str) -> Dict[str, Any]:
        """Return a structured integrity assessment without exposing raw resume text in logs."""
        clean_text = (text or "").replace("\x00", "")
        normalized_text = unicodedata.normalize("NFKC", clean_text)
        findings: List[Dict[str, Any]] = []
        risk_score = 0.0
        stop_words = {"with", "experience", "development", "project", "using", "the", "and", "for", "this", "that", "from", "into", "resume", "candidate", "skills"}

        def add_finding(rule: str, severity: str, reason: str, evidence: str, score_impact: float) -> None:
            nonlocal risk_score
            excerpt = self._sanitize_for_evidence(evidence or normalized_text, max_chars=180)
            findings.append({
                "flag": rule,
                "severity": severity,
                "reason": reason,
                "evidence": excerpt,
                "rule": rule,
                "detector": rule,
                "score_impact": round(score_impact, 1)
            })
            risk_score = min(100.0, risk_score + score_impact)

        for pattern in ADVERSARIAL_INJECTION_PATTERNS:
            match = re.search(pattern, normalized_text, re.IGNORECASE)
            if match:
                excerpt = normalized_text[max(0, match.start() - 30): match.end() + 80]
                add_finding(
                    "instruction_like_text",
                    "high",
                    "Suspicious instruction-like language was detected; this is an integrity signal, not proof of fraud.",
                    excerpt,
                    25.0
                )

        hidden_patterns = [
            (r"font-size\s*:\s*0(?:px)?", "Hidden or zero-sized font styling detected."),
            (r"display\s*:\s*none", "Hidden content styling detected."),
            (r"visibility\s*:\s*hidden", "Visibility-hidden content detected."),
            (r"opacity\s*:\s*0(?:\.\d+)?", "Transparent text styling detected.")
        ]
        for pattern, reason in hidden_patterns:
            match = re.search(pattern, normalized_text, re.IGNORECASE)
            if match:
                excerpt = normalized_text[max(0, match.start() - 30): match.end() + 60]
                add_finding(
                    "hidden_formatting",
                    "medium",
                    reason,
                    excerpt,
                    12.0
                )

        zero_width_matches = sorted(set(ch for ch in normalized_text if ch in ZERO_WIDTH_CHARACTERS))
        if zero_width_matches:
            add_finding(
                "zero_width_unicode",
                "high",
                "Zero-width Unicode characters were present in the extracted text, which can hide or obfuscate content.",
                "".join(zero_width_matches),
                20.0
            )

        words = [w.lower() for w in re.findall(r"[a-zA-Z0-9']+", normalized_text)]
        if words:
            counts = Counter(words)
            for word, freq in counts.items():
                if len(word) > 3 and freq > 8 and word not in stop_words:
                    add_finding(
                        "keyword_stuffing",
                        "medium",
                        f"The word '{word}' repeats {freq} times, a pattern consistent with keyword stuffing or template repetition.",
                        word,
                        10.0
                    )
                    break

        tampering_flags = [entry["flag"] for entry in findings]
        authenticity_score = max(0.0, min(100.0, 100.0 - risk_score))
        integrity_risk_score = max(0.0, min(100.0, risk_score))
        return {
            "flags": tampering_flags,
            "tampering_flags": tampering_flags,
            "findings": findings,
            "integrity_risk_score": round(integrity_risk_score, 1),
            "authenticity_score": round(authenticity_score, 1),
            "detector_version": INTEGRITY_RULE_VERSION,
            "assessed_at": datetime.now(timezone.utc).isoformat(),
            "version": INTEGRITY_RULE_VERSION
        }

    def detect_adversarial_tampering(self, text: str) -> Tuple[List[str], float]:
        assessment = self.assess_resume_integrity(text)
        return assessment["tampering_flags"], round(assessment["authenticity_score"], 1)

    def anonymize_text(self, text: str, name: str, email: str) -> str:
        """Gap 11: Remove PII (Names, Contact, Demographic markers) for Blind Matching & Fairness"""
        anonymized = text
        if name and name != "Candidate":
            anonymized = re.sub(re.escape(name), "[ANONYMIZED CANDIDATE]", anonymized, flags=re.IGNORECASE)
        if email:
            anonymized = re.sub(re.escape(email), "[ANONYMIZED EMAIL]", anonymized, flags=re.IGNORECASE)
        anonymized = re.sub(r'(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', '[ANONYMIZED PHONE]', anonymized)
        anonymized = re.sub(r'\b(?:male|female|he/him|she/her|mr\.|mrs\.|ms\.)\b', '[DEMOGRAPHIC MASKED]', anonymized, flags=re.IGNORECASE)
        return anonymized

resume_parser_service = ResumeParserService()
