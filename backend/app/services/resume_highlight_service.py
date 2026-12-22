import re
import html
from typing import List, Dict, Any, Tuple, Optional

class ResumeHighlightService:
    """
    Intelligent In-App Resume Highlight Service.
    Transforms raw resume text into evidence-grounded, XSS-safe highlighted HTML,
    categorizing:
    - Matched Skills (Green)
    - Quantified Metrics & Scale Impact (Cyan)
    - Academic Qualifications & Degrees (Purple)
    - Additional Discovered Skills (Teal)
    """

    METRIC_PATTERNS = [
        # Percentages (e.g. 45%, 99.9%, 100%)
        r"\b\d+(?:\.\d+)?%(?!\w)",
        # Years of experience (e.g. 5+ years, 3 yrs, 8 months)
        r"\b\d+(?:\.\d+)?\+?\s*(?:years?|yrs?|months?)\b",
        # Monetary scale (e.g. $1.5M, $500K, $200,000)
        r"\$(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)[kKmMbB]?\b",
        # Numeric performance gains (e.g. increased by 30%, reduced latency by 4x)
        r"\b(?:increased|decreased|improved|reduced|optimized|boosted|accelerated|scaled)\s+(?:by\s+)?(?:\d+(?:\.\d+)?%|\d+x)(?!\w)",
        # Team leadership & scale (e.g. team of 8, managed 15 engineers)
        r"\b(?:team\s+of\s+\d+|managed\s+\d+\s+engineers|led\s+\d+\s+developers)\b",
        # High scale throughput metrics (e.g. 10M requests, 50k users)
        r"\b\d+(?:\.\d+)?[kKmMbB]?\+?\s*(?:requests|users|queries|transactions|endpoints|microservices|rps|qps)\b"
    ]

    EDUCATION_PATTERNS = [
        r"\b(?:B\.?Tech|B\.?E\.?|B\.?S\.?|B\.?Sc|Bachelor(?:\s+of\s+[A-Za-z]+)?)\b",
        r"\b(?:M\.?Tech|M\.?S\.?|M\.?Sc|Master(?:\s+of\s+[A-Za-z]+)?|MBA)\b",
        r"\b(?:Ph\.?D\.?|Doctorate)\b",
        r"\b(?:Computer\s+Science|Information\s+Technology|Software\s+Engineering|Data\s+Science|Artificial\s+Intelligence)\b",
        r"\b(?:Certified\s+Kubernetes\s+Administrator|AWS\s+Certified|GCP\s+Certified|Azure\s+Certified)\b"
    ]

    SECTION_HEADERS = [
        "EXPERIENCE", "WORK EXPERIENCE", "EMPLOYMENT HISTORY", "PROFESSIONAL EXPERIENCE",
        "EDUCATION", "ACADEMIC BACKGROUND",
        "SKILLS", "TECHNICAL SKILLS", "CORE COMPETENCIES", "TECHNOLOGIES",
        "PROJECTS", "PERSONAL PROJECTS", "KEY PROJECTS",
        "CERTIFICATIONS", "LICENSES & CERTIFICATIONS", "HONORS & AWARDS",
        "SUMMARY", "PROFESSIONAL SUMMARY", "PROFILE", "ABOUT ME"
    ]

    def generate_highlights(
        self,
        raw_text: str,
        matched_skills: List[str],
        missing_skills: List[str],
        all_candidate_skills: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        if not raw_text:
            return {
                "highlighted_html": "<p class='text-muted'>No resume text available.</p>",
                "metrics_detected": [],
                "counts": {"matched": 0, "missing": len(missing_skills or []), "metrics": 0, "education": 0, "other_skills": 0},
                "matched_skills": matched_skills or [],
                "missing_skills": missing_skills or []
            }

        all_candidate_skills = all_candidate_skills or []
        matched_set = {s.strip().lower() for s in (matched_skills or []) if s.strip()}
        other_skills = [s for s in all_candidate_skills if s.strip().lower() not in matched_set]

        # Spans collection: list of tuples (start, end, category, label, metadata)
        spans: List[Tuple[int, int, str, str, str]] = []

        # 1. Detect Matched Skills (Highest priority)
        for skill in (matched_skills or []):
            if not skill or len(skill.strip()) < 2:
                continue
            skill_clean = skill.strip()
            pattern = rf"(?<!\w){re.escape(skill_clean)}(?!\w)"
            try:
                for match in re.finditer(pattern, raw_text, re.IGNORECASE):
                    spans.append((match.start(), match.end(), "matched", "Matched Skill", skill_clean))
            except Exception:
                continue

        # 2. Detect Quantified Metrics
        detected_metrics_list = []
        for pat in self.METRIC_PATTERNS:
            try:
                for match in re.finditer(pat, raw_text, re.IGNORECASE):
                    matched_substr = match.group(0).strip()
                    spans.append((match.start(), match.end(), "metric", "Quantified Metric", matched_substr))
                    if matched_substr not in detected_metrics_list:
                        detected_metrics_list.append(matched_substr)
            except Exception:
                continue

        # 3. Detect Academic / Education
        for pat in self.EDUCATION_PATTERNS:
            try:
                for match in re.finditer(pat, raw_text, re.IGNORECASE):
                    spans.append((match.start(), match.end(), "education", "Academic Credential", match.group(0).strip()))
            except Exception:
                continue

        # 4. Detect other candidate skills
        for skill in other_skills:
            if not skill or len(skill.strip()) < 2:
                continue
            skill_clean = skill.strip()
            pattern = rf"(?<!\w){re.escape(skill_clean)}(?!\w)"
            try:
                for match in re.finditer(pattern, raw_text, re.IGNORECASE):
                    spans.append((match.start(), match.end(), "other_skill", "Candidate Skill", skill_clean))
            except Exception:
                continue

        # Sort spans: prioritize start position; for ties, longest match first; category priority
        cat_priority = {"matched": 0, "metric": 1, "education": 2, "other_skill": 3}
        spans.sort(key=lambda x: (x[0], cat_priority.get(x[2], 99), -(x[1] - x[0])))

        # Filter overlapping spans (Greedy non-overlapping selection)
        non_overlapping: List[Tuple[int, int, str, str, str]] = []
        last_end = 0
        for start, end, cat, label, meta in spans:
            if start >= last_end:
                non_overlapping.append((start, end, cat, label, meta))
                last_end = end

        # Construct highlighted HTML
        html_chunks = []
        curr_idx = 0
        category_counts = {"matched": 0, "metric": 0, "education": 0, "other_skill": 0}

        for start, end, cat, label, meta in non_overlapping:
            # Unmatched text chunk before this span
            if start > curr_idx:
                unmatched_part = raw_text[curr_idx:start]
                html_chunks.append(html.escape(unmatched_part))

            # Highlighted span
            matched_slice = raw_text[start:end]
            safe_slice = html.escape(matched_slice)
            safe_meta = html.escape(meta)
            safe_label = html.escape(label)

            category_counts[cat] = category_counts.get(cat, 0) + 1

            if cat == "matched":
                tag = f'<mark class="resume-hl-item resume-hl-matched" data-type="matched" data-skill="{safe_meta.lower()}" title="{safe_label}: {safe_meta}"><i class="fa-solid fa-check me-1"></i>{safe_slice}</mark>'
            elif cat == "metric":
                tag = f'<mark class="resume-hl-item resume-hl-metric" data-type="metric" title="{safe_label}: {safe_meta}"><i class="fa-solid fa-arrow-trend-up me-1"></i>{safe_slice}</mark>'
            elif cat == "education":
                tag = f'<mark class="resume-hl-item resume-hl-edu" data-type="education" title="{safe_label}: {safe_meta}"><i class="fa-solid fa-graduation-cap me-1"></i>{safe_slice}</mark>'
            else:
                tag = f'<mark class="resume-hl-item resume-hl-other-skill" data-type="other_skill" data-skill="{safe_meta.lower()}" title="{safe_label}: {safe_meta}">{safe_slice}</mark>'

            html_chunks.append(tag)
            curr_idx = end

        # Trailing text
        if curr_idx < len(raw_text):
            html_chunks.append(html.escape(raw_text[curr_idx:]))

        full_highlighted = "".join(html_chunks)

        # Format paragraphs and section headers cleanly
        lines = full_highlighted.splitlines()
        formatted_lines = []
        for line in lines:
            line_stripped = line.strip()
            # Check if this line looks like a major section header
            clean_plain = re.sub(r"<[^>]+>", "", line_stripped).strip().upper()
            if clean_plain in self.SECTION_HEADERS or (clean_plain.endswith(":") and clean_plain[:-1] in self.SECTION_HEADERS):
                formatted_lines.append(f'<div class="resume-section-heading mt-4 mb-2 pb-1 border-bottom"><i class="fa-solid fa-bookmark me-2 text-primary-blue"></i><strong>{line_stripped}</strong></div>')
            elif not line_stripped:
                formatted_lines.append('<div class="resume-empty-line"></div>')
            else:
                formatted_lines.append(f'<div class="resume-text-line">{line}</div>')

        final_html = "\n".join(formatted_lines)

        return {
            "highlighted_html": final_html,
            "metrics_detected": detected_metrics_list[:12],
            "counts": {
                "matched": category_counts["matched"],
                "missing": len(missing_skills or []),
                "metrics": category_counts["metric"],
                "education": category_counts["education"],
                "other_skills": category_counts["other_skill"]
            },
            "matched_skills": matched_skills or [],
            "missing_skills": missing_skills or []
        }

resume_highlight_service = ResumeHighlightService()
