from typing import List, Optional, Dict, Any
from pydantic import BaseModel
import datetime

class ResumeCreate(BaseModel):
    candidate_name: Optional[str] = "Unknown Candidate"
    email: Optional[str] = None
    phone: Optional[str] = None
    skills: List[str] = []
    experience_years: float = 0.0
    raw_text: str
    extracted_data: Optional[Dict[str, Any]] = {}

class ResumeSchema(ResumeCreate):
    id: int
    created_at: Optional[datetime.datetime] = None
    profile_updated: Optional[bool] = False
    updated_profile: Optional[Dict[str, Any]] = None

    class Config:
        from_attributes = True
