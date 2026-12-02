"""Pydantic 2 schemas for the eval API and suite configuration."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CaseSpec(BaseModel):
    id: str
    tool: str
    input: dict[str, Any] = Field(default_factory=dict)


class ToolSpec(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    name: str
    prompt_version: str
    model_profile: str


class SuiteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite_name: str
    review_prompt_version: str
    key_points: str
    max_tokens_per_run: int | None = None
    max_minutes: float | None = None
    tools: list[ToolSpec]
    cases: list[CaseSpec]


class ClearCacheRequest(BaseModel):
    tool: str
    kind: str | None = "subject"


class ClearCacheResponse(BaseModel):
    cleared: int


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    suite_name: str
    mode: str
    status: str
    cache_hit_rate: float
    total_tokens: int
    subject_calls: int
    review_calls: int
    subject_tokens: int
    review_tokens: int
    subject_duration_ms: int
    review_duration_ms: int


class CaseResultOut(BaseModel):
    case_id: str
    status: str
    subject_tokens: int
    review_tokens: int
