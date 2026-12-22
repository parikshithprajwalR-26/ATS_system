from pydantic import BaseModel, field_validator
from typing import Optional
import datetime
import re

class UserSignUp(BaseModel):
    name: str
    email: str
    password: str
    role: Optional[str] = "candidate"

    @field_validator("email")
    def validate_email_format(cls, v: str) -> str:
        clean = (v or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", clean):
            raise ValueError("Please provide a valid email address.")
        return clean

class UserLogin(BaseModel):
    email: str
    password: str

    @field_validator("email")
    def validate_email_format(cls, v: str) -> str:
        return (v or "").strip().lower()

class UserProfile(BaseModel):
    id: int
    name: str
    email: str
    role: str
    headline: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    bio: Optional[str] = None
    skills: Optional[list] = []
    experience_years: Optional[float] = 0.0
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None
    created_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True

class UserProfileUpdate(BaseModel):
    name: Optional[str] = None
    headline: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    bio: Optional[str] = None
    skills: Optional[list] = None
    experience_years: Optional[float] = None
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None

class AuthResponse(BaseModel):
    status: str = "success"
    message: str = "Authenticated successfully"
    user: UserProfile
    token: str
