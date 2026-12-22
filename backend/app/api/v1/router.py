import datetime
import json
import os
import re
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, UploadFile, File, Form, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, delete

from app.core.database import get_db
from app.models.db_models import (
    User, JobPosting, Resume, ScreeningEvaluation, JobApplication,
    AuditLog, ScreeningDispute,
    DISPUTE_REASON_CATEGORIES, DISPUTE_STATUS_TRANSITIONS,
)
from app.services import audit_service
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

_MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB upload cap (DEF-050)
_ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".txt"}  # Extension allowlist (DEF-051)


def _dev_endpoints_enabled() -> bool:
    return os.getenv("ENABLE_DEV_ENDPOINTS", "").strip().lower() in {"1", "true", "yes"}


async def _read_validated_upload(file: UploadFile) -> bytes:
    """Validate extension allowlist (415) and stream-enforce 5 MB size cap (413)."""
    filename = (file.filename or "").strip()
    _, ext = os.path.splitext(filename.lower())
    if ext not in _ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type {ext or '(none)'!r}. Allowed types: .pdf, .docx, .txt.",
        )
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > _MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


async def get_current_user(
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Authenticate caller exclusively via Authorization: Bearer <token> (DEF-039, DEF-042)."""
    token = _extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication token required.")
    payload = verify_auth_token(token)
    if not payload or not payload.get("uid"):
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    query = await db.execute(select(User).where(User.id == payload["uid"]))
    user = query.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User account not found.")
    return user


async def require_recruiter(current_user: User = Depends(get_current_user)) -> User:
    """Require an authenticated recruiter role (DEF-039)."""
    if (current_user.role or "").strip().lower() != "recruiter":
        raise HTTPException(status_code=403, detail="Recruiter role required.")
    return current_user


def _is_recruiter(user: User) -> bool:
    return (user.role or "").strip().lower() == "recruiter"


_GENERIC_NAMES = frozenset({"candidate", "user", "unknown", "unknown candidate", "resume", "cv"})
_HONORIFICS = frozenset({"dr", "mr", "mrs", "ms", "prof"})


def _normalize_person_name(name: Optional[str]) -> str:
    """Normalize a person's name for conservative matching (strip honorifics/punctuation)."""
    if not name:
        return ""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", name.lower())
    tokens = [t for t in cleaned.split() if t and t not in _HONORIFICS]
    normalized = " ".join(tokens)
    if not normalized or normalized in _GENERIC_NAMES:
        return ""
    return normalized


def _resume_name_matches_user(resume_name: Optional[str], user_name: Optional[str], raw_text: str = "") -> bool:
    """
    Return True when the uploaded resume's extracted name (or top 3 header lines)
    matches the logged-in user's name. Conservative to avoid overwriting a user's
    profile from someone else's resume or body references.
    """
    norm_u = _normalize_person_name(user_name)
    if not norm_u:
        return False

    norm_r = _normalize_person_name(resume_name)
    u_tokens = norm_u.split()
    r_tokens = norm_r.split() if norm_r else []

    if norm_r:
        if norm_r == norm_u:
            return True
        # Match multi-token names when all tokens of the shorter name appear in the longer
        if len(u_tokens) >= 2 and len(r_tokens) >= 2:
            shorter, longer = (set(u_tokens), set(r_tokens)) if len(u_tokens) <= len(r_tokens) else (set(r_tokens), set(u_tokens))
            if shorter.issubset(longer):
                return True

    # Fallback: check ONLY the top 3 non-empty header lines of the resume
    header_lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()][:3]
    for ln in header_lines:
        norm_ln = _normalize_person_name(ln)
        if not norm_ln:
            continue
        if re.search(rf"\b{re.escape(norm_u)}\b", norm_ln):
            return True
    return False


def _extract_profile_links(raw_text: str) -> tuple[Optional[str], Optional[str]]:
    text = raw_text or ""
    li_match = re.search(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_.\-%/]+", text, re.IGNORECASE)
    gh_match = re.search(r"https?://(?:www\.)?github\.com/[A-Za-z0-9_.-]+", text, re.IGNORECASE)
    linkedin_url = li_match.group(0).rstrip(".,);") if li_match else None
    github_url = gh_match.group(0).rstrip(".,);") if gh_match else None
    return linkedin_url, github_url


