"""
audit_service.py — Durable append-only audit log service (Part C).

Design decisions:
- record_event() does NOT commit; callers must commit as part of their own
  transaction so the audit entry and the business object land atomically.
- The summary dict must never contain raw resume content, passwords, tokens,
  or full personal data.  Callers are responsible for scrubbing before passing.
- This module has no external dependencies beyond SQLAlchemy.
"""
import datetime
import logging
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.db_models import AuditLog

logger = logging.getLogger(__name__)


async def record_event(
    db: AsyncSession,
    event_type: str,
    *,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    actor_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    actor_role: Optional[str] = None,
    summary: Optional[Dict[str, Any]] = None,
    outcome: str = "success",
) -> AuditLog:
    """
    Append one audit record to the session (without committing).

    Parameters
    ----------
    db          : The active async SQLAlchemy session.
    event_type  : Snake_case identifier, e.g. "screening_created".
    entity_type : Human-readable table/domain name, e.g. "screening_evaluation".
    entity_id   : Primary key of the affected row.
    actor_id    : User.id who triggered the action (None = anonymous).
    actor_email : Email of the actor (truncated to 255 chars).
    actor_role  : "recruiter" | "candidate" | "system".
    summary     : Arbitrary key/value metadata (must NOT contain credentials or PII).
    outcome     : "success" or "failed".
    """
    log_entry = AuditLog(
        event_type=str(event_type)[:100],
        actor_id=actor_id,
        actor_email=(actor_email or "")[:255] or None,
        actor_role=(actor_role or "")[:50] or None,
        entity_type=(entity_type or "")[:100] or None,
        entity_id=entity_id,
        summary=summary or {},
        outcome=str(outcome)[:50],
        created_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
    )
    db.add(log_entry)
    logger.debug("audit: %s entity=%s/%s actor=%s", event_type, entity_type, entity_id, actor_email)
    return log_entry


async def get_audit_logs(
    db: AsyncSession,
    *,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
):
    """Return audit log entries, newest first, with optional filters."""
    q = select(AuditLog)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        q = q.where(AuditLog.entity_id == entity_id)
    if event_type:
        q = q.where(AuditLog.event_type == event_type)
    q = q.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    return result.scalars().all()

