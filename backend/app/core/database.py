from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import text
from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL_ASYNC,
    echo=False,
    future=True,
    pool_pre_ping=True
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)

Base = declarative_base()

async def ensure_screening_integrity_columns():
    async with engine.begin() as conn:
        for statement in (
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS authenticity_score DOUBLE PRECISION DEFAULT 100.0",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS integrity_risk_score DOUBLE PRECISION DEFAULT 0.0",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS integrity_flags JSON DEFAULT '[]'::json",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS integrity_assessment JSON DEFAULT '{}'::json",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS integrity_assessed_at TIMESTAMP",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS integrity_detector_version VARCHAR(64)",
            "ALTER TABLE screening_evaluations ADD COLUMN IF NOT EXISTS eval_type VARCHAR(50) NOT NULL DEFAULT 'recruiter_screening'",
        ):
            await conn.execute(text(statement))

async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
