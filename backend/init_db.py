import os
import sys
import asyncio
import logging

# Ensure backend directory is in sys.path for both local host and docker execution
current_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.join(current_dir, "backend") if os.path.exists(os.path.join(current_dir, "backend")) else current_dir
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import engine, Base, AsyncSessionLocal, ensure_screening_integrity_columns
from app.core.qdrant import init_qdrant_collection
from app.models.db_models import User, JobPosting, Resume, ScreeningEvaluation, JobApplication
from app.services.auth_service import hash_password
from app.services.screening_service import screening_service
from app.services.resume_parser import resume_parser_service
from sqlalchemy.future import select

try:
    from models.generate_onnx import ensure_model_files
except ImportError:
    from backend.models.generate_onnx import ensure_model_files

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SAMPLE_JOBS = [
    {
        "title": "Senior Python Backend Engineer",
        "department": "Core Engineering",
        "description": "We are seeking an experienced Senior Python Backend Engineer to build high-performance microservices using FastAPI, PostgreSQL, and Docker. Experience with vector databases like Qdrant and ONNX runtime is a major plus.",
        "required_skills": ["Python", "FastAPI", "Docker", "PostgreSQL"],
        "optional_skills": ["Qdrant", "Redis", "AWS", "ONNX"],
        "min_experience_years": 3.0
    },
    {
        "title": "Lead Data Scientist / NLP Specialist",
        "department": "AI Research",
        "description": "Looking for a Data Scientist specializing in Natural Language Processing (NLP), transformer embeddings, spaCy, and model deployment using ONNX. Must have strong PyTorch background.",
        "required_skills": ["Python", "Machine Learning", "PyTorch", "NLP", "spaCy"],
        "optional_skills": ["ONNX", "Docker", "Qdrant"],
        "min_experience_years": 4.0
    }
]

SAMPLE_RESUMES = [
    {
        "candidate_name": "Alex Mercer",
        "email": "alex.mercer@dev.io",
        "raw_text": """
        Alex Mercer - Senior Software Engineer
        Email: alex.mercer@dev.io | Phone: +1-555-0192

        SUMMARY:
        Results-driven Backend Engineer with 5 years experience designing microservices in Python, FastAPI, Docker, and PostgreSQL.

        WORK EXPERIENCE:
        Senior Backend Developer | CloudScale Systems (2021 - Present)
        - Engineered scalable RESTful microservices using FastAPI, SQLAlchemy, and AsyncPG serving 2M daily API calls.
        - Containerized backend workloads using Docker and Kubernetes, reducing deployment time by 40%.
        - Integrated PostgreSQL relational databases and Qdrant vector database for semantic search features.

        TECHNICAL SKILLS:
        Python, FastAPI, Docker, PostgreSQL, Qdrant, SQL, Git, REST API, System Design, Linux, Microservices.

        EDUCATION:
        Bachelor of Science in Computer Science | Tech University (2017 - 2021)
        """
    },
    {
        "candidate_name": "Dr. Sarah Chen",
        "email": "sarah.chen@ai-labs.org",
        "raw_text": """
        Dr. Sarah Chen - Principal NLP & ML Engineer
        Email: sarah.chen@ai-labs.org | Phone: +1-555-8831

        SUMMARY:
        AI Researcher & NLP Specialist with 6+ years experience in deep learning, transformer fine-tuning, PyTorch, spaCy, and ONNX Runtime CPU optimization.

        WORK EXPERIENCE:
        Lead ML Engineer | NeuralTech Labs (2019 - Present)
        - Fine-tuned BERT and Sentence-Transformer embeddings for semantic similarity scoring.
        - Exported PyTorch models to ONNX format for 4x faster CPU inference in production servers.
        - Built custom spaCy NLP pipelines for entity extraction and resume parsing.

        TECHNICAL SKILLS:
        Python, Machine Learning, PyTorch, NLP, spaCy, ONNX, Qdrant, Docker, AWS.

        EDUCATION:
        Ph.D. in Artificial Intelligence | Stanford University (2015 - 2019)
        """
    }
]

