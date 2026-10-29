import datetime
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, delete

from app.core.database import get_db
from app.models.db_models import User, JobPosting, Resume, ScreeningEvaluation, JobApplication
from app.schemas.job_schema import JobSchema, JobCreate
from app.schemas.resume_schema import ResumeSchema
from app.schemas.auth_schema import UserSignUp, UserLogin, UserProfile, UserProfileUpdate, AuthResponse
from app.schemas.application_schema import (
    ApplicationSchema,
    ApplicationCreate,
    ApplicationUpdate,
    ApplicationStatusChange,
    ApplicationNotesUpdate,
    ApplicationStatsResponse
)
from app.services.auth_service import hash_password, verify_password, generate_auth_token, verify_auth_token
from app.services.resume_parser import resume_parser_service
from app.services.screening_service import screening_service
from app.services.job_fetcher_service import live_job_fetcher_service
from app.services.recruiter_intelligence import recruiter_intelligence_service
from app.services.resume_highlight_service import resume_highlight_service
from app.services.roadmap_service import roadmap_service
from app.core.qdrant import get_qdrant_client, COLLECTION_NAME

api_router = APIRouter()


def _parse_weight_config(raw_value: Optional[str], scoring_path: str = "five_factor") -> dict:
    if not raw_value:
        return screening_service.resolve_weight_config(scoring_path=scoring_path)
    try:
        payload = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid weight configuration JSON: {exc.msg}")
    if isinstance(payload, dict) and "weights" in payload:
        raw_weights = payload.get("weights", {})
        scoring_path = payload.get("scoring_path", payload.get("path", scoring_path))
    elif isinstance(payload, dict):
        raw_weights = payload
    else:
        raise HTTPException(status_code=400, detail="Weight configuration must be a JSON object keyed by scoring factors.")
    return screening_service.resolve_weight_config(scoring_path=scoring_path, weights=raw_weights)


@api_router.get("/health")
async def health_check():
    return {"status": "healthy", "service": "ATS ML & Screening API", "version": "3.0-Explainable"}

@api_router.post("/screening/weights/validate")
async def validate_screening_weights(payload: dict):
    scoring_path = str((payload or {}).get("scoring_path") or (payload or {}).get("path") or "five_factor")
    weights = (payload or {}).get("weights") or { }
    try:
        effective_weights = screening_service.resolve_weight_config(scoring_path=scoring_path, weights=weights)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "status": "success",
        "scoring_path": scoring_path,
        "effective_weights": effective_weights,
        "total": round(sum(effective_weights.values()), 6)
    }