async def _maybe_sync_user_profile_from_resume(
    db: AsyncSession,
    current_user: User,
    candidate_name: Optional[str],
    parsed: dict,
    raw_text: str,
) -> Optional[dict]:
    """
    If the uploaded resume belongs to the logged-in user (name match), sync
    parsed profile details into their User record (never overwrites email/role).
    """
    if not _resume_name_matches_user(candidate_name, current_user.name, raw_text):
        return None

    changed = False

    phone = (parsed.get("phone") or "").replace("\x00", "").strip()
    if phone and phone != current_user.phone:
        current_user.phone = phone[:50]
        changed = True

    skills = [str(s).strip() for s in (parsed.get("skills") or []) if str(s).strip()]
    if skills:
        dedup_skills = list(dict.fromkeys(skills))
        if dedup_skills != (current_user.skills or []):
            current_user.skills = dedup_skills
            changed = True

    exp_val = parsed.get("experience_years")
    if exp_val is not None:
        exp_float = float(exp_val)
        if exp_float > 0 or not current_user.experience_years:
            if exp_float != current_user.experience_years:
                current_user.experience_years = exp_float
                changed = True

    summary_text = ((parsed.get("sections") or {}).get("summary") or "").replace("\x00", "").strip()
    if summary_text:
        bio_clean = summary_text[:1500]
        if bio_clean != current_user.bio:
            current_user.bio = bio_clean
            changed = True

    linkedin_url, github_url = _extract_profile_links(raw_text)
    if linkedin_url and linkedin_url != current_user.linkedin_url:
        current_user.linkedin_url = linkedin_url[:255]
        changed = True
    if github_url and github_url != current_user.github_url:
        current_user.github_url = github_url[:255]
        changed = True

    if changed:
        await db.commit()
        await db.refresh(current_user)
    return UserProfile.model_validate(current_user).model_dump(mode="json")


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _parse_weight_config(raw_value: Optional[str], scoring_path: str = "five_factor") -> dict:
    if not raw_value:
        try:
            return screening_service.resolve_weight_config(scoring_path=scoring_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    try:
        payload = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid weight configuration JSON: {exc.msg}")
    if isinstance(payload, dict) and "weights" in payload:
        raw_weights = payload.get("weights", {})
        scoring_path = str(payload.get("scoring_path", payload.get("path", scoring_path)))
    elif isinstance(payload, dict):
        raw_weights = payload
    else:
        raise HTTPException(status_code=400, detail="Weight configuration must be a JSON object keyed by scoring factors.")
    try:
        return screening_service.resolve_weight_config(scoring_path=scoring_path, weights=raw_weights)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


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
    
    # DEF-040: never accept role from signup body; always assign least-privilege 'candidate'
    role = "candidate"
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
async def auth_me(current_user: User = Depends(get_current_user)):
    return {
        "status": "success",
        "user": UserProfile.model_validate(current_user)
    }

@api_router.get("/auth/profile")
async def get_user_profile(
    current_user: User = Depends(get_current_user),
):
    return {
        "status": "success",
        "profile": UserProfile.model_validate(current_user)
    }

@api_router.put("/auth/profile")
async def update_user_profile(
    profile_in: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    user = current_user
        
    # Update provided fields (allow clearing optional string fields with "")
    if profile_in.name is not None:
        clean_name = profile_in.name.strip()
        if not clean_name:
            raise HTTPException(status_code=422, detail="Name cannot be empty.")
        user.name = clean_name
    if profile_in.headline is not None:
        user.headline = profile_in.headline.strip() or None
    if profile_in.company is not None:
        user.company = profile_in.company.strip() or None
    if profile_in.phone is not None:
        user.phone = profile_in.phone.strip() or None
    if profile_in.location is not None:
        user.location = profile_in.location.strip() or None
    if profile_in.bio is not None:
        user.bio = profile_in.bio.strip() or None
    if profile_in.skills is not None:
        user.skills = [str(s).strip() for s in profile_in.skills if str(s).strip()]
    if profile_in.experience_years is not None:
        exp_val = float(profile_in.experience_years)
        if exp_val < 0:
            raise HTTPException(status_code=422, detail="Years of experience cannot be negative.")
        user.experience_years = exp_val
    if profile_in.linkedin_url is not None:
        user.linkedin_url = profile_in.linkedin_url.strip() or None
    if profile_in.github_url is not None:
        user.github_url = profile_in.github_url.strip() or None
        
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
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    if not _dev_endpoints_enabled():
        raise HTTPException(status_code=403, detail="Role switching is disabled outside development.")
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    content = await _read_validated_upload(file)
    raw_text = (resume_parser_service.extract_text_from_file(content, file.filename or "") or "").replace("\x00", "")
    parsed = resume_parser_service.parse_resume(raw_text)

    c_name = (candidate_name or parsed.get("candidate_name") or "Candidate").replace("\x00", "")
    c_email = (parsed.get("email") or "").replace("\x00", "") or None
    c_phone = (parsed.get("phone") or "").replace("\x00", "") or None

    db_resume = Resume(
        candidate_name=c_name,
        email=c_email,
        phone=c_phone,
        skills=parsed.get("skills", []),
        experience_years=parsed.get("experience_years", 3.0),
        raw_text=raw_text,
        extracted_data=parsed
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)

    updated_profile = await _maybe_sync_user_profile_from_resume(
        db, current_user, c_name, parsed, raw_text
    )
    resp_data = ResumeSchema.model_validate(db_resume)
    resp_data.profile_updated = updated_profile is not None
    resp_data.updated_profile = updated_profile
    return resp_data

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
async def get_jobs_with_stats(
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(JobPosting).order_by(JobPosting.id.desc()))
    jobs = result.scalars().all()

    evals_res = await db.execute(
        select(
            ScreeningEvaluation.job_id,
            ScreeningEvaluation.candidate_name,
            ScreeningEvaluation.overall_score,
        ).order_by(ScreeningEvaluation.overall_score.desc())
    )
    # Keep best score per (job_id, candidate_name) to match /jobs/{job_id}/screenings
    best_by_job_cand: dict = {}
    for row in evals_res:
        if row.job_id is None:
            continue
        key = (row.job_id, (row.candidate_name or "candidate").strip().lower())
        if key not in best_by_job_cand:
            best_by_job_cand[key] = float(row.overall_score or 0.0)

    eval_map: dict = {}
    for (j_id, _cand), score in best_by_job_cand.items():
        eval_map.setdefault(j_id, []).append(score)

    job_list = []
    for j in jobs:
        scores = eval_map.get(j.id, [])
        avg_sc = round(sum(scores) / len(scores), 1) if scores else 0.0
        job_list.append({
            "id": j.id,
            "title": j.title,
            "department": j.department or "Engineering",
            "description": j.description,
            "required_skills": j.required_skills or [],
            "optional_skills": j.optional_skills or [],
            "min_experience_years": j.min_experience_years or 0.0,
            "screened_count": len(scores),
            "avg_score": avg_sc,
            "created_at": j.created_at.strftime("%b %d, %Y") if j.created_at else ""
        })
    return job_list

@api_router.get("/jobs/{job_id}/screenings")
async def get_job_screenings(
    job_id: int,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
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

    # ── Deduplication: keep the BEST evaluation per candidate (by name, case-insensitive) ──
    # For candidates re-screened multiple times, only their highest score is shown.
    seen_candidates: dict = {}   # normalised_name → eval row
    for ev in evals:
        key = (ev.candidate_name or "candidate").strip().lower()
        if key not in seen_candidates:
            seen_candidates[key] = ev  # already ordered desc by score; first = best

    # Re-sort best evaluations by score descending (dict preserves insertion order in Py3.7+,
    # but explicit sort is safer)
    unique_evals = sorted(seen_candidates.values(), key=lambda e: e.overall_score, reverse=True)

    # ── Assign contiguous 1-based ranks ──
    screenings = []
    for rank, ev in enumerate(unique_evals, start=1):
        screenings.append({
            "rank": rank,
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
            "authenticity_score": ev.authenticity_score if ev.authenticity_score is not None else 100.0,
            "integrity_risk_score": ev.integrity_risk_score if ev.integrity_risk_score is not None else 0.0,
            "integrity_flags": ev.integrity_flags or [],
            "integrity_assessment": ev.integrity_assessment or {"findings": []},
            "integrity_detector_version": ev.integrity_detector_version,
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
        "total_screened": len(evals),
        "unique_candidates": len(screenings),
        "screenings": screenings
    }

@api_router.get("/screenings")
async def get_all_screenings(
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    # Fetch ordered best-first so the first occurrence per (candidate, job) is the highest score
    evals_res = await db.execute(
        select(ScreeningEvaluation)
        .order_by(ScreeningEvaluation.overall_score.desc())
        .limit(max(limit, 500))   # over-fetch to allow dedup before applying offset/limit
    )
    evals = evals_res.scalars().all()

    # Deduplicate: keep best score per (candidate_name, job_id) pair
    seen: dict = {}
    for ev in evals:
        key = ((ev.candidate_name or "candidate").strip().lower(), ev.job_id)
        if key not in seen:
            seen[key] = ev

    unique_evals = sorted(seen.values(), key=lambda e: e.overall_score, reverse=True)
    paginated = unique_evals[offset: offset + limit]

    screenings = []
    for rank, ev in enumerate(paginated, start=offset + 1):
        screenings.append({
            "rank": rank,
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
            "authenticity_score": ev.authenticity_score if ev.authenticity_score is not None else 100.0,
            "integrity_risk_score": ev.integrity_risk_score if ev.integrity_risk_score is not None else 0.0,
            "integrity_flags": ev.integrity_flags or [],
            "integrity_assessment": ev.integrity_assessment or {"findings": []},
            "integrity_detector_version": ev.integrity_detector_version,
            "explanation": ev.explanation or "",
            "created_at": ev.created_at.strftime("%Y-%m-%d %H:%M") if ev.created_at else "Recent"
        })
    return {
        "total": len(unique_evals),
        "screenings": screenings
    }

@api_router.delete("/screenings/clear")
@api_router.post("/screenings/clear")
async def clear_all_screenings(
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    """Clear all candidate screening evaluations from the database"""
    result = await db.execute(select(func.count(ScreeningEvaluation.id)))
    count = result.scalar() or 0
    await db.execute(delete(ScreeningEvaluation))
    await audit_service.record_event(
        db,
        "screenings_cleared",
        entity_type="screening_evaluation",
        actor_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        summary={"deleted_count": count},
        outcome="success",
    )
    await db.commit()
    return {
        "status": "success",
        "deleted_count": count,
        "message": f"Successfully cleared {count} candidate screening records."
    }

@api_router.get("/screenings/{evaluation_id}/resume-highlight")
async def get_screening_resume_highlight(
    evaluation_id: int,
    current_user: User = Depends(get_current_user),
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
    if not _is_recruiter(current_user):
        owner_email = ((resume.email if resume else None) or "").strip().lower()
        if not owner_email or owner_email != current_user.email.strip().lower():
            raise HTTPException(status_code=403, detail="Access denied to this resume highlight.")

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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Direct highlight viewer for a resume record by ID, optionally compared against a target job.
    """
    res_query = await db.execute(select(Resume).where(Resume.id == resume_id))
    resume = res_query.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume record not found.")
    if not _is_recruiter(current_user):
        owner_email = (resume.email or "").strip().lower()
        if not owner_email or owner_email != current_user.email.strip().lower():
            raise HTTPException(status_code=403, detail="Access denied to this resume highlight.")

    matched_skills = []
    missing_skills = []
    job_title = "General Position"

    if job_id:
        j_query = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
        job = j_query.scalar_one_or_none()
        if job:
            job_title = job.title
            req_list = job.required_skills or []
            cand_norm_lower = {
                resume_parser_service.normalize_skill(s).strip().lower()
                for s in (resume.skills or [])
            }
            matched_skills = [
                s for s in req_list
                if resume_parser_service.normalize_skill(s).strip().lower() in cand_norm_lower
            ]
            missing_skills = [
                s for s in req_list
                if resume_parser_service.normalize_skill(s).strip().lower() not in cand_norm_lower
            ]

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
async def create_job(
    job_in: JobCreate,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    job = JobPosting(**job_in.model_dump())
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job

@api_router.post("/jobs/sync-live")
async def sync_live_jobs(
    limit: int = 8,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    live_res = live_job_fetcher_service.fetch_remote_tech_jobs(limit=limit)
    live_jobs = live_res.get("jobs", []) if isinstance(live_res, dict) else (live_res or [])
    added_jobs = []
    skipped = 0
    for j_data in live_jobs:
        title = (j_data.get("title") or "").strip()
        if not title:
            continue
        # Deduplication check: skip if a job with this exact title already exists
        existing_res = await db.execute(
            select(JobPosting).where(JobPosting.title == title).limit(1)
        )
        if existing_res.scalar_one_or_none():
            skipped += 1
            continue
        job = JobPosting(
            title=title,
            department=j_data.get("department", "Live Opening"),
            description=j_data.get("description") or j_data.get("requirements") or "",
            required_skills=j_data.get("required_skills", []),
            optional_skills=j_data.get("optional_skills", []),
            min_experience_years=j_data.get("min_experience_years", 3.0)
        )
        db.add(job)
        added_jobs.append(job)
    await db.commit()
    return {
        "status": "success",
        "synced_count": len(added_jobs),
        "skipped_duplicates": skipped,
        "message": f"Synced {len(added_jobs)} new openings, skipped {skipped} duplicates."
    }

@api_router.post("/screen")
async def screen_candidate(
    resume_id: int = Form(...),
    job_id: int = Form(...),
    weight_config: Optional[str] = Form(None),
    current_user: User = Depends(require_recruiter),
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
        integrity_assessed_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        integrity_detector_version=(ext_data.get("integrity_assessment") or {}).get("detector_version") or "resume-integrity-v1",
        matched_skills=eval_result["matched_skills"],
        missing_skills=eval_result["missing_skills"],
        is_duplicate=eval_result["is_duplicate"],
        explanation=eval_result["explanation"]
    )
    db.add(db_eval)
    await db.flush()

    await audit_service.record_event(
        db,
        "screening_created",
        entity_type="screening_evaluation",
        entity_id=db_eval.id,
        summary={
            "resume_id": db_eval.resume_id,
            "job_id": db_eval.job_id,
            "overall_score": round(eval_result["overall_score"], 2),
            "integrity_risk_score": db_eval.integrity_risk_score,
            "scoring_path": "five_factor",
            "effective_weights": eval_result.get("effective_weights"),
        },
        outcome="success",
    )
    await db.commit()
    await db.refresh(db_eval)

    return {
        "evaluation_id": db_eval.id,
        "resume_id": resume.id,
        "job_id": job.id,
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
        "integrity_flags": db_eval.integrity_flags or [],
        "integrity_assessment": db_eval.integrity_assessment or {"findings": []},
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
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    raw_text = ""
    if file:
        content = await _read_validated_upload(file)
        raw_text = resume_parser_service.extract_text_from_file(content, file.filename or "")
    elif resume_text:
        raw_text = resume_text
    else:
        raise HTTPException(status_code=400, detail="Please upload a resume file or paste resume text.")

    raw_text = (raw_text or "").replace("\x00", "")
    parsed = resume_parser_service.parse_resume(raw_text)
    c_name = (candidate_name or parsed.get("candidate_name") or "Candidate").replace("\x00", "")
    c_email = (parsed.get("email") or "").replace("\x00", "") if parsed.get("email") else None
    c_phone = (parsed.get("phone") or "").replace("\x00", "") if parsed.get("phone") else None

    # Save Resume
    db_resume = Resume(
        candidate_name=c_name,
        email=c_email,
        phone=c_phone,
        skills=parsed.get("skills", []),
        experience_years=parsed.get("experience_years", 3.0),
        raw_text=raw_text,
        extracted_data=parsed
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)

    # Resolve Target Job (DEF-053: explicit unknown job_id must return 404)
    job = None
    if job_id is not None:
        j_query = await db.execute(select(JobPosting).where(JobPosting.id == job_id))
        job = j_query.scalar_one_or_none()
        if not job:
            raise HTTPException(status_code=404, detail=f"Job posting {job_id} not found.")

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
        integrity_assessed_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        integrity_detector_version=(parsed.get("integrity_assessment") or {}).get("detector_version") or "resume-integrity-v1",
        matched_skills=eval_result["matched_skills"],
        missing_skills=eval_result["missing_skills"],
        is_duplicate=eval_result["is_duplicate"],
        explanation=eval_result["explanation"]
    )
    db.add(db_eval)
    await db.flush()

    await audit_service.record_event(
        db,
        "screening_created",
        entity_type="screening_evaluation",
        entity_id=db_eval.id,
        summary={
            "resume_id": db_eval.resume_id,
            "job_id": db_eval.job_id,
            "overall_score": round(eval_result["overall_score"], 2),
            "integrity_risk_score": db_eval.integrity_risk_score,
            "scoring_path": "five_factor",
            "effective_weights": eval_result.get("effective_weights"),
            "source": "screen_upload",
        },
        outcome="success",
    )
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
    roadmap_data = roadmap_service.generate_skill_roadmap(
        missing_skills=eval_result["missing_skills"],
        target_role=job.title,
        experience_years=parsed.get("experience_years", 3.0),
        candidate_skills=parsed.get("skills", []),
        job_description=job.description
    )

    updated_profile = await _maybe_sync_user_profile_from_resume(
        db, current_user, c_name, parsed, raw_text
    )

    return {
        "evaluation_id": db_eval.id,
        "resume_id": db_resume.id,
        "job_id": job.id,
        "candidate_name": c_name,
        "email": parsed.get("email"),
        "profile_updated": updated_profile is not None,
        "updated_profile": updated_profile,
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
    min_quality_score: Optional[float] = Form(None),
    current_user: User = Depends(require_recruiter),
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
async def get_dashboard_stats(
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    recruiter_filter = ScreeningEvaluation.eval_type == "recruiter_screening"
    total_resumes = (await db.execute(select(func.count(Resume.id)))).scalar() or 0
    total_jobs = (await db.execute(select(func.count(JobPosting.id)))).scalar() or 0
    avg_score = (await db.execute(
        select(func.avg(ScreeningEvaluation.overall_score)).where(
            ScreeningEvaluation.is_duplicate == 0,
            recruiter_filter,
        )
    )).scalar() or 0.0
    duplicates = (await db.execute(
        select(func.count(ScreeningEvaluation.id)).where(
            ScreeningEvaluation.is_duplicate == 1,
            recruiter_filter,
        )
    )).scalar() or 0

    evals_scores_res = await db.execute(
        select(ScreeningEvaluation.overall_score).where(
            ScreeningEvaluation.is_duplicate == 0,
            recruiter_filter,
        )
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
        select(ScreeningEvaluation)
        .where(recruiter_filter)
        .order_by(ScreeningEvaluation.id.desc())
        .limit(15)
    )
    recent_evals = recent_evals_res.scalars().all()
    recent_screenings = []
    for ev in recent_evals:
        recent_screenings.append({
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
            "authenticity_score": ev.authenticity_score if ev.authenticity_score is not None else 100.0,
            "integrity_risk_score": ev.integrity_risk_score if ev.integrity_risk_score is not None else 0.0,
            "integrity_flags": ev.integrity_flags or [],
            "integrity_assessment": ev.integrity_assessment or {"findings": []},
            "integrity_detector_version": ev.integrity_detector_version,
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    raw_text = ""
    if file:
        content = await _read_validated_upload(file)
        raw_text = resume_parser_service.extract_text_from_file(content, file.filename or "")
    elif resume_text:
        raw_text = resume_text
    else:
        raise HTTPException(status_code=400, detail="Please upload a resume file or paste resume text.")
    raw_text = (raw_text or "").replace("\x00", "")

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
            min_exp = j_obj.min_experience_years or 0.0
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
    c_name = (parsed.get("candidate_name") or parsed.get("name") or "Candidate").replace("\x00", "")
    email_val = (parsed.get("email") or "").replace("\x00", "") or None
    phone_val = (parsed.get("phone") or "").replace("\x00", "") or None

    db_resume = Resume(
        candidate_name=c_name,
        email=email_val,
        phone=phone_val,
        experience_years=parsed.get("experience_years", 3.0),
        skills=parsed.get("skills", []),
        raw_text=raw_text,
        extracted_data=parsed
    )
    db.add(db_resume)
    await db.commit()
    await db.refresh(db_resume)

    integrity_data = parsed.get("integrity_assessment") or {"findings": []}
    auth_score = parsed.get("authenticity_score", 100.0)
    risk_score = parsed.get("integrity_risk_score", max(0.0, 100.0 - float(auth_score)))

    db_eval = ScreeningEvaluation(
        resume_id=db_resume.id,
        job_id=job_id,
        candidate_name=c_name,
        job_title=target_role_title,
        overall_score=report["overall_score"],
        semantic_similarity=report.get("semantic_score", 80.0),
        skill_match_score=report.get("skill_score", 80.0),
        experience_score=report.get("experience_score", 80.0),
        authenticity_score=auth_score,
        integrity_risk_score=risk_score,
        integrity_flags=parsed.get("integrity_flags") or [],
        integrity_assessment=integrity_data,
        integrity_assessed_at=_utc_now(),
        integrity_detector_version=integrity_data.get("detector_version") or "resume-integrity-v1",
        matched_skills=report.get("matched_skills", []),
        missing_skills=report.get("missing_skills", []),
        is_duplicate=0,
        eval_type="candidate_optimizer",
        explanation="Candidate self-optimization screening evaluation."
    )
    db.add(db_eval)
    await db.flush()
    await audit_service.record_event(
        db,
        "screening_created",
        entity_type="screening_evaluation",
        entity_id=db_eval.id,
        summary={
            "resume_id": db_resume.id,
            "job_id": job_id,
            "overall_score": round(report["overall_score"], 2),
            "integrity_risk_score": risk_score,
            "scoring_path": "three_factor",
            "effective_weights": report.get("effective_weights"),
            "source": "candidate_optimize",
        },
        outcome="success",
    )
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
    report["job_title"] = target_role_title
    report["candidate_name"] = c_name
    report["email"] = email_val or "candidate@example.com"
    report["phone"] = phone_val or "Not provided"
    report["authenticity_score"] = auth_score
    report["integrity_risk_score"] = risk_score
    report["integrity_flags"] = parsed.get("integrity_flags") or []
    report["integrity_assessment"] = integrity_data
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

    updated_profile = await _maybe_sync_user_profile_from_resume(
        db, current_user, c_name, parsed, raw_text
    )
    report["profile_updated"] = updated_profile is not None
    report["updated_profile"] = updated_profile
    return report

@api_router.post("/candidate/skill-roadmap")
async def generate_candidate_skill_roadmap(
    missing_skills: Optional[str] = Form(""),
    target_role: Optional[str] = Form("Target Position"),
    experience_years: Optional[float] = Form(3.0),
    job_description: Optional[str] = Form(""),
    current_user: User = Depends(get_current_user),
):
    """Personalized Skill-Gap Learning Roadmap Generator with Curated Resources and Projects."""
    import json
    cleaned_missing = (missing_skills or "").strip()
    skills_list = []
    if cleaned_missing:
        if cleaned_missing.startswith("["):
            try:
                parsed_list = json.loads(cleaned_missing)
                if isinstance(parsed_list, list):
                    skills_list = [str(s).strip() for s in parsed_list if str(s).strip()]
                else:
                    skills_list = [cleaned_missing]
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
    quality_score: float = Form(80.0),
    current_user: User = Depends(require_recruiter),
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
    recruiter_notes: Optional[str] = Form(""),
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    """Gap 12: Human-in-the-Loop Recruiter Decision Recording"""
    normalized_decision = (decision or "SHORTLIST").strip().upper()
    allowed_decisions = {"SHORTLIST", "INTERVIEW", "REJECT", "OFFER", "REVIEW"}
    if normalized_decision not in allowed_decisions:
        raise HTTPException(status_code=422, detail=f"Invalid decision. Must be one of: {', '.join(sorted(allowed_decisions))}")

    # DEF-054: verify evaluation_id exists before recording decision or writing audit log
    ev_res = await db.execute(select(ScreeningEvaluation).where(ScreeningEvaluation.id == evaluation_id))
    if not ev_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Screening evaluation not found.")

    res = recruiter_intelligence_service.record_human_decision(
        evaluation_id=evaluation_id,
        recruiter_name=recruiter_name,
        decision=normalized_decision,
        recruiter_notes=recruiter_notes or ""
    )
    await audit_service.record_event(
        db,
        "human_decision_recorded",
        entity_type="screening_evaluation",
        entity_id=evaluation_id,
        actor_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        summary={
            "decision": normalized_decision,
            "recruiter_name": (recruiter_name or "Lead Recruiter")[:100],
            "notes_length": len(recruiter_notes or ""),
        },
        outcome="success",
    )
    await db.commit()
    return res

@api_router.post("/recruiter/generate-email")
async def generate_recruiter_email(
    candidate_name: str = Form("Candidate"),
    candidate_email: str = Form("candidate@example.com"),
    job_title: str = Form("Position"),
    overall_score: float = Form(80.0),
    matched_skills: str = Form(""),
    email_type: str = Form("shortlist"),
    current_user: User = Depends(require_recruiter),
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
    current_user: User = Depends(require_recruiter),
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
async def get_comparative_benchmarks(current_user: User = Depends(require_recruiter)):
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    query = select(JobApplication)
    if _is_recruiter(current_user):
        if user_email:
            query = query.where(func.lower(JobApplication.user_email) == user_email.strip().lower())
    else:
        me = current_user.email.strip().lower()
        if user_email and user_email.strip().lower() != me:
            raise HTTPException(status_code=403, detail="Cannot access another user's applications.")
        query = query.where(func.lower(JobApplication.user_email) == me)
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    query = select(JobApplication)
    if _is_recruiter(current_user):
        if user_email:
            query = query.where(func.lower(JobApplication.user_email) == user_email.strip().lower())
    else:
        me = current_user.email.strip().lower()
        if user_email and user_email.strip().lower() != me:
            raise HTTPException(status_code=403, detail="Cannot access another user's application stats.")
        query = query.where(func.lower(JobApplication.user_email) == me)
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

def _assert_app_owner_or_recruiter(app: JobApplication, current_user: User) -> None:
    if _is_recruiter(current_user):
        return
    if app.user_id is not None and app.user_id == current_user.id:
        return
    if (app.user_email or "").strip().lower() == current_user.email.strip().lower():
        return
    raise HTTPException(status_code=403, detail="Access denied to this application.")


@api_router.post("/applications", response_model=ApplicationSchema)
async def create_application(
    app_in: ApplicationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    now = datetime.datetime.utcnow()
    if _is_recruiter(current_user) and app_in.user_email:
        normalized_email = app_in.user_email.strip().lower()
        user_res = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
        found_user = user_res.scalar_one_or_none()
        user_id = found_user.id if found_user else None
    else:
        normalized_email = current_user.email.strip().lower()
        user_id = current_user.id
        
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
async def get_application(
    app_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
    return app

@api_router.put("/applications/{app_id}", response_model=ApplicationSchema)
async def update_application(
    app_id: int,
    app_in: ApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
        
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
        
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
        
    app.reminder_completed = 1 if (app.reminder_completed or 0) == 0 else 0
    app.updated_at = datetime.datetime.utcnow()
    
    await db.commit()
    await db.refresh(app)
    return app

@api_router.patch("/applications/{app_id}/notes", response_model=ApplicationSchema)
async def update_application_notes(
    app_id: int,
    notes_in: ApplicationNotesUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
        
    app.notes = notes_in.notes
    app.updated_at = datetime.datetime.utcnow()
    await db.commit()
    await db.refresh(app)
    return app

@api_router.delete("/applications/{app_id}")
async def delete_application(
    app_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(JobApplication).where(JobApplication.id == app_id))
    app = res.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    _assert_app_owner_or_recruiter(app, current_user)
        
    await db.delete(app)
    await db.commit()
    return {"status": "success", "message": f"Application {app_id} deleted successfully"}

@api_router.post("/applications/seed-demo")
async def seed_demo_applications(
    user_email: Optional[str] = "candidate@ats.ai",
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db)
):
    """Seed the user's scenario: 3 applied, 1 interview scheduled, and 1 follow up reminder"""
    if not _dev_endpoints_enabled():
        raise HTTPException(status_code=403, detail="Demo seeding is disabled outside development.")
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


# ===========================================================================
# Part C — Audit Log Routes
# ===========================================================================

@api_router.get("/audit-logs")
async def get_audit_logs_route(
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db),
):
    """Return audit log entries (recruiter-only via Authorization: Bearer)."""
    limit = max(1, min(limit, 500))
    logs = await audit_service.get_audit_logs(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )
    return {
        "total": len(logs),
        "limit": limit,
        "offset": offset,
        "logs": [
            {
                "id": log.id,
                "event_type": log.event_type,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "actor_email": log.actor_email,
                "actor_role": log.actor_role,
                "summary": log.summary,
                "outcome": log.outcome,
                "created_at": log.created_at.strftime("%Y-%m-%d %H:%M:%S") if log.created_at else None,
            }
            for log in logs
        ],
    }


# ===========================================================================
# Part D — Candidate Contestability / Dispute Routes
# ===========================================================================

@api_router.post("/disputes")
async def submit_dispute(
    evaluation_id: int = Form(...),
    candidate_email: str = Form(...),
    reason_category: str = Form(...),
    explanation: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Candidate submits a dispute for a screening evaluation result (Bearer auth required)."""
    # --- Validate reason category ---
    reason_category = (reason_category or "").strip().lower()
    if reason_category not in DISPUTE_REASON_CATEGORIES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid reason_category. Must be one of: {', '.join(DISPUTE_REASON_CATEGORIES)}",
        )

    # --- Validate explanation length ---
    explanation = (explanation or "").strip()
    if len(explanation) < 10:
        raise HTTPException(status_code=422, detail="Explanation must be at least 10 characters.")
    if len(explanation) > 2000:
        raise HTTPException(status_code=422, detail="Explanation must not exceed 2000 characters.")

    # --- Sanitise email ---
    candidate_email = (candidate_email or "").strip().lower()[:255]
    if not candidate_email:
        raise HTTPException(status_code=422, detail="candidate_email is required.")

    # --- Token-based identity check (DEF-039, DEF-041, DEF-049) ---
    actor_id = current_user.id
    if not _is_recruiter(current_user) and current_user.email.strip().lower() != candidate_email:
        raise HTTPException(
            status_code=403,
            detail="Token identity does not match the supplied candidate_email.",
        )

    # --- Verify evaluation exists ---
    ev_res = await db.execute(
        select(ScreeningEvaluation).where(ScreeningEvaluation.id == evaluation_id)
    )
    evaluation = ev_res.scalar_one_or_none()
    if not evaluation:
        raise HTTPException(status_code=404, detail="Screening evaluation not found.")

    # --- Ownership check: email must match the resume on file ---
    resume_res = await db.execute(
        select(Resume).where(Resume.id == evaluation.resume_id)
    )
    resume = resume_res.scalar_one_or_none()
    if resume and resume.email:
        stored_email = (resume.email or "").strip().lower()
        if stored_email and stored_email != candidate_email:
            raise HTTPException(
                status_code=403,
                detail="You can only dispute evaluations that belong to your own resume.",
            )

    # --- Check for duplicate open dispute ---
    existing_res = await db.execute(
        select(ScreeningDispute).where(
            ScreeningDispute.evaluation_id == evaluation_id,
            ScreeningDispute.candidate_email == candidate_email,
            ScreeningDispute.status.in_(["submitted", "under_review"]),
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"An open dispute (id={existing.id}, status={existing.status}) already exists for this evaluation.",
        )

    now = _utc_now()
    dispute = ScreeningDispute(
        evaluation_id=evaluation_id,
        candidate_email=candidate_email,
        reason_category=reason_category,
        explanation=explanation,
        status="submitted",
        submitted_at=now,
        updated_at=now,
    )
    db.add(dispute)
    await db.flush()

    await audit_service.record_event(
        db,
        "dispute_submitted",
        entity_type="screening_dispute",
        entity_id=dispute.id,
        actor_id=actor_id,
        actor_email=candidate_email,
        actor_role="candidate",
        summary={
            "evaluation_id": evaluation_id,
            "reason_category": reason_category,
            "explanation_length": len(explanation),
        },
        outcome="success",
    )
    await db.commit()
    await db.refresh(dispute)

    return {
        "status": "success",
        "dispute_id": dispute.id,
        "evaluation_id": dispute.evaluation_id,
        "candidate_email": dispute.candidate_email,
        "reason_category": dispute.reason_category,
        "dispute_status": dispute.status,
        "submitted_at": dispute.submitted_at.strftime("%Y-%m-%d %H:%M:%S"),
        "message": "Your dispute has been submitted and will be reviewed by a recruiter.",
    }


@api_router.get("/disputes/my")
async def get_my_disputes(
    candidate_email: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Candidate views their own disputes (Bearer auth required)."""
    candidate_email = (candidate_email or "").strip().lower()
    if not candidate_email:
        raise HTTPException(status_code=422, detail="candidate_email is required.")

    if not _is_recruiter(current_user) and current_user.email.strip().lower() != candidate_email:
        raise HTTPException(status_code=403, detail="Token identity does not match candidate_email.")

    res = await db.execute(
        select(ScreeningDispute)
        .where(ScreeningDispute.candidate_email == candidate_email)
        .order_by(ScreeningDispute.submitted_at.desc())
    )
    disputes = res.scalars().all()
    return {
        "candidate_email": candidate_email,
        "total": len(disputes),
        "disputes": [
            {
                "dispute_id": d.id,
                "evaluation_id": d.evaluation_id,
                "reason_category": d.reason_category,
                "explanation": d.explanation,
                "status": d.status,
                "reviewer_response": d.reviewer_response,
                "submitted_at": d.submitted_at.strftime("%Y-%m-%d %H:%M:%S") if d.submitted_at else None,
                "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M:%S") if d.updated_at else None,
            }
            for d in disputes
        ],
    }


@api_router.get("/disputes")
async def get_all_disputes(
    status_filter: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db),
):
    """Recruiter views all disputes (requires recruiter Bearer token)."""

    q = select(ScreeningDispute)
    if status_filter:
        q = q.where(ScreeningDispute.status == status_filter.strip().lower())
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    q = q.order_by(ScreeningDispute.submitted_at.desc()).limit(limit).offset(offset)
    res = await db.execute(q)
    disputes = res.scalars().all()

    return {
        "total": len(disputes),
        "disputes": [
            {
                "dispute_id": d.id,
                "evaluation_id": d.evaluation_id,
                "candidate_email": d.candidate_email,
                "reason_category": d.reason_category,
                "explanation": d.explanation,
                "status": d.status,
                "reviewer_response": d.reviewer_response,
                "reviewer_email": d.reviewer_email,
                "submitted_at": d.submitted_at.strftime("%Y-%m-%d %H:%M:%S") if d.submitted_at else None,
                "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M:%S") if d.updated_at else None,
            }
            for d in disputes
        ],
    }


@api_router.put("/disputes/{dispute_id}/review")
async def review_dispute(
    dispute_id: int,
    new_status: str = Form(...),
    reviewer_response: str = Form(...),
    current_user: User = Depends(require_recruiter),
    db: AsyncSession = Depends(get_db),
):
    """
    Recruiter updates a dispute status and adds a reviewer response.

    Valid status transitions:
      submitted     → under_review
      under_review  → resolved | rejected
    """
    reviewer_email = current_user.email
    reviewer_id = current_user.id

    # --- Fetch dispute ---
    d_res = await db.execute(
        select(ScreeningDispute).where(ScreeningDispute.id == dispute_id)
    )
    dispute = d_res.scalar_one_or_none()
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found.")

    # --- Validate transition ---
    new_status = (new_status or "").strip().lower()
    allowed = DISPUTE_STATUS_TRANSITIONS.get(dispute.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot transition from '{dispute.status}' to '{new_status}'. Allowed: {sorted(allowed) or 'none (terminal state)'}",
        )

    # --- Validate reviewer response ---
    reviewer_response = (reviewer_response or "").strip()
    if len(reviewer_response) < 5:
        raise HTTPException(status_code=422, detail="reviewer_response must be at least 5 characters.")

    old_status = dispute.status
    dispute.status = new_status
    dispute.reviewer_response = reviewer_response[:5000]
    dispute.reviewer_id = reviewer_id
    dispute.reviewer_email = reviewer_email
    dispute.updated_at = _utc_now()
    await db.flush()

    await audit_service.record_event(
        db,
        "dispute_status_updated",
        entity_type="screening_dispute",
        entity_id=dispute.id,
        actor_id=reviewer_id,
        actor_email=reviewer_email,
        actor_role="recruiter",
        summary={
            "evaluation_id": dispute.evaluation_id,
            "old_status": old_status,
            "new_status": new_status,
        },
        outcome="success",
    )
    await db.commit()
    await db.refresh(dispute)

    return {
        "status": "success",
        "dispute_id": dispute.id,
        "evaluation_id": dispute.evaluation_id,
        "dispute_status": dispute.status,
        "reviewer_response": dispute.reviewer_response,
        "updated_at": dispute.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
    }