async def initialize_system():
    try:
        logger.info("Step 1: Ensuring ONNX starter files exist...")
        ensure_model_files()

        logger.info("Step 2: Initializing PostgreSQL database tables...")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        logger.info("Step 3: Ensuring integrity columns exist on screening_evaluations...")
        await ensure_screening_integrity_columns()

        logger.info("Step 4: Initializing Qdrant vector database collection...")
        try:
            init_qdrant_collection()
        except Exception as q_err:
            logger.warning(f"Qdrant collection setup note: {q_err}")

        logger.info("Step 4: Seeding default Recruiter & Candidate Accounts...")
        async with AsyncSessionLocal() as db:
            default_users = [
                {"name": "Sarah Jenkins", "email": "recruiter@ats.ai", "password": "recruiter123", "role": "recruiter"},
                {"name": "Alex Mercer", "email": "candidate@ats.ai", "password": "candidate123", "role": "candidate"}
            ]
            for u in default_users:
                res = await db.execute(select(User).where(User.email == u["email"]))
                if not res.scalar_one_or_none():
                    db.add(User(
                        name=u["name"],
                        email=u["email"],
                        password_hash=hash_password(u["password"]),
                        role=u["role"]
                    ))
            await db.commit()

            logger.info("Step 5: Seeding sample Job Descriptions, Resumes, and Evaluations (idempotent)...")
            jobs_list = []
            for j_data in SAMPLE_JOBS:
                existing_j = await db.execute(select(JobPosting).where(JobPosting.title == j_data["title"]).limit(1))
                j = existing_j.scalar_one_or_none()
                if not j:
                    j = JobPosting(**j_data)
                    db.add(j)
                    await db.commit()
                    await db.refresh(j)
                jobs_list.append(j)

            for r_data in SAMPLE_RESUMES:
                existing_r = await db.execute(select(Resume).where(Resume.email == r_data["email"]).limit(1))
                if existing_r.scalar_one_or_none():
                    continue
                parsed = resume_parser_service.parse_resume(r_data["raw_text"])
                r = Resume(
                    candidate_name=r_data["candidate_name"],
                    email=r_data["email"],
                    phone=parsed.get("phone"),
                    skills=parsed.get("skills", []),
                    experience_years=parsed.get("experience_years", 5.0),
                    raw_text=r_data["raw_text"],
                    extracted_data=parsed
                )
                db.add(r)
                await db.commit()
                await db.refresh(r)

                if jobs_list:
                    target_job = jobs_list[0]
                    eval_result = screening_service.evaluate_candidate(
                        resume_id=r.id,
                        job_id=target_job.id,
                        candidate_name=r.candidate_name,
                        job_title=target_job.title,
                        resume_text=r.raw_text,
                        extracted_skills=r.skills or [],
                        experience_candidate=r.experience_years or 0.0,
                        sections=parsed.get("sections", {}),
                        job_description=target_job.description,
                        required_skills=target_job.required_skills or [],
                        optional_skills=target_job.optional_skills or [],
                        min_experience_job=target_job.min_experience_years or 0.0
                    )

                    fb = eval_result.get("factor_breakdown", {})
                    db_eval = ScreeningEvaluation(
                        resume_id=r.id,
                        job_id=target_job.id,
                        candidate_name=r.candidate_name,
                        job_title=target_job.title,
                        overall_score=eval_result.get("overall_score", 0.0),
                        semantic_similarity=fb.get("semantic_similarity", eval_result.get("semantic_similarity", 0.0)),
                        skill_match_score=fb.get("skill_match_score", eval_result.get("skill_match_score", 0.0)),
                        experience_score=fb.get("experience_score", eval_result.get("experience_score", 0.0)),
                        matched_skills=eval_result.get("matched_skills", []),
                        missing_skills=eval_result.get("missing_skills", []),
                        is_duplicate=1 if eval_result.get("is_duplicate") else 0,
                        explanation=eval_result.get("explanation", "")
                    )
                    db.add(db_eval)
                    await db.commit()

            logger.info("Step 6: Seeding candidate Personal Job Application Tracker demo data...")
            app_res = await db.execute(select(JobApplication).where(JobApplication.user_email == "candidate@ats.ai"))
            if not app_res.scalars().first():
                import datetime
                now = datetime.datetime.utcnow()
                cand_user = await db.execute(select(User).where(User.email == "candidate@ats.ai"))
                cand = cand_user.scalar_one_or_none()
                cand_id = cand.id if cand else None
                
                demo_tracker_items = [
                    JobApplication(
                        user_id=cand_id,
                        user_email="candidate@ats.ai",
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
                        ]
                    ),
                    JobApplication(
                        user_id=cand_id,
                        user_email="candidate@ats.ai",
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
                        ]
                    ),
                    JobApplication(
                        user_id=cand_id,
                        user_email="candidate@ats.ai",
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
                        ]
                    ),
                    JobApplication(
                        user_id=cand_id,
                        user_email="candidate@ats.ai",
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
                        ]
                    ),
                    JobApplication(
                        user_id=cand_id,
                        user_email="candidate@ats.ai",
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
                        ]
                    )
                ]
                for item in demo_tracker_items:
                    db.add(item)
                await db.commit()

        logger.info("Initialization & Seeding complete! System is ready to use.")
    except Exception as e:
        logger.error(f"Database initialization error: {e}")
        logger.info("Note: If Docker containers are starting up, please ensure Docker Desktop is running and execute 'docker compose up -d'.")

if __name__ == "__main__":
    asyncio.run(initialize_system())
