import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship
from app.core.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), default="candidate")  # "candidate" or "recruiter"
    headline = Column(String(255), nullable=True)
    company = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    location = Column(String(255), nullable=True)
    bio = Column(Text, nullable=True)
    skills = Column(JSON, default=list)
    experience_years = Column(Float, default=0.0)
    linkedin_url = Column(String(255), nullable=True)
    github_url = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class JobPosting(Base):
    __tablename__ = "job_postings"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    department = Column(String(100), nullable=True)
    description = Column(Text, nullable=False)
    required_skills = Column(JSON, default=list)
    optional_skills = Column(JSON, default=list)
    min_experience_years = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    evaluations = relationship("ScreeningEvaluation", back_populates="job", cascade="all, delete-orphan")

class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True, index=True)
    candidate_name = Column(String(255), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    skills = Column(JSON, default=list)
    experience_years = Column(Float, default=0.0)
    raw_text = Column(Text, nullable=False)
    extracted_data = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    evaluations = relationship("ScreeningEvaluation", back_populates="resume", cascade="all, delete-orphan")

class ScreeningEvaluation(Base):
    __tablename__ = "screening_evaluations"

    id = Column(Integer, primary_key=True, index=True)
    resume_id = Column(Integer, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(Integer, ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=True)
    
    candidate_name = Column(String(255), nullable=True)
    job_title = Column(String(255), nullable=True)
    
    overall_score = Column(Float, nullable=False)
    semantic_similarity = Column(Float, nullable=False)
    skill_match_score = Column(Float, nullable=False)
    experience_score = Column(Float, nullable=False)
    authenticity_score = Column(Float, nullable=True, default=100.0)
    integrity_risk_score = Column(Float, nullable=True, default=0.0)
    integrity_flags = Column(JSON, default=list)
    integrity_assessment = Column(JSON, default=dict)
    integrity_assessed_at = Column(DateTime, nullable=True)
    integrity_detector_version = Column(String(64), nullable=True)
    
    matched_skills = Column(JSON, default=list)
    missing_skills = Column(JSON, default=list)
    is_duplicate = Column(Integer, default=0)
    eval_type = Column(String(50), default="recruiter_screening", server_default="recruiter_screening", nullable=False)
    explanation = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    resume = relationship("Resume", back_populates="evaluations")
    job = relationship("JobPosting", back_populates="evaluations")

class JobApplication(Base):
    __tablename__ = "job_applications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    user_email = Column(String(255), nullable=True, index=True)
    
    company_name = Column(String(255), nullable=False)
    job_title = Column(String(255), nullable=False)
    location = Column(String(255), nullable=True, default="Remote")
    job_url = Column(String(500), nullable=True)
    salary = Column(String(100), nullable=True)
    
    # Stages: applied, assessment, interview, offer, rejected
    status = Column(String(50), nullable=False, default="applied")
    applied_date = Column(DateTime, default=datetime.datetime.utcnow)
    
    interview_date = Column(DateTime, nullable=True)
    interview_type = Column(String(100), nullable=True)  # e.g., "Technical Screen", "Hiring Manager", "System Design"
    
    notes = Column(Text, nullable=True)
    
    # Task Reminders
    reminder_task = Column(String(255), nullable=True)
    reminder_date = Column(DateTime, nullable=True)
    reminder_completed = Column(Integer, default=0)  # 0 = pending, 1 = completed
    
    # Timeline History: [{"status": "...", "timestamp": "...", "note": "..."}]
    status_history = Column(JSON, default=list)
    
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    user = relationship("User", backref="applications")


# ---------------------------------------------------------------------------
# Part C — Durable Append-Only Audit Log
# ---------------------------------------------------------------------------
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(100), nullable=False, index=True)
    # Who triggered the event (may be None for anonymous/system actions)
    actor_id = Column(Integer, nullable=True, index=True)
    actor_email = Column(String(255), nullable=True)
    actor_role = Column(String(50), nullable=True)
    # What entity was affected
    entity_type = Column(String(100), nullable=True)  # e.g. "screening_evaluation"
    entity_id = Column(Integer, nullable=True, index=True)
    # Machine-readable event payload; never store raw resume text or passwords
    summary = Column(JSON, default=dict)
    outcome = Column(String(50), nullable=True, default="success")  # "success" | "failed"
    created_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)


# ---------------------------------------------------------------------------
# Part D — Candidate Contestability / Dispute Workflow
# ---------------------------------------------------------------------------
DISPUTE_REASON_CATEGORIES = [
    "omitted_skill",
    "incorrect_experience",
    "parsing_error",
    "inaccurate_evidence",
    "other",
]

DISPUTE_STATUS_TRANSITIONS = {
    "submitted": {"under_review"},
    "under_review": {"resolved", "rejected"},
    "resolved": set(),
    "rejected": set(),
}


class ScreeningDispute(Base):
    __tablename__ = "screening_disputes"

    id = Column(Integer, primary_key=True, index=True)
    evaluation_id = Column(
        Integer,
        ForeignKey("screening_evaluations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_email = Column(String(255), nullable=False, index=True)
    reason_category = Column(String(100), nullable=False)
    explanation = Column(Text, nullable=False)
    # status lifecycle: submitted → under_review → resolved | rejected
    status = Column(String(50), nullable=False, default="submitted", index=True)
    reviewer_response = Column(Text, nullable=True)
    reviewer_id = Column(Integer, nullable=True)
    reviewer_email = Column(String(255), nullable=True)
    submitted_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.datetime.utcnow,
        onupdate=datetime.datetime.utcnow,
    )

    evaluation = relationship("ScreeningEvaluation", backref="disputes")

