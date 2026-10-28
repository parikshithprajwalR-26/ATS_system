import logging
from typing import Dict, Any, List

logger = logging.getLogger(__name__)

class RecruiterIntelligenceService:
    def generate_executive_summary(
        self,
        candidate_name: str,
        job_title: str,
        overall_score: float,
        matched_skills: List[str],
        missing_skills: List[str],
        experience_years: float,
        quality_score: float = 80.0
    ) -> Dict[str, Any]:
        """
        Gap 2 & Gap 12: Generates an executive candidate summary & human-in-the-loop decision recommendation.
        """
        if overall_score >= 80:
            recommendation = "STRONGLY SHORTLIST"
            badge_color = "success"
            summary = (
                f"{candidate_name} is a top-tier candidate for {job_title} with an impressive {overall_score}% ATS match score "
                f"(Resume Quality: {quality_score}%). Demonstrates core proficiency in {', '.join(matched_skills[:4]) or 'required tech stack'} "
                f"and meets experience thresholds ({experience_years} yrs)."
            )
            next_steps = ["Schedule Technical Screening Interview", "Send Automated Assessment Link"]
        elif overall_score >= 60:
            recommendation = "RECOMMENDED FOR REVIEW"
            badge_color = "info"
            summary = (
                f"{candidate_name} shows good potential for {job_title} ({overall_score}% ATS match, Quality: {quality_score}%). "
                f"Solid overlap in {', '.join(matched_skills[:3]) or 'skills'}, but has skill gaps in {', '.join(missing_skills[:2]) or 'additional frameworks'}."
            )
            next_steps = ["Review Experience Portfolio / GitHub", "Conduct Initial Recruiter Screening Call"]
        else:
            recommendation = "LOW MATCH"
            badge_color = "secondary"
            summary = (
                f"{candidate_name} scored {overall_score}% for {job_title}. Significant skill gaps detected in {', '.join(missing_skills[:3]) or 'required areas'}."
            )
            next_steps = ["Keep on file in talent pool for future roles", "Send polite feedback email"]

        return {
            "recommendation": recommendation,
            "badge_color": badge_color,
            "executive_summary": summary,
            "next_steps": next_steps,
            "human_in_the_loop_notice": "AI outputs serve as decision support. Final hiring decisions require human recruiter verification."
        }

    def record_human_decision(
        self,
        evaluation_id: int,
        recruiter_name: str,
        decision: str, # 'SHORTLIST', 'INTERVIEW', 'REJECT', 'OFFER'
        recruiter_notes: str
    ) -> Dict[str, Any]:
        """Gap 12: Human-in-the-Loop Decision Recording & Audit Trail"""
        return {
            "evaluation_id": evaluation_id,
            "recruiter_name": recruiter_name or "Lead Recruiter",
            "decision": decision,
            "recruiter_notes": recruiter_notes,
            "status": "HUMAN_DECISION_RECORDED"
        }

    def generate_personalized_email(
        self,
        candidate_name: str,
        candidate_email: str,
        job_title: str,
        overall_score: float,
        matched_skills: List[str],
        email_type: str = "shortlist"
    ) -> Dict[str, str]:
        c_email = candidate_email or "candidate@example.com"
        if email_type.lower() == "shortlist" or overall_score >= 65:
            subject = f"Interview Invitation: {job_title} Role - Automated Resume Screening"
            body = (
                f"Dear {candidate_name},\n\n"
                f"Thank you for your interest in the {job_title} position. Our AI screening system evaluated your resume "
                f"and identified strong technical alignment ({overall_score}% ATS match score) with key expertise in "
                f"{', '.join(matched_skills[:4]) or 'the required stack'}.\n\n"
                f"We would love to invite you to an initial 30-minute interview with our hiring team. "
                f"Please let us know your availability over the upcoming week.\n\n"
                f"Best regards,\n"
                f"Hiring Team | Automated Resume Screening"
            )
        else:
            subject = f"Update regarding your application for {job_title}"
            body = (
                f"Dear {candidate_name},\n\n"
                f"Thank you for taking the time to apply for the {job_title} position. "
                f"We received many qualified applications, and after evaluating your profile against our current position requirements, "
                f"we have decided to proceed with candidates whose skills align more closely with our immediate needs.\n\n"
                f"We will keep your resume in our database for future opportunities that match your background.\n\n"
                f"Best regards,\n"
                f"Talent Acquisition | Automated Resume Screening"
            )

        return {
            "to_email": c_email,
            "subject": subject,
            "body": body
        }

recruiter_intelligence_service = RecruiterIntelligenceService()
