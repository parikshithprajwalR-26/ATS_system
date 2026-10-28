import re
import logging
from typing import Dict, Any, List, Tuple

logger = logging.getLogger(__name__)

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
    r"ignore\s+(?:all\s+|previous\s+)?instructions",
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
        filename_lower = filename.lower()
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
        
        if not text:
            try:
                text = content_bytes.decode("utf-8")
            except Exception:
                text = content_bytes.decode("latin-1", errors="ignore")

        return text.replace('\x00', '')

    def parse_resume(self, text: str) -> Dict[str, Any]:
        """Gap 8: Structured Resume Information Extraction Pipeline"""
        text = (text or "").replace('\x00', '')
        tampering_flags, authenticity_score = self.detect_adversarial_tampering(text)

        email = self._extract_email(text)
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
            "authenticity_score": authenticity_score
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
            line_clean = line.strip().lower()
            if any(k in line_clean for k in ["education", "academic qualification", "degree", "university", "college"]):
                current_sec = "education"
            elif any(k in line_clean for k in ["experience", "work history", "employment", "professional background"]):
                current_sec = "experience"
            elif any(k in line_clean for k in ["project", "key projects", "technical projects"]):
                current_sec = "projects"
            elif any(k in line_clean for k in ["skill", "technical competencies", "technologies", "tech stack"]):
                current_sec = "skills"
            elif any(k in line_clean for k in ["certification", "licenses", "courses", "credentials"]):
                current_sec = "certifications"
            elif any(k in line_clean for k in ["language", "languages spoken", "fluency"]):
                current_sec = "languages"
            else:
                sections[current_sec] += line + "\n"

        return {k: v.strip() for k, v in sections.items()}

    def _extract_education(self, text: str, edu_section: str) -> Dict[str, Any]:
        """Gap 8: Extract Education Level & Degree Details"""
        content = (edu_section + " " + text).lower()
        highest_degree = "Bachelor's"
        degree_level = 3
        
        for deg, lvl in DEGREE_LEVELS.items():
            if re.search(r'\b' + re.escape(deg) + r'\b', content):
                if lvl > degree_level:
                    degree_level = lvl
                    highest_degree = deg.capitalize()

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
        match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', text)
        return match.group(0) if match else "candidate@example.com"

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
            pattern = r'\b' + re.escape(raw_alias) + r'\b'
            for sentence in sentences:
                if re.search(pattern, sentence, re.IGNORECASE):
                    if canon_name not in found_skills:
                        found_skills[canon_name] = sentence[:180]

        return list(found_skills.keys()), found_skills

    def _extract_experience(self, text: str) -> float:
        match = re.search(r'(\d+)\+?\s*(?:-\s*\d+\s*)?(?:years?|yrs?)\b', text, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass
        return 3.0

    def detect_adversarial_tampering(self, text: str) -> Tuple[List[str], float]:
        tampering_flags = []
        authenticity_score = 100.0

        for pattern in ADVERSARIAL_INJECTION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                tampering_flags.append(f"Prompt injection signature detected: '{pattern}'")
                authenticity_score -= 40.0

        words = [w.lower() for w in re.findall(r'\b\w+\b', text)]
        if words:
            from collections import Counter
            counts = Counter(words)
            for word, freq in counts.items():
                if len(word) > 3 and freq > 25 and word not in ["with", "experience", "development", "project", "using"]:
                    tampering_flags.append(f"Abnormal keyword repetition: '{word}' repeated {freq} times.")
                    authenticity_score -= 15.0

        if re.search(r'[\u200B-\u200D\uFEFF]', text):
            tampering_flags.append("Zero-width hidden unicode characters detected.")
            authenticity_score -= 25.0

        authenticity_score = max(0.0, min(100.0, authenticity_score))
        return tampering_flags, round(authenticity_score, 1)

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
