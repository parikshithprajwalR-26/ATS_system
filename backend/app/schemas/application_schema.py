from typing import List, Optional, Dict, Any
from pydantic import BaseModel, field_validator
import datetime

VALID_STATUSES = ["applied", "assessment", "interview", "offer", "rejected"]

class ApplicationBase(BaseModel):
    company_name: str
    job_title: str
    location: Optional[str] = "Remote"
    job_url: Optional[str] = None
    salary: Optional[str] = None
    status: Optional[str] = "applied"
    applied_date: Optional[datetime.datetime] = None
    interview_date: Optional[datetime.datetime] = None
    interview_type: Optional[str] = None
    notes: Optional[str] = None
    reminder_task: Optional[str] = None
    reminder_date: Optional[datetime.datetime] = None

    @field_validator("status")
    def validate_status(cls, v: Optional[str]) -> str:
        s = (v or "applied").strip().lower()
        if s not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{v}'. Must be one of {VALID_STATUSES}")
        return s

    @field_validator("applied_date", "interview_date", "reminder_date", mode="after")
    def validate_naive_datetime(cls, v: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
        if v is not None and v.tzinfo is not None:
            return v.replace(tzinfo=None)
        return v

class ApplicationCreate(ApplicationBase):
    user_email: Optional[str] = None

class ApplicationUpdate(BaseModel):
    company_name: Optional[str] = None
    job_title: Optional[str] = None
    location: Optional[str] = None
    job_url: Optional[str] = None
    salary: Optional[str] = None
    status: Optional[str] = None
    applied_date: Optional[datetime.datetime] = None
    interview_date: Optional[datetime.datetime] = None
    interview_type: Optional[str] = None
    notes: Optional[str] = None
    reminder_task: Optional[str] = None
    reminder_date: Optional[datetime.datetime] = None
    status_note: Optional[str] = None  # Optional note when updating status

    @field_validator("applied_date", "interview_date", "reminder_date", mode="after")
    def validate_naive_datetime(cls, v: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
        if v is not None and v.tzinfo is not None:
            return v.replace(tzinfo=None)
        return v

    @field_validator("status")
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip().lower()
        if s not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{v}'. Must be one of {VALID_STATUSES}")
        return s

class ApplicationStatusChange(BaseModel):
    status: str
    note: Optional[str] = None

    @field_validator("status")
    def validate_status(cls, v: str) -> str:
        s = v.strip().lower()
        if s not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{v}'. Must be one of {VALID_STATUSES}")
        return s

class ApplicationNotesUpdate(BaseModel):
    notes: Optional[str] = None

class TimelineEvent(BaseModel):
    status: str
    timestamp: str
    note: Optional[str] = None

class ApplicationSchema(ApplicationBase):
    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    reminder_completed: int = 0
    status_history: List[Dict[str, Any]] = []
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True

class ApplicationStatsResponse(BaseModel):
    total_applications: int
    stage_counts: Dict[str, int]
    upcoming_interviews: List[Dict[str, Any]]
    pending_reminders: List[Dict[str, Any]]
    latest_update: Optional[str] = None