@api_router.post("/auth/signup", response_model=AuthResponse)
async def auth_signup(user_in: UserSignUp, db: AsyncSession = Depends(get_db)):
    normalized_email = user_in.email.strip().lower()
    existing = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")
    
    role = "candidate" if (user_in.role or "").strip().lower() == "candidate" else "recruiter"
    pw_hash = hash_password(user_in.password)
    
    new_user = User(
        name=user_in.name.strip(),
        email=normalized_email,
        password_hash=pw_hash,
        role=role
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    
    token = generate_auth_token(new_user.id, new_user.email, new_user.role)
    return AuthResponse(
        status="success",
        message="Account created successfully!",
        user=UserProfile.model_validate(new_user),
        token=token
    )

@api_router.post("/auth/login", response_model=AuthResponse)
async def auth_login(user_in: UserLogin, db: AsyncSession = Depends(get_db)):
    normalized_email = user_in.email.strip().lower()
    query = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    user = query.scalar_one_or_none()
    
    if not user or not verify_password(user_in.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    
    token = generate_auth_token(user.id, user.email, user.role)
    return AuthResponse(
        status="success",
        message="Logged in successfully!",
        user=UserProfile.model_validate(user),
        token=token
    )

@api_router.get("/auth/me")
async def auth_me(token: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    if not token:
        raise HTTPException(status_code=401, detail="Authentication token required.")
    payload = verify_auth_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    
    query = await db.execute(select(User).where(User.id == payload.get("uid")))
    user = query.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")
    
    return {
        "status": "success",
        "user": UserProfile.model_validate(user)
    }

@api_router.get("/auth/profile")
async def get_user_profile(
    email: Optional[str] = None,
    token: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    user = None
    if email:
        clean_email = email.strip().lower()
        query = await db.execute(select(User).where(func.lower(User.email) == clean_email))
        user = query.scalar_one_or_none()
    
    if not user and token:
        payload = verify_auth_token(token)
        if payload and payload.get("uid"):
            query = await db.execute(select(User).where(User.id == payload.get("uid")))
            user = query.scalar_one_or_none()
            
    if not user:
        clean_email = "candidate@ats.ai"
        query = await db.execute(select(User).where(func.lower(User.email) == clean_email))
        user = query.scalar_one_or_none()
        
    if not user:
        raise HTTPException(status_code=404, detail="User profile not found.")
        
    return {
        "status": "success",
        "profile": UserProfile.model_validate(user)
    }

@api_router.put("/auth/profile")
async def update_user_profile(
    profile_in: UserProfileUpdate,
    email: Optional[str] = None,
    token: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    user = None
    if email:
        clean_email = email.strip().lower()
        query = await db.execute(select(User).where(func.lower(User.email) == clean_email))
        user = query.scalar_one_or_none()
        
    if not user and token:
        payload = verify_auth_token(token)
        if payload and payload.get("uid"):
            query = await db.execute(select(User).where(User.id == payload.get("uid")))
            user = query.scalar_one_or_none()
            
    if not user:
        clean_email = "candidate@ats.ai"
        query = await db.execute(select(User).where(func.lower(User.email) == clean_email))
        user = query.scalar_one_or_none()
        
    if not user:
        raise HTTPException(status_code=404, detail="User account not found to update profile.")
        
    # Update provided fields
    if profile_in.name is not None:
        user.name = profile_in.name.strip()
    if profile_in.headline is not None:
        user.headline = profile_in.headline.strip()
    if profile_in.company is not None:
        user.company = profile_in.company.strip()
    if profile_in.phone is not None:
        user.phone = profile_in.phone.strip()
    if profile_in.location is not None:
        user.location = profile_in.location.strip()
    if profile_in.bio is not None:
        user.bio = profile_in.bio.strip()
    if profile_in.skills is not None:
        user.skills = profile_in.skills
    if profile_in.experience_years is not None:
        user.experience_years = float(profile_in.experience_years)
    if profile_in.linkedin_url is not None:
        user.linkedin_url = profile_in.linkedin_url.strip()
    if profile_in.github_url is not None:
        user.github_url = profile_in.github_url.strip()
        
    await db.commit()
    await db.refresh(user)
    
    return {
        "status": "success",
        "message": "User profile updated successfully!",
        "profile": UserProfile.model_validate(user)
    }

@api_router.post("/auth/switch-role")
async def switch_user_role(
    email: str,
    target_role: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    clean_email = (email or "").strip().lower()
    query = await db.execute(select(User).where(func.lower(User.email) == clean_email))
    user = query.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")
        
    if target_role and target_role.lower() in ["candidate", "recruiter"]:
        user.role = target_role.lower()
    else:
        user.role = "recruiter" if user.role == "candidate" else "candidate"
        
    await db.commit()
    await db.refresh(user)
    new_token = generate_auth_token(user.id, user.email, user.role)
    
    return {
        "status": "success",
        "message": f"Role updated to {user.role}",
        "profile": UserProfile.model_validate(user),
        "token": new_token
    }

@api_router.post("/resumes/upload", response_model=ResumeSchema)
async def upload_resume(
    file: UploadFile = File(...),
    candidate_name: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    content = await file.read()
    raw_text = resume_parser_service.extract_text_from_file(content, file.filename)
    parsed = resume_parser_service.parse_resume(raw_text)

    c_name = candidate_name or parsed.get("candidate_name") or "Candidate"

    db_resume = Resume(
        candidate_name=c_name,
        email=parsed.get("email"),
        skills=parsed.get("skills", []),
        experience_years=parsed.get("experience_years", 3.0),
        raw_text=raw_text,
        extracted_data=parsed
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)
    return db_resume

@api_router.get("/jobs/live-discovery")
async def get_live_discovery_jobs(
    source: str = "google",
    query: str = "software engineer",
    limit: int = 15
):
    """
    Fetches real-time live job openings from Google, Amazon, Stripe, GitLab, or Remote Tech.
    """
    result = live_job_fetcher_service.fetch_by_source(source=source, query=query, limit=limit)
    return result

@api_router.get("/jobs", response_model=List[JobSchema])
async def get_jobs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(JobPosting).order_by(JobPosting.id.desc()))
    return result.scalars().all()

@api_router.get("/jobs/with-stats")
async def get_jobs_with_stats(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(JobPosting).order_by(JobPosting.id.desc()))
    jobs = result.scalars().all()

    eval_stats_res = await db.execute(
        select(
            ScreeningEvaluation.job_id,
            func.count(ScreeningEvaluation.id).label("screened_count"),
            func.avg(ScreeningEvaluation.overall_score).label("avg_score")
        ).group_by(ScreeningEvaluation.job_id)
    )
    eval_map = {row.job_id: {"screened_count": row.screened_count, "avg_score": round(row.avg_score or 0.0, 1)} for row in eval_stats_res}

    job_list = []
    for j in jobs:
        st = eval_map.get(j.id, {"screened_count": 0, "avg_score": 0.0})
        job_list.append({
            "id": j.id,
            "title": j.title,
            "department": j.department or "Engineering",
            "description": j.description,
            "required_skills": j.required_skills or [],
            "optional_skills": j.optional_skills or [],
            "min_experience_years": j.min_experience_years or 0.0,
            "screened_count": st["screened_count"],
            "avg_score": st["avg_score"],
            "created_at": j.created_at.strftime("%b %d, %Y") if j.created_at else ""
        })
    return job_list

@api_router.get("/jobs/{job_id}/screenings")
async def get_job_screenings(job_id: int, db: AsyncSession = Depends(get_db)):
    job_res = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
    job = job_res.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job Posting not found")

    evals_res = await db.execute(
        select(ScreeningEvaluation)
        .where(ScreeningEvaluation.job_id == job_id)
        .order_by(ScreeningEvaluation.overall_score.desc())
    )
    evals = evals_res.scalars().all()
    screenings = []
    for ev in evals:
        screenings.append({
            "evaluation_id": ev.id,
            "resume_id": ev.resume_id,
            "job_id": ev.job_id,
            "candidate_name": ev.candidate_name or "Candidate",
            "job_title": ev.job_title or job.title,
            "score": round(ev.overall_score, 1),
            "overall_score": round(ev.overall_score, 1),
            "semantic_similarity": round(ev.semantic_similarity or 0.0, 1),
            "skill_match_score": round(ev.skill_match_score or 0.0, 1),
            "experience_score": round(ev.experience_score or 0.0, 1),
            "is_duplicate": bool(ev.is_duplicate),
            "matched_skills": ev.matched_skills or [],
            "missing_skills": ev.missing_skills or [],
            "explanation": ev.explanation or "",
            "created_at": ev.created_at.strftime("%Y-%m-%d %H:%M") if ev.created_at else "Recent"
        })
    return {
        "job": {
            "id": job.id,
            "title": job.title,
            "department": job.department or "Engineering",
            "description": job.description,
            "required_skills": job.required_skills or [],
            "min_experience_years": job.min_experience_years or 0.0
        },
        "total_screened": len(screenings),
        "screenings": screenings
    }

@api_router.get("/screenings")
async def get_all_screenings(
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_db)
):
    evals_res = await db.execute(
        select(ScreeningEvaluation)
        .order_by(ScreeningEvaluation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    evals = evals_res.scalars().all()
    screenings = []
    for ev in evals:
        screenings.append({
            "evaluation_id": ev.id,
            "resume_id": ev.resume_id,
            "job_id": ev.job_id,
            "candidate_name": ev.candidate_name or "Candidate",
            "job_title": ev.job_title or "Position",
            "score": round(ev.overall_score, 1),
            "overall_score": round(ev.overall_score, 1),
            "semantic_similarity": round(ev.semantic_similarity or 0.0, 1),
            "skill_match_score": round(ev.skill_match_score or 0.0, 1),
            "experience_score": round(ev.experience_score or 0.0, 1),
            "is_duplicate": bool(ev.is_duplicate),
            "matched_skills": ev.matched_skills or [],
            "missing_skills": ev.missing_skills or [],
            "explanation": ev.explanation or "",
            "created_at": ev.created_at.strftime("%Y-%m-%d %H:%M") if ev.created_at else "Recent"
        })
    return {
        "total": len(screenings),
        "screenings": screenings
    }

@api_router.delete("/screenings/clear")
@api_router.post("/screenings/clear")
async def clear_all_screenings(db: AsyncSession = Depends(get_db)):
    """Clear all candidate screening evaluations from the database"""
    result = await db.execute(select(func.count(ScreeningEvaluation.id)))
    count = result.scalar() or 0
    await db.execute(delete(ScreeningEvaluation))
    await db.commit()
    return {
        "status": "success",
        "deleted_count": count,
        "message": f"Successfully cleared {count} candidate screening records."
    }

@api_router.get("/screenings/{evaluation_id}/resume-highlight")
async def get_screening_resume_highlight(
    evaluation_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Returns evidence-grounded, highlighted interactive resume HTML for a screening evaluation.
    Highlights matched skills (green), quantified metrics (cyan), academic credentials (purple),
    and other detected candidate skills (teal).
    """
    ev_res = await db.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == evaluation_id))
    eval_item = ev_res.scalar_one_or_none()
    if not eval_item:
        raise HTTPException(status_code=404, detail="Screening evaluation record not found.")

    res_query = await db.execute(select(Resume).where(Resume.id == eval_item.resume_id))
    resume = res_query.scalar_one_or_none()

    job_query = await db.execute(select(JobPosting).where(JobPosting.id == eval_item.job_id))
    job = job_query.scalar_one_or_none()

    matched_skills = eval_item.matched_skills or []
    missing_skills = eval_item.missing_skills or []
    candidate_skills = (resume.skills if resume else None) or matched_skills
    raw_text = (resume.raw_text if resume else None) or f"{eval_item.candidate_name or 'Candidate'}\nProfile Overview\nTarget Role: {eval_item.job_title or (job.title if job else 'Position')}\nSkills: {', '.join(matched_skills)}\n{eval_item.explanation or ''}"

    highlight_data = resume_highlight_service.generate_highlights(
        raw_text=raw_text,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        all_candidate_skills=candidate_skills
    )

    return {
        "status": "success",
        "evaluation_id": eval_item.id,
        "resume_id": resume.id if resume else None,
        "job_id": job.id if job else None,
        "candidate_name": eval_item.candidate_name or (resume.candidate_name if resume else None) or "Candidate",
        "email": (resume.email if resume else None) or "candidate@example.com",
        "phone": (resume.phone if resume else None) or "Not provided",
        "job_title": eval_item.job_title or (job.title if job else "Position"),
        "overall_score": round(eval_item.overall_score or 0.0, 1),
        "semantic_similarity": round(eval_item.semantic_similarity or 0.0, 1),
        "skill_match_score": round(eval_item.skill_match_score or 0.0, 1),
        "experience_score": round(eval_item.experience_score or 0.0, 1),
        "experience_years": round((resume.experience_years if resume else 3.0) or 0.0, 1),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "all_candidate_skills": candidate_skills,
        "metrics_detected": highlight_data["metrics_detected"],
        "counts": highlight_data["counts"],
        "raw_text": raw_text,
        "highlighted_html": highlight_data["highlighted_html"],
        "explanation": eval_item.explanation or "",
        "created_at": eval_item.created_at.strftime("%Y-%m-%d %H:%M") if eval_item.created_at else "Recent"
    }

@api_router.get("/resumes/{resume_id}/highlight")
async def get_resume_direct_highlight(
    resume_id: int,
    job_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Direct highlight viewer for a resume record by ID, optionally compared against a target job.
    """
    res_query = await db.execute(select(Resume).where(Resume.id == resume_id))
    resume = res_query.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume record not found.")

    matched_skills = []
    missing_skills = []
    job_title = "General Position"

    if job_id:
        j_query = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
        job = j_query.scalar_one_or_none()
        if job:
            job_title = job.title
            req_list = job.required_skills or []
            cand_skills_lower = {s.strip().lower(): s for s in (resume.skills or [])}
            matched_skills = [s for s in req_list if s.strip().lower() in cand_skills_lower]
            missing_skills = [s for s in req_list if s.strip().lower() not in cand_skills_lower]

    highlight_data = resume_highlight_service.generate_highlights(
        raw_text=resume.raw_text or "",
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        all_candidate_skills=resume.skills or []
    )

    return {
        "status": "success",
        "resume_id": resume.id,
        "job_id": job_id,
        "candidate_name": resume.candidate_name or "Candidate",
        "email": resume.email or "candidate@example.com",
        "phone": resume.phone or "Not provided",
        "job_title": job_title,
        "experience_years": round(resume.experience_years or 0.0, 1),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "all_candidate_skills": resume.skills or [],
        "metrics_detected": highlight_data["metrics_detected"],
        "counts": highlight_data["counts"],
        "raw_text": resume.raw_text or "",
        "highlighted_html": highlight_data["highlighted_html"],
        "created_at": resume.created_at.strftime("%Y-%m-%d %H:%M") if resume.created_at else "Recent"
    }

@api_router.post("/jobs", response_model=JobSchema)
async def create_job(job_in: JobCreate, db: AsyncSession = Depends(get_db)):
    job = JobPosting(**job_in.model_dump())
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job

@api_router.post("/jobs/sync-live")
async def sync_live_jobs(limit: int = 8, db: AsyncSession = Depends(get_db)):
    live_jobs = live_job_fetcher_service.fetch_live_remote_jobs(limit=limit)
    added_jobs = []
    for j_data in live_jobs:
        job = JobPosting(
            title=j_data["title"],
            department=j_data.get("department", "Live Opening"),
            description=j_data["description"],
            required_skills=j_data.get("required_skills", []),
            optional_skills=j_data.get("optional_skills", []),
            min_experience_years=j_data.get("min_experience_years", 3.0)
        )
        db.add(job)
        added_jobs.append(job)
    await db.commit()
    return {"status": "success", "synced_count": len(added_jobs), "message": f"Successfully synced {len(added_jobs)} real live tech job openings!"}

@api_router.post("/screen")
async def screen_candidate(
    resume_id: int = Form(...),
    job_id: int = Form(...),
    weight_config: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    res_query = await db.execute(select(Resume).where(Resume.id == resume_id))
    resume = res_query.scalar_one_or_none()

    job_query = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
    job = job_query.scalar_one_or_none()

    if not resume or not job:
        raise HTTPException(status_code=404, detail="Resume or Job Posting not found")

    ext_data = resume.extracted_data or {}
    effective_weights = _parse_weight_config(weight_config, scoring_path="five_factor")
    eval_result = screening_service.evaluate_candidate(
        resume_id=resume.id,
        job_id=job.id,
        candidate_name=resume.candidate_name,
        job_title=job.title,
        resume_text=resume.raw_text,
        extracted_skills=resume.skills or [],
        experience_candidate=resume.experience_years or 0.0,
        sections=ext_data.get("sections", {}),
        job_description=job.description,
        required_skills=job.required_skills or [],
        optional_skills=job.optional_skills or [],
        min_experience_job=job.min_experience_years or 0.0,
        education_data=ext_data.get("education"),
        projects_data=ext_data.get("projects"),
        skill_evidence=ext_data.get("skill_evidence"),
        tampering_flags=ext_data.get("tampering_flags"),
        authenticity_score=ext_data.get("authenticity_score", 100.0),
        resume_quality_score=ext_data.get("resume_quality_score", 80.0),
        weights=effective_weights,
        scoring_path="five_factor"
    )

    db_eval = ScreeningEvaluation(
        resume_id=resume.id,
        job_id=job.id,
        candidate_name=resume.candidate_name,
        job_title=job.title,
        overall_score=eval_result["overall_score"],
        semantic_similarity=eval_result["factor_breakdown"]["semantic_similarity"],
        skill_match_score=eval_result["factor_breakdown"]["skill_match_score"],
        experience_score=eval_result["factor_breakdown"]["experience_score"],
        authenticity_score=eval_result.get("authenticity_score", 100.0),
        integrity_risk_score=eval_result.get("integrity_risk_score", max(0.0, 100.0 - float(eval_result.get("authenticity_score", 100.0)))),
        integrity_flags=ext_data.get("integrity_flags") or eval_result.get("integrity_flags") or [],
        integrity_assessment=ext_data.get("integrity_assessment") or {"findings": []},
        integrity_assessed_at=datetime.datetime.now(datetime.timezone.utc),
        integrity_detector_version=(ext_data.get("integrity_assessment") or {}).get("detector_version") or "resume-integrity-v1",
        matched_skills=eval_result["matched_skills"],
        missing_skills=eval_result["missing_skills"],
        is_duplicate=eval_result["is_duplicate"],
        explanation=eval_result["explanation"]
    )
    db.add(db_eval)
    await db.commit()
    await db.refresh(db_eval)

    return {
        "evaluation_id": db_eval.id,
        "candidate_name": resume.candidate_name,
        "job_title": job.title,
        "overall_score": eval_result["overall_score"],
        "factor_breakdown": eval_result["factor_breakdown"],
        "resume_quality_score": eval_result["resume_quality_score"],
        "matched_skills": eval_result["matched_skills"],
        "missing_skills": eval_result["missing_skills"],
        "skill_gap_count": eval_result["skill_gap_count"],
        "evidence_citations": eval_result["evidence_citations"],
        "fairness_audit": eval_result["fairness_audit"],
        "is_duplicate": bool(eval_result["is_duplicate"]),
        "authenticity_score": eval_result.get("authenticity_score"),
        "integrity_risk_score": eval_result.get("integrity_risk_score"),
        "effective_weights": eval_result.get("effective_weights"),
        "explanation": eval_result["explanation"]
    }

@api_router.post("/screen-upload")
async def screen_candidate_upload(
    file: Optional[UploadFile] = File(None),
    resume_text: Optional[str] = Form(None),
    job_id: Optional[int] = Form(None),
    job_description: Optional[str] = Form(None),
    candidate_name: Optional[str] = Form(None),
    weight_config: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    raw_text = ""
    if file:
        content = await file.read()
        raw_text = resume_parser_service.extract_text_from_file(content, file.filename)
    elif resume_text:
        raw_text = resume_text
    else:
        raise HTTPException(status_code=400, detail="Please upload a resume file or paste resume text.")

    raw_text = (raw_text or "").replace("\x00", "")
    parsed = resume_parser_service.parse_resume(raw_text)
    c_name = (candidate_name or parsed.get("candidate_name") or "Candidate").replace("\x00", "")
    c_email = (parsed.get("email") or "").replace("\x00", "") if parsed.get("email") else None

    # Save Resume
    db_resume = Resume(
        candidate_name=c_name,
        email=c_email,
        skills=parsed.get("skills", []),
        experience_years=parsed.get("experience_years", 3.0),
        raw_text=raw_text,
        extracted_data=parsed
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)

    # Resolve Target Job
    job = None
    if job_id:
        j_query = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
        job = j_query.scalar_one_or_none()

    if not job:
        j_desc = job_description or "General Software Development Role"
        job = JobPosting(
            title="Target Position",
            department="Custom Role",
            description=j_desc,
            required_skills=parsed.get("skills", [])[:4],
            optional_skills=[],
            min_experience_years=3.0
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)

    effective_weights = _parse_weight_config(weight_config, scoring_path="five_factor")

    # Evaluate Candidate with full 6-factor decomposed report
    eval_result = screening_service.evaluate_candidate(
        resume_id=db_resume.id,
        job_id=job.id,
        candidate_name=c_name,
        job_title=job.title,
        resume_text=raw_text,
        extracted_skills=parsed.get("skills", []),
        experience_candidate=parsed.get("experience_years", 3.0),
        sections=parsed.get("sections", {}),
        job_description=job.description,
        required_skills=job.required_skills or [],
        optional_skills=job.optional_skills or [],
        min_experience_job=job.min_experience_years or 0.0,
        education_data=parsed.get("education"),
        projects_data=parsed.get("projects"),
        skill_evidence=parsed.get("skill_evidence", {}),
        tampering_flags=parsed.get("tampering_flags", []),
        authenticity_score=parsed.get("authenticity_score", 100.0),
        resume_quality_score=parsed.get("resume_quality_score", 80.0),
        weights=effective_weights,
        scoring_path="five_factor"
    )

    db_eval = ScreeningEvaluation(
        resume_id=db_resume.id,
        job_id=job.id,
        candidate_name=c_name,
        job_title=job.title,
        overall_score=eval_result["overall_score"],
        semantic_similarity=eval_result["factor_breakdown"]["semantic_similarity"],
        skill_match_score=eval_result["factor_breakdown"]["skill_match_score"],
        experience_score=eval_result["factor_breakdown"]["experience_score"],
        authenticity_score=eval_result.get("authenticity_score", 100.0),
        integrity_risk_score=eval_result.get("integrity_risk_score", max(0.0, 100.0 - float(eval_result.get("authenticity_score", 100.0)))),
        integrity_flags=parsed.get("integrity_flags") or eval_result.get("integrity_flags") or [],
        integrity_assessment=parsed.get("integrity_assessment") or {"findings": []},
        integrity_assessed_at=datetime.datetime.now(datetime.timezone.utc),
        integrity_detector_version=(parsed.get("integrity_assessment") or {}).get("detector_version") or "resume-integrity-v1",
        matched_skills=eval_result["matched_skills"],
        missing_skills=eval_result["missing_skills"],
        is_duplicate=eval_result["is_duplicate"],
        explanation=eval_result["explanation"]
    )
    db.add(db_eval)
    await db.commit()
    await db.refresh(db_eval)

    # Build Evidence-Grounded Highlight Data directly on Candidate's actual resume
    highlight_res = resume_highlight_service.generate_highlights(
        raw_text=raw_text,
        matched_skills=eval_result["matched_skills"],
        missing_skills=eval_result["missing_skills"],
        all_candidate_skills=parsed.get("skills", [])
    )
    highlight_data = {
        "status": "success",
        "evaluation_id": db_eval.id,
        "resume_id": db_resume.id,
        "job_id": job.id,
        "candidate_name": c_name,
        "email": parsed.get("email") or "",
        "phone": parsed.get("phone") or "",
        "job_title": job.title,
        "overall_score": round(eval_result["overall_score"] or 0.0, 1),
        "semantic_similarity": round(eval_result["factor_breakdown"].get("semantic_similarity", 0.0), 1),
        "skill_match_score": round(eval_result["factor_breakdown"].get("skill_match_score", 0.0), 1),
        "experience_score": round(eval_result["factor_breakdown"].get("experience_score", 0.0), 1),
        "experience_years": round(parsed.get("experience_years", 3.0), 1),
        "matched_skills": eval_result["matched_skills"],
        "missing_skills": eval_result["missing_skills"],
        "all_candidate_skills": parsed.get("skills", []),
        "raw_text": raw_text,
        "highlighted_html": highlight_res["highlighted_html"],
        "metrics_detected": highlight_res["metrics_detected"],
        "counts": highlight_res["counts"]
    }

    # Generate Personalized Skill-Gap Roadmap for candidate's actual missing skills
    roadmap_data = roadmap_service.generate_roadmap(
        missing_skills=eval_result["missing_skills"],
        target_role=job.title
    )

    return {
        "evaluation_id": db_eval.id,
        "resume_id": db_resume.id,
        "job_id": job.id,
        "candidate_name": c_name,
        "email": parsed.get("email"),
        "job_title": job.title,
        "overall_score": eval_result["overall_score"],
        "factor_breakdown": eval_result["factor_breakdown"],
        "resume_quality_score": eval_result["resume_quality_score"],
        "matched_skills": eval_result["matched_skills"],
        "missing_skills": eval_result["missing_skills"],
        "skill_gap_count": eval_result["skill_gap_count"],
        "evidence_citations": eval_result.get("evidence_citations", []),
        "fairness_audit": eval_result.get("fairness_audit", {}),
        "is_duplicate": bool(eval_result["is_duplicate"]),
        "authenticity_score": eval_result.get("authenticity_score", 100.0),
        "integrity_risk_score": eval_result.get("integrity_risk_score", max(0.0, 100.0 - float(eval_result.get("authenticity_score", 100.0)))),
        "effective_weights": eval_result.get("effective_weights"),
        "integrity_flags": parsed.get("integrity_flags") or [],
        "integrity_assessment": parsed.get("integrity_assessment") or {"findings": []},
        "explanation": eval_result["explanation"],
        "parsed_candidate": parsed,
        "highlight_data": highlight_data,
        "skill_gap_roadmap": roadmap_data
    }

@api_router.post("/search")
async def search_candidates(
    query: str = Form(...),
    must_have_skills: Optional[str] = Form(None),
    min_experience: Optional[float] = Form(None),
    min_quality_score: Optional[float] = Form(None)
):
    """Gap 6, 13 & 27: Semantic Vector Search with Structured Metadata Filtering"""
    skills_list = [s.strip() for s in must_have_skills.split(",") if s.strip()] if must_have_skills else None
    results = screening_service.search_candidates_hybrid(
        query=query,
        must_have_skills=skills_list,
        min_experience=min_experience,
        min_quality_score=min_quality_score,
        limit=12
    )
    return {"query": query, "filters": {"skills": skills_list, "min_experience": min_experience, "min_quality": min_quality_score}, "results": results}

@api_router.get("/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    total_resumes = (await db.execute(select(func.count(Resume.id)))).scalar() or 0
    total_jobs = (await db.execute(select(func.count(JobPosting.id)))).scalar() or 0
    avg_score = (await db.execute(
        select(func.avg(ScreeningEvaluation.overall_score)).where(ScreeningEvaluation.is_duplicate == 0)
    )).scalar() or 0.0
    duplicates = (await db.execute(select(func.count(ScreeningEvaluation.id)).where(ScreeningEvaluation.is_duplicate == 1))).scalar() or 0

    evals_scores_res = await db.execute(
        select(ScreeningEvaluation.overall_score).where(ScreeningEvaluation.is_duplicate == 0)
    )
    all_scores = evals_scores_res.scalars().all()
    score_dist = [0, 0, 0, 0]
    for s in all_scores:
        if s <= 40:
            score_dist[0] += 1
        elif s <= 60:
            score_dist[1] += 1
        elif s <= 80:
            score_dist[2] += 1
        else:
            score_dist[3] += 1

    recent_evals_res = await db.execute(
        select(ScreeningEvaluation).order_by(ScreeningEvaluation.id.desc()).limit(15)
    )
    recent_evals = recent_evals_res.scalars().all()
    recent_screenings = []
    for ev in recent_evals:
        recent_screenings.append({
            "evaluation_id": ev.id,
            "candidate_name": ev.candidate_name or "Candidate",
            "job_title": ev.job_title or "Position",
            "score": round(ev.overall_score, 1),
            "overall_score": round(ev.overall_score, 1),
            "semantic_similarity": round(ev.semantic_similarity or 0.0, 1),
            "skill_match_score": round(ev.skill_match_score or 0.0, 1),
            "experience_score": round(ev.experience_score or 0.0, 1),
            "is_duplicate": bool(ev.is_duplicate),
            "matched_skills": ev.matched_skills or [],
            "missing_skills": ev.missing_skills or [],
            "explanation": ev.explanation or "",
            "created_at": ev.created_at.strftime("%Y-%m-%d %H:%M") if ev.created_at else "Recent"
        })

    return {
        "total_resumes": total_resumes,
        "total_jobs": total_jobs,
        "avg_match_score": round(avg_score, 1),
        "duplicates_flagged": duplicates,
        "score_distribution": score_dist,
        "recent_screenings": recent_screenings
    }

@api_router.post("/candidate/optimize")
async def candidate_optimize_resume(
    file: Optional[UploadFile] = File(None),
    resume_text: Optional[str] = Form(None),
    job_id: Optional[int] = Form(None),
    job_description: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    raw_text = ""
    if file:
        content = await file.read()
        raw_text = resume_parser_service.extract_text_from_file(content, file.filename)
    elif resume_text:
        raw_text = resume_text
    else:
        raise HTTPException(status_code=400, detail="Please upload a resume file or paste resume text.")

    target_job_desc = ""
    target_role_title = "Target Position"
    required_skills = []
    min_exp = 0.0
    if job_id:
        j_res = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
        j_obj = j_res.scalar_one_or_none()
        if j_obj:
            target_job_desc = j_obj.description
            target_role_title = j_obj.title
            required_skills = j_obj.required_skills or []
    if not target_job_desc and job_description:
        target_job_desc = job_description

    if not target_job_desc and not job_id:
        j_res = await db.execute(select(JobPosting).order_by(JobPosting.id.asc()).limit(1))
        j_obj = j_res.scalar_one_or_none()
        if j_obj:
            job_id = j_obj.id
            target_job_desc = j_obj.description
            target_role_title = j_obj.title
            required_skills = j_obj.required_skills or []
            min_exp = j_obj.min_experience_years or 0.0
        else:
            target_role_title = "Senior Software Engineer"
            target_job_desc = "Senior Software Engineer responsible for building scalable backend architectures, RESTful APIs, cloud deployment, PostgreSQL databases, Docker containers, and microservices."
            required_skills = ["Python", "FastAPI", "Docker", "PostgreSQL", "Redis", "Git", "REST APIs"]
            min_exp = 3.0

    if not target_job_desc:
        target_role_title = "Senior Software Engineer"
        target_job_desc = "Senior Software Engineer responsible for building scalable backend architectures, RESTful APIs, cloud deployment, PostgreSQL databases, Docker containers, and microservices."
        required_skills = ["Python", "FastAPI", "Docker", "PostgreSQL", "Redis", "Git", "REST APIs"]
        min_exp = 3.0

    if not required_skills and target_job_desc:
        parsed_jd = resume_parser_service.parse_resume(target_job_desc)
        required_skills = parsed_jd.get("skills", [])
        if target_role_title == "Target Position":
            first_line = target_job_desc.strip().split("\n")[0]
            if "position:" in first_line.lower() or "role:" in first_line.lower() or "title:" in first_line.lower():
                target_role_title = first_line.split(":")[-1].strip()
            elif len(first_line) < 50:
                target_role_title = first_line.strip()

    if not job_id and target_job_desc:
        # Create JobPosting record for custom/live opening so evaluations and highlights reference a valid job
        new_job = JobPosting(
            title=target_role_title,
            department="Live Discovery",
            description=target_job_desc,
            required_skills=required_skills or ["Python", "Cloud", "Distributed Systems"],
            optional_skills=[],
            min_experience_years=min_exp or 2.0
        )
        db.add(new_job)
        await db.commit()
        await db.refresh(new_job)
        job_id = new_job.id

    parsed = resume_parser_service.parse_resume(raw_text)
    report = screening_service.generate_candidate_optimizer_report(
        resume_text=raw_text,
        job_description=target_job_desc,
        candidate_skills=parsed.get("skills", []),
        required_skills=required_skills,
        experience_years=parsed.get("experience_years", 3.0),
        min_experience_job=min_exp
    )

    # Persist Resume & ScreeningEvaluation so highlight viewer works seamlessly
    c_name = parsed.get("candidate_name") or parsed.get("name") or "Candidate"
    email_val = parsed.get("email") or "candidate@example.com"
    phone_val = parsed.get("phone") or "Not provided"

    db_resume = Resume(
        candidate_name=c_name,
        email=email_val,
        phone=phone_val,
        experience_years=parsed.get("experience_years", 3.0),
        skills=parsed.get("skills", []),
        raw_text=raw_text
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)

    db_eval = ScreeningEvaluation(
        resume_id=db_resume.id,
        job_id=job_id,
        candidate_name=c_name,
        job_title=target_role_title,
        overall_score=report["overall_score"],
        semantic_similarity=report.get("semantic_score", 80.0),
        skill_match_score=report.get("skill_score", 80.0),
        experience_score=report.get("experience_score", 80.0),
        matched_skills=report.get("matched_skills", []),
        missing_skills=report.get("missing_skills", []),
        is_duplicate=0,
        explanation="Candidate self-optimization screening evaluation."
    )
    db.add(db_eval)
    await db.commit()
    await db.refresh(db_eval)

    # Pre-generate Evidence Highlights
    highlight_data = resume_highlight_service.generate_highlights(
        raw_text=raw_text,
        matched_skills=report.get("matched_skills", []),
        missing_skills=report.get("missing_skills", []),
        all_candidate_skills=parsed.get("skills", [])
    )

    if report.get("skill_gap_roadmap"):
        report["skill_gap_roadmap"]["target_role"] = target_role_title

    report["evaluation_id"] = db_eval.id
    report["resume_id"] = db_resume.id
    report["job_id"] = job_id
    report["candidate_name"] = c_name
    report["email"] = email_val
    report["phone"] = phone_val
    report["raw_text"] = raw_text
    report["highlight_data"] = {
        "status": "success",
        "evaluation_id": db_eval.id,
        "resume_id": db_resume.id,
        "job_id": job_id,
        "candidate_name": c_name,
        "email": email_val,
        "phone": phone_val,
        "job_title": target_role_title,
        "overall_score": report["overall_score"],
        "semantic_similarity": report.get("semantic_score", 80.0),
        "skill_match_score": report.get("skill_score", 80.0),
        "experience_score": report.get("experience_score", 80.0),
        "experience_years": parsed.get("experience_years", 3.0),
        "matched_skills": report.get("matched_skills", []),
        "missing_skills": report.get("missing_skills", []),
        "all_candidate_skills": parsed.get("skills", []),
        "metrics_detected": highlight_data["metrics_detected"],
        "counts": highlight_data["counts"],
        "raw_text": raw_text,
        "highlighted_html": highlight_data["highlighted_html"],
        "explanation": "Self-optimization match diagnostic"
    }
    report["highlighted_html"] = highlight_data["highlighted_html"]
    report["counts"] = highlight_data["counts"]
    report["resume_quality_score"] = parsed.get("resume_quality_score", 80.0)
    report["resume_quality_breakdown"] = parsed.get("resume_quality_breakdown", {})
    report["parsed_candidate"] = parsed
    return report

@api_router.post("/candidate/skill-roadmap")
async def generate_candidate_skill_roadmap(
    missing_skills: Optional[str] = Form(""),
    target_role: Optional[str] = Form("Target Position"),
    experience_years: Optional[float] = Form(3.0),
    job_description: Optional[str] = Form("")
):
    """Personalized Skill-Gap Learning Roadmap Generator with Curated Resources and Projects."""
    import json
    cleaned_missing = (missing_skills or "").strip()
    skills_list = []
    if cleaned_missing:
        if cleaned_missing.startswith("["):
            try:
                skills_list = json.loads(cleaned_missing)
            except Exception:
                skills_list = [s.strip() for s in cleaned_missing.split(",") if s.strip()]
        else:
            skills_list = [s.strip() for s in cleaned_missing.split(",") if s.strip()]

    roadmap = roadmap_service.generate_skill_roadmap(
        missing_skills=skills_list,
        target_role=target_role or "Target Position",
        experience_years=experience_years or 3.0,
        job_description=job_description or ""
    )
    return roadmap

@api_router.post("/recruiter/executive-summary")
async def get_recruiter_executive_summary(
    candidate_name: str = Form("Candidate"),
    job_title: str = Form("Position"),
    overall_score: float = Form(80.0),
    matched_skills: str = Form(""),
    missing_skills: str = Form(""),
    experience_years: float = Form(3.0),
    quality_score: float = Form(80.0)
):
    m_skills = [s.strip() for s in matched_skills.split(",") if s.strip()]
    miss_skills = [s.strip() for s in missing_skills.split(",") if s.strip()]
    return recruiter_intelligence_service.generate_executive_summary(
        candidate_name=candidate_name,
        job_title=job_title,
        overall_score=overall_score,
        matched_skills=m_skills,
        missing_skills=miss_skills,
        experience_years=experience_years,
        quality_score=quality_score
    )

@api_router.post("/recruiter/record-decision")
async def record_human_decision(
    evaluation_id: int = Form(...),
    recruiter_name: str = Form("Lead Recruiter"),
    decision: str = Form("SHORTLIST"),
    recruiter_notes: Optional[str] = Form("")
):
    """Gap 12: Human-in-the-Loop Recruiter Decision Recording"""
    return recruiter_intelligence_service.record_human_decision(
        evaluation_id=evaluation_id,
        recruiter_name=recruiter_name,
        decision=decision,
        recruiter_notes=recruiter_notes or ""
    )

@api_router.post("/recruiter/generate-email")
async def generate_recruiter_email(
    candidate_name: str = Form("Candidate"),
    candidate_email: str = Form("candidate@example.com"),
    job_title: str = Form("Position"),
    overall_score: float = Form(80.0),
    matched_skills: str = Form(""),
    email_type: str = Form("shortlist")
):
    m_skills = [s.strip() for s in matched_skills.split(",") if s.strip()]
    return recruiter_intelligence_service.generate_personalized_email(
        candidate_name=candidate_name,
        candidate_email=candidate_email,
        job_title=job_title,
        overall_score=overall_score,
        matched_skills=m_skills,
        email_type=email_type
    )

@api_router.post("/recruiter/rank-candidates")
async def rank_candidates_for_jd(
    job_description: str = Form(...),
    required_skills: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Resume))
    db_resumes = result.scalars().all()

    candidates_list = []
    for r in db_resumes:
        candidates_list.append({
            "id": r.id,
            "candidate_name": r.candidate_name,
            "email": r.email,
            "raw_text": r.raw_text,
            "skills": r.skills or [],
            "experience_years": r.experience_years or 0.0
        })

    req_skills = [s.strip() for s in required_skills.split(",") if s.strip()] if required_skills else []
    ranked = screening_service.rank_candidates_against_jd(
        candidates=candidates_list,
        job_description=job_description,
        required_skills=req_skills
    )
    return {"total_candidates": len(candidates_list), "ranked_candidates": ranked}

@api_router.get("/benchmark/comparative")
async def get_comparative_benchmarks():
    """Gap 14 & Gap 28: Quantitative Experimental Comparison Across 4 Matching Baselines"""
    return screening_service.run_comparative_matching_benchmark()

# -------------------------------------------------------------------------
# Candidate Personal Job Application Tracker (Priority 1)
# -------------------------------------------------------------------------

@api_router.get("/applications", response_model=List[ApplicationSchema])
async def list_applications(
    user_email: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    query = select(JobApplication)
    if user_email:
        query = query.where(func.lower(JobApplication.user_email) == user_email.strip().lower())
    if status and status.strip().lower() != "all":
        query = query.where(func.lower(JobApplication.status) == status.strip().lower())
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        query = query.where(
            func.lower(JobApplication.company_name).like(term) |
            func.lower(JobApplication.job_title).like(term) |
            func.lower(JobApplication.notes).like(term)
        )
    query = query.order_by(JobApplication.created_at.desc())
    result = await db.execute(query)
    return result.scalars().all()

@api_router.get("/applications/stats", response_model=ApplicationStatsResponse)
async def get_application_stats(
    user_email: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    query = select(JobApplication)
    if user_email:
        query = query.where(func.lower(JobApplication.user_email) == user_email.strip().lower())
    result = await db.execute(query)
    apps = result.scalars().all()
    
    stage_counts = {
        "applied": 0,
        "assessment": 0,
        "interview": 0,
        "offer": 0,
        "rejected": 0
    }
    
    upcoming_interviews = []
    pending_reminders = []
    latest_update = None
    
    for app in apps:
        st = (app.status or "applied").lower()
        if st in stage_counts:
            stage_counts[st] += 1
        
        if app.interview_date and st != "rejected":
            upcoming_interviews.append({
                "id": app.id,
                "company_name": app.company_name,
                "job_title": app.job_title,
                "interview_date": app.interview_date.isoformat() if app.interview_date else None,
                "interview_type": app.interview_type or "Interview Round",
                "notes": app.notes
            })
            
        if app.reminder_task and (app.reminder_completed or 0) == 0:
            pending_reminders.append({
                "id": app.id,
                "company_name": app.company_name,
                "job_title": app.job_title,
                "reminder_task": app.reminder_task,
                "reminder_date": app.reminder_date.isoformat() if app.reminder_date else None,
                "reminder_completed": 0
            })
            
        if app.updated_at:
            app_up = app.updated_at.isoformat()
            if not latest_update or app_up > latest_update:
                latest_update = app_up

    # Sort upcoming interviews chronologically
    upcoming_interviews.sort(key=lambda x: x["interview_date"] or "")
    
    return ApplicationStatsResponse(
        total_applications=len(apps),
        stage_counts=stage_counts,
        upcoming_interviews=upcoming_interviews,
        pending_reminders=pending_reminders,
        latest_update=latest_update
    )

def _strip_tz(dt: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if dt is not None and getattr(dt, "tzinfo", None) is not None:
        return dt.replace(tzinfo=None)
    return dt

@api_router.post("/applications", response_model=ApplicationSchema)
async def create_application(
    app_in: ApplicationCreate,
    db: AsyncSession = Depends(get_db)
):
    now = datetime.datetime.utcnow()
    user_id = None
    normalized_email = (app_in.user_email or "candidate@ats.ai").strip().lower()
    
    user_res = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
    found_user = user_res.scalar_one_or_none()
    if found_user:
        user_id = found_user.id
        
    initial_status = (app_in.status or "applied").lower()
    initial_history = [{
        "status": initial_status,
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "note": f"Initial application recorded at stage: {initial_status.capitalize()}"
    }]
    
    applied_dt = _strip_tz(app_in.applied_date) or now
    interview_dt = _strip_tz(app_in.interview_date)
    reminder_dt = _strip_tz(app_in.reminder_date)

    new_app = JobApplication(
        user_id=user_id,
        user_email=normalized_email,
        company_name=app_in.company_name.strip(),
        job_title=app_in.job_title.strip(),
        location=app_in.location or "Remote",
        job_url=app_in.job_url,
        salary=app_in.salary,
        status=initial_status,
        applied_date=applied_dt,
        interview_date=interview_dt,
        interview_type=app_in.interview_type,
        notes=app_in.notes,
        reminder_task=app_in.reminder_task,
        reminder_date=reminder_dt,
        reminder_completed=0,
        status_history=initial_history,
        created_at=now,
        updated_at=now
    )
    db.add(new_app)
    await db.commit()
    await db.refresh(new_app)
    return new_app

@api_router.get("/applications/{app_id}", response_model=ApplicationSchema)
async def get_application(app_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    return app

@api_router.put("/applications/{app_id}", response_model=ApplicationSchema)
async def update_application(
    app_id: int,
    app_in: ApplicationUpdate,
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
        
    now = datetime.datetime.utcnow()
    update_data = app_in.model_dump(exclude_unset=True)
    
    status_note = update_data.pop("status_note", None)
    new_status = update_data.get("status")
    
    if new_status and new_status.lower() != (app.status or "").lower():
        curr_history = list(app.status_history or [])
        curr_history.append({
            "status": new_status.lower(),
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            "note": status_note or f"Stage updated to {new_status.capitalize()}"
        })
        app.status_history = curr_history
        app.status = new_status.lower()
        
    for dt_field in ["applied_date", "interview_date", "reminder_date"]:
        if dt_field in update_data:
            update_data[dt_field] = _strip_tz(update_data[dt_field])

    for k, v in update_data.items():
        if k != "status" and hasattr(app, k):
            setattr(app, k, v)
            
    app.updated_at = now
    await db.commit()
    await db.refresh(app)
    return app

@api_router.patch("/applications/{app_id}/status", response_model=ApplicationSchema)
async def change_application_status(
    app_id: int,
    status_in: ApplicationStatusChange,
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
        
    now = datetime.datetime.utcnow()
    curr_history = list(app.status_history or [])
    curr_history.append({
        "status": status_in.status.lower(),
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "note": status_in.note or f"Status transitioned to {status_in.status.capitalize()}"
    })
    
    app.status = status_in.status.lower()
    app.status_history = curr_history
    app.updated_at = now
    
    await db.commit()
    await db.refresh(app)
    return app

@api_router.patch("/applications/{app_id}/toggle-reminder", response_model=ApplicationSchema)
async def toggle_application_reminder(
    app_id: int,
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
        
    app.reminder_completed = 1 if (app.reminder_completed or 0) == 0 else 0
    app.updated_at = datetime.datetime.utcnow()
    
    await db.commit()
    await db.refresh(app)
    return app

@api_router.patch("/applications/{app_id}/notes", response_model=ApplicationSchema)
async def update_application_notes(
    app_id: int,
    notes_in: ApplicationNotesUpdate,
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
        
    app.notes = notes_in.notes
    app.updated_at = datetime.datetime.utcnow()
    await db.commit()
    await db.refresh(app)
    return app

@api_router.delete("/applications/{app_id}")
async def delete_application(
    app_id: int,
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
        
    await db.delete(app)
    await db.commit()
    return {"status": "success", "message": f"Application {app_id} deleted successfully"}

@api_router.post("/applications/seed-demo")
async def seed_demo_applications(
    user_email: Optional[str] = "candidate@ats.ai",
    db: AsyncSession = Depends(get_db)
):
    """Seed the user's scenario: 3 applied, 1 interview scheduled, and 1 follow up reminder"""
    email = (user_email or "candidate@ats.ai").strip().lower()
    now = datetime.datetime.utcnow()
    
    user_res = await db.execute(select(User).where(func.lower(User.email) == email))
    found_user = user_res.scalar_one_or_none()
    user_id = found_user.id if found_user else None
    
    existing_res = await db.execute(select(JobApplication).where(func.lower(JobApplication.user_email) == email))
    existing = existing_res.scalars().all()
    if existing:
        return {"status": "already_seeded", "count": len(existing), "message": "Demo applications already present."}
        
    demo_items = [
        # Job 1: Applied + Follow-up Reminder
        JobApplication(
            user_id=user_id,
            user_email=email,
            company_name="Stripe",
            job_title="Senior Backend Systems Engineer",
            location="Remote / San Francisco",
            job_url="https://stripe.com/jobs/backend-systems",
            salary="$190,000 - $220,000",
            status="applied",
            applied_date=now - datetime.timedelta(days=4),
            interview_date=None,
            interview_type=None,
            notes="Applied through referral from Sarah (Senior Staff Eng). Submitted portfolio highlighting high-throughput event processing.",
            reminder_task="Follow up with Stripe recruiter on LinkedIn regarding engineering referral status",
            reminder_date=now + datetime.timedelta(days=1),
            reminder_completed=0,
            status_history=[
                {
                    "status": "applied",
                    "timestamp": (now - datetime.timedelta(days=4)).strftime("%Y-%m-%d 10:30:00"),
                    "note": "Submitted application via Stripe Careers portal with tailored ATS resume."
                }
            ],
            created_at=now - datetime.timedelta(days=4),
            updated_at=now - datetime.timedelta(days=4)
        ),
        # Job 2: Applied
        JobApplication(
            user_id=user_id,
            user_email=email,
            company_name="Datadog",
            job_title="Cloud Infrastructure & Observability Engineer",
            location="New York, NY (Hybrid)",
            job_url="https://datadog.com/careers/cloud-infra",
            salary="$175,000 - $205,000",
            status="applied",
            applied_date=now - datetime.timedelta(days=1),
            interview_date=None,
            interview_type=None,
            notes="Emphasized Kubernetes, OpenTelemetry, and Prometheus observability pipelines in screening answers.",
            reminder_task=None,
            reminder_date=None,
            reminder_completed=0,
            status_history=[
                {
                    "status": "applied",
                    "timestamp": (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d 14:15:00"),
                    "note": "Application received and acknowledged by Datadog Talent Team."
                }
            ],
            created_at=now - datetime.timedelta(days=1),
            updated_at=now - datetime.timedelta(days=1)
        ),
        # Job 3: Assessment
        JobApplication(
            user_id=user_id,
            user_email=email,
            company_name="Shopify",
            job_title="Staff Software Developer, Core Engine",
            location="Remote (Global)",
            job_url="https://shopify.com/careers/staff-core",
            salary="$200,000 - $235,000",
            status="assessment",
            applied_date=now - datetime.timedelta(days=6),
            interview_date=None,
            interview_type="Coding Assessment",
            notes="Completed 90-min live take-home challenge on async rate limiters. Scored 100% on test suites.",
            reminder_task="Check HackerRank portal for evaluation scoring report",
            reminder_date=now + datetime.timedelta(days=2),
            reminder_completed=0,
            status_history=[
                {
                    "status": "applied",
                    "timestamp": (now - datetime.timedelta(days=6)).strftime("%Y-%m-%d 09:00:00"),
                    "note": "Applied online."
                },
                {
                    "status": "assessment",
                    "timestamp": (now - datetime.timedelta(days=2)).strftime("%Y-%m-%d 16:45:00"),
                    "note": "Invited to Technical Coding Assessment. Submitted solution on async distributed limiter."
                }
            ],
            created_at=now - datetime.timedelta(days=6),
            updated_at=now - datetime.timedelta(days=2)
        ),
        # Job 4: Interview Scheduled (1 interview in candidate's example)
        JobApplication(
            user_id=user_id,
            user_email=email,
            company_name="Google",
            job_title="Systems Software Engineer, Distributed Storage",
            location="Mountain View, CA / Remote",
            job_url="https://google.com/about/careers/systems",
            salary="$210,000 - $260,000",
            status="interview",
            applied_date=now - datetime.timedelta(days=12),
            interview_date=now + datetime.timedelta(days=2, hours=3),
            interview_type="Technical System Design Round (Google Meet)",
            notes="Focus on Paxos/Raft consensus protocols, Bigtable architecture, and multi-region replication. Interviewers: Staff SRE & Principal Architect.",
            reminder_task="Run mock system design interview on distributed cache consistency",
            reminder_date=now + datetime.timedelta(days=1),
            reminder_completed=0,
            status_history=[
                {
                    "status": "applied",
                    "timestamp": (now - datetime.timedelta(days=12)).strftime("%Y-%m-%d 11:20:00"),
                    "note": "Application submitted."
                },
                {
                    "status": "assessment",
                    "timestamp": (now - datetime.timedelta(days=8)).strftime("%Y-%m-%d 15:00:00"),
                    "note": "Passed initial technical screening assessment."
                },
                {
                    "status": "interview",
                    "timestamp": (now - datetime.timedelta(days=3)).strftime("%Y-%m-%d 17:30:00"),
                    "note": "Invited to Round 2: Technical System Design with Senior Staff Engineer."
                }
            ],
            created_at=now - datetime.timedelta(days=12),
            updated_at=now - datetime.timedelta(days=3)
        ),
        # Job 5: Offer
        JobApplication(
            user_id=user_id,
            user_email=email,
            company_name="Vercel",
            job_title="Lead Edge Runtime Engineer",
            location="Remote",
            job_url="https://vercel.com/careers/lead-edge",
            salary="$195,000 + 40,000 Options",
            status="offer",
            applied_date=now - datetime.timedelta(days=20),
            interview_date=None,
            interview_type="Offer Review Call",
            notes="Formal offer letter received! Comprehensive benefits, $5,000 home office stipend, annual retreat.",
            reminder_task="Review stock option grant terms and response deadline with mentor",
            reminder_date=now + datetime.timedelta(days=3),
            reminder_completed=0,
            status_history=[
                {
                    "status": "applied",
                    "timestamp": (now - datetime.timedelta(days=20)).strftime("%Y-%m-%d 12:00:00"),
                    "note": "Application submitted."
                },
                {
                    "status": "interview",
                    "timestamp": (now - datetime.timedelta(days=10)).strftime("%Y-%m-%d 14:00:00"),
                    "note": "Completed 4-part virtual onsite loop."
                },
                {
                    "status": "offer",
                    "timestamp": (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d 18:00:00"),
                    "note": "Official offer extended by VP of Engineering."
                }
            ],
            created_at=now - datetime.timedelta(days=20),
            updated_at=now - datetime.timedelta(days=1)
        )
    ]
    
    for item in demo_items:
        db.add(item)
    await db.commit()
    
    return {"status": "success", "count": len(demo_items), "message": "Demo applications seeded successfully!"}

