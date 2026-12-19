"""Postgres-backed job queue. Workers claim jobs with FOR UPDATE SKIP LOCKED so several
worker processes can run safely; failed jobs retry with backoff."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job


def enqueue(db: Session, kind: str, payload: dict, tenant_id=None, max_attempts: int = 3) -> Job:
    job = Job(kind=kind, payload=payload, tenant_id=tenant_id, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    return job


def claim(db: Session, worker_id: str, kinds: list[str] | None = None, extra=None) -> Job | None:
    q = (select(Job).where(Job.status == "queued", Job.run_after <= datetime.now(timezone.utc))
         .order_by(Job.created_at).limit(1).with_for_update(skip_locked=True))
    if kinds:
        q = q.where(Job.kind.in_(kinds))
    if extra is not None:
        q = q.where(extra)
    job = db.scalar(q)
    if job:
        job.status, job.locked_by = "running", worker_id
        job.attempts += 1
        db.commit()
    return job


def finish(db: Session, job: Job, error: str | None = None) -> None:
    if error is None:
        job.status, job.last_error = "done", None
    elif job.attempts < job.max_attempts:
        job.status, job.last_error = "queued", error
        job.run_after = datetime.now(timezone.utc) + timedelta(seconds=15 * job.attempts)
    else:
        job.status, job.last_error = "failed", error
    db.commit()
