from typing import List, Optional
from pydantic import BaseModel
import datetime

class JobCreate(BaseModel):
    title: str
    department: Optional[str] = "General"
    description: str
    required_skills: List[str] = []
    optional_skills: List[str] = []
    min_experience_years: float = 0.0

class JobSchema(JobCreate):
    id: int
    created_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True
