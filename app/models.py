"""SQLAlchemy 2.0 models for eval runs and the durable cache layer.

Tables (PostgreSQL, mirrored on SQLite for hermetic tests):
  * eval_run         one row per run: separate subject/review token, call and
                     duration columns; cache hit rate; status.
  * eval_cache_entry durable mirror of the Redis cache; expires_at carries the
                     14-day TTL so it survives a Redis flush.
  * eval_run_case    per-case outcome: completed / cached / skipped_budget.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# JSONB on PostgreSQL, plain JSON elsewhere (so SQLite tests stay honest).
JSONType = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_uuid(value) -> uuid.UUID:
    """Coerce a UUID or UUID-string into a uuid.UUID (for env-supplied IDs)."""
    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalRun(Base, TimestampMixin):
    __tablename__ = "eval_run"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    suite_name: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # smoke / nightly
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # completed / budget_exceeded / failed

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cache_hit_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    subject_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    subject_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    subject_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EvalCacheEntry(Base, TimestampMixin):
    __tablename__ = "eval_cache_entry"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    cache_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # subject / review
    cache_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    payload: Mapped[dict] = mapped_column(JSONType, nullable=False)
    source_tool: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_profile: Mapped[str | None] = mapped_column(String(120), nullable=True)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EvalRunCase(Base, TimestampMixin):
    __tablename__ = "eval_run_case"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("eval_run.id"), nullable=False, index=True)
    case_id: Mapped[str] = mapped_column(String(200), nullable=False)
    # completed / cached / skipped_budget
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
