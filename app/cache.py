"""Two-layer cache: pure key builders + a Redis-backed store with a durable
PostgreSQL mirror and a 14-day TTL.

Key material (sha256 hex truncated to 32 chars, identical rule for both kinds):
  subject = sha256(org_id|site_id|"subject"|tool|prompt_version|model_profile|sha256(canonical(input)))
  review  = sha256(org_id|site_id|"review"|review_prompt_version|sha256(key_points)|sha256(subject_output))

org_id / site_id are mixed into the digest so two tenants using byte-identical
tool inputs never share an entry (covered by a cross-org unit test).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .models import EvalCacheEntry, as_uuid

TTL_DAYS_DEFAULT = 14
REDIS_PREFIX = "evalcache:"


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def build_subject_cache_key(
    org_id: Any,
    site_id: Any,
    tool: str,
    prompt_version: str,
    model_profile: str,
    case_input: Any,
) -> str:
    """Pure function: stable 32-char digest for a cached subject output."""
    material = "|".join(
        [
            str(org_id),
            str(site_id),
            "subject",
            str(tool),
            str(prompt_version),
            str(model_profile),
            _sha256_hex(_canonical_json(case_input)),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def build_review_cache_key(
    org_id: Any,
    site_id: Any,
    review_prompt_version: str,
    key_points_text: str,
    subject_output: str,
) -> str:
    """Pure function: stable 32-char digest for a cached review verdict."""
    material = "|".join(
        [
            str(org_id),
            str(site_id),
            "review",
            str(review_prompt_version),
            _sha256_hex(key_points_text),
            _sha256_hex(subject_output),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


class CacheStore:
    """Read-through cache over Redis with a durable DB mirror.

    Both layers hold the payload. Redis is the fast path; the DB row (with its
    own expires_at) is what lets the cache survive a Redis restart.
    """

    def __init__(
        self,
        session_factory: sessionmaker,
        redis_client: Any,
        ttl_days: int = TTL_DAYS_DEFAULT,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis_client
        self._ttl_days = ttl_days
        self._clock = clock or (lambda: datetime.now(timezone.utc).timestamp())

    # -- helpers -----------------------------------------------------------
    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), tz=timezone.utc)

    def _redis_key(self, cache_key: str) -> str:
        return REDIS_PREFIX + cache_key

    # -- read / write ------------------------------------------------------
    def get(self, cache_kind: str, cache_key: str) -> dict | None:
        raw = self._redis.get(self._redis_key(cache_key))
        if raw is not None:
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            return json.loads(raw)

        now = self._now()
        with self._session_factory() as session:
            row = session.execute(
                select(EvalCacheEntry).where(
                    EvalCacheEntry.cache_key == cache_key,
                    EvalCacheEntry.deleted_at.is_(None),
                    EvalCacheEntry.expires_at > now,
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            payload = row.payload
            entry_id = row.id
        # repopulate the fast path and bump the durable hit counter
        self._write_redis(cache_key, payload)
        with self._session_factory() as session:
            row = session.get(EvalCacheEntry, entry_id)
            if row is not None:
                row.hit_count = (row.hit_count or 0) + 1
                session.commit()
        return payload

    def put(
        self,
        cache_kind: str,
        cache_key: str,
        payload: dict,
        org_id: Any,
        site_id: Any,
        source_tool: str | None = None,
        prompt_version: str | None = None,
        model_profile: str | None = None,
    ) -> None:
        self._write_redis(cache_key, payload)
        now = self._now()
        expires_at = now + timedelta(days=self._ttl_days)
        with self._session_factory() as session:
            row = session.execute(
                select(EvalCacheEntry).where(EvalCacheEntry.cache_key == cache_key)
            ).scalar_one_or_none()
            if row is None:
                row = EvalCacheEntry(
                    org_id=as_uuid(org_id),
                    site_id=as_uuid(site_id),
                    cache_kind=cache_kind,
                    cache_key=cache_key,
                    payload=payload,
                    source_tool=source_tool,
                    prompt_version=prompt_version,
                    model_profile=model_profile,
                    hit_count=0,
                    expires_at=expires_at,
                )
                session.add(row)
            else:
                row.payload = payload
                row.cache_kind = cache_kind
                row.source_tool = source_tool
                row.prompt_version = prompt_version
                row.model_profile = model_profile
                row.expires_at = expires_at
                row.deleted_at = None
            session.commit()

    def _write_redis(self, cache_key: str, payload: dict) -> None:
        ttl_seconds = int(timedelta(days=self._ttl_days).total_seconds())
        self._redis.set(self._redis_key(cache_key), json.dumps(payload, ensure_ascii=False), ex=ttl_seconds)

    # -- invalidation ------------------------------------------------------
    def clear_by_tool(
        self,
        tool: str,
        org_id: Any,
        site_id: Any,
        cache_kind: str | None = "subject",
    ) -> int:
        """Delete cache rows for one tool.

        Defaults to the subject entries of a single tool and never touches the
        review cache unless a kind is explicitly given. Redis and the DB are
        both cleared so the two layers stay consistent.
        """
        with self._session_factory() as session:
            stmt = select(EvalCacheEntry).where(
                EvalCacheEntry.org_id == as_uuid(org_id),
                EvalCacheEntry.site_id == as_uuid(site_id),
                EvalCacheEntry.source_tool == tool,
                EvalCacheEntry.deleted_at.is_(None),
            )
            if cache_kind is not None:
                stmt = stmt.where(EvalCacheEntry.cache_kind == cache_kind)
            rows = list(session.execute(stmt).scalars())
            keys = [r.cache_key for r in rows]
            for row in rows:
                row.deleted_at = self._now()
            session.commit()
        for key in keys:
            self._redis.delete(self._redis_key(key))
        return len(keys)
