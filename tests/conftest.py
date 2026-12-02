"""Shared fixtures: hermetic SQLite + fakeredis, deterministic stubs."""
from __future__ import annotations

import uuid

import fakeredis
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache import CacheStore
from app.models import Base
from app.schemas import CaseSpec, SuiteConfig, ToolSpec

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
SITE = uuid.UUID("22222222-2222-2222-2222-222222222222")


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@pytest.fixture()
def redis_client():
    return fakeredis.FakeRedis()


@pytest.fixture()
def cache_store(session_factory, redis_client):
    return CacheStore(session_factory, redis_client)


class SubjectStub:
    """Deterministic subject stand-in that records every call."""

    def __init__(self, tokens=100, duration_ms=10):
        self.tokens = tokens
        self.duration_ms = duration_ms
        self.calls = []

    def __call__(self, tool, prompt_version, model_profile, case_input):
        from app.runner import SubjectResult

        self.calls.append(
            {
                "tool": tool,
                "prompt_version": prompt_version,
                "model_profile": model_profile,
                "input": case_input,
            }
        )
        return SubjectResult(
            output="out:" + tool + ":" + str(case_input.get("q", "")),
            tokens=self.tokens,
            duration_ms=self.duration_ms,
        )


class ReviewStub:
    def __init__(self, tokens=50, duration_ms=5):
        self.tokens = tokens
        self.duration_ms = duration_ms
        self.calls = []

    def __call__(self, review_prompt_version, key_points_text, subject_output):
        from app.runner import ReviewResult

        self.calls.append({"subject_output": subject_output})
        return ReviewResult(verdict="pass", tokens=self.tokens, duration_ms=self.duration_ms)


def make_suite(cases=3, max_tokens_per_run=None, max_minutes=None, prompt_version="v1", model_profile="m-small"):
    return SuiteConfig(
        suite_name="demo-suite",
        review_prompt_version="rev-v1",
        key_points="must mention the policy",
        max_tokens_per_run=max_tokens_per_run,
        max_minutes=max_minutes,
        tools=[ToolSpec(name="search", prompt_version=prompt_version, model_profile=model_profile)],
        cases=[CaseSpec(id="case-{}".format(i), tool="search", input={"q": "query-{}".format(i)}) for i in range(cases)],
    )


@pytest.fixture()
def stub_pair():
    return SubjectStub(), ReviewStub()
