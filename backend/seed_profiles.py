import asyncio
import json
from sqlalchemy import text
from app.core.database import AsyncSessionLocal

async def seed_profiles():
    candidate_skills = json.dumps(["Python", "FastAPI", "Docker", "Kubernetes", "PyTorch", "PostgreSQL", "Qdrant", "Redis", "TypeScript", "AWS"])
    recruiter_skills = json.dumps(["Technical Sourcing", "ATS Optimization", "Executive Hiring", "Candidate Experience", "Salary Benchmarking", "Data-Driven Hiring"])

    async with AsyncSessionLocal() as db:
        await db.execute(text("""
            UPDATE users SET 
                headline = :headline,
                company = :company,
                phone = :phone,
                location = :location,
                bio = :bio,
                skills = CAST(:skills AS json),
                experience_years = :exp,
                linkedin_url = :linkedin,
                github_url = :github
            WHERE email = 'candidate@ats.ai'
        """), {
            "headline": "Senior Full-Stack & Machine Learning Software Engineer",
            "company": "Open to Opportunities / Ex-Stripe",
            "phone": "+1 (415) 890-2341",
            "location": "San Francisco, CA (Hybrid / Remote)",
            "bio": "Senior Software Engineer with 6+ years of experience specializing in high-throughput distributed systems, scalable microservices, PyTorch ML inference, and modern cloud infrastructure.",
            "skills": candidate_skills,
            "exp": 6.5,
            "linkedin": "https://linkedin.com/in/alex-mercer-engineer",
            "github": "https://github.com/alexmercer-dev"
        })

        await db.execute(text("""
            UPDATE users SET 
                headline = :headline,
                company = :company,
                phone = :phone,
                location = :location,
                bio = :bio,
                skills = CAST(:skills AS json),
                experience_years = :exp,
                linkedin_url = :linkedin,
                github_url = :github
            WHERE email = 'recruiter@ats.ai'
        """), {
            "headline": "Principal Technical Talent Partner & Head of Engineering Recruitment",
            "company": "TechCorp Global Talent Partners",
            "phone": "+1 (212) 555-0199",
            "location": "New York, NY (Hybrid)",
            "bio": "Strategic Talent Acquisition Leader with 8+ years building world-class engineering and AI/ML teams. Expert in competency-based technical hiring, ATS resume screening pipelines, and executive offer negotiation.",
            "skills": recruiter_skills,
            "exp": 8.0,
            "linkedin": "https://linkedin.com/in/sarah-jenkins-talent",
            "github": "https://github.com/techcorp-talent"
        })

        await db.execute(text("""
            UPDATE users SET 
                headline = CASE WHEN role = 'candidate' THEN 'Software Engineer & ATS Applicant' ELSE 'Talent Acquisition Specialist' END,
                company = CASE WHEN role = 'candidate' THEN 'Independent Professional' ELSE 'Global Talent Corp' END,
                location = 'San Francisco, CA',
                bio = CASE WHEN role = 'candidate' THEN 'Passionate software engineer actively seeking challenging technical roles.' ELSE 'Technical recruiter focused on matching top engineering talent.' END,
                skills = CAST('[\"Python\", \"FastAPI\", \"React\", \"SQL\"]' AS json),
                experience_years = 4.0
            WHERE email NOT IN ('candidate@ats.ai', 'recruiter@ats.ai') AND (headline IS NULL OR headline = '')
        """))

        await db.commit()
        print("User profiles updated successfully!")

if __name__ == "__main__":
    asyncio.run(seed_profiles())
