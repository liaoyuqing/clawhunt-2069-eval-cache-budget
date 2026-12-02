"""The evaluation run loop.

Responsibilities:
  * consult the two-tier cache (smoke mode only; nightly bypasses everything),
  * call the injected subject/review functions on a miss and accumulate the
    separate token / call / duration streams,
  * enforce the combined token and wall-clock budget *before starting each new
    case*, marking the remainder skipped_budget and finishing with exit code 4,
  * persist one eval_run row plus one eval_run_case row per case.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from sqlalchemy.orm import sessionmaker

from .budget import Budget
from .cache import CacheStore, build_review_cache_key, build_subject_cache_key
from .metrics import Metrics
from .models import EvalRun, EvalRunCase, as_uuid
from .schemas import SuiteConfig

EXIT_OK = 0
EXIT_BUDGET_EXCEEDED = 4


class SubjectFn(Protocol):
    def __call__(self, tool: str, prompt_version: str, model_profile: str, case_input: dict) -> "SubjectResult": ...


class ReviewFn(Protocol):
    def __call__(self, review_prompt_version: str, key_points_text: str, subject_output: str) -> "ReviewResult": ...


@dataclass
class SubjectResult:
    output: str
    tokens: int
    duration_ms: int


@dataclass
class ReviewResult:
    verdict: str
    tokens: int
    duration_ms: int


@dataclass
class RunResult:
    run_id: Any
    status: str
    exit_code: int
    metrics: Metrics
    completed_case_ids: list[str] = field(default_factory=list)
    skipped_case_ids: list[str] = field(default_factory=list)
    cached_case_ids: list[str] = field(default_factory=list)

    @property
    def cache_hit_rate(self) -> float:
        return self.metrics.cache_hit_rate


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def run_suite(
    config: SuiteConfig,
    *,
    mode: str,
    org_id: Any,
    site_id: Any,
    session_factory: sessionmaker,
    cache_store: CacheStore,
    subject_fn: SubjectFn,
    review_fn: ReviewFn,
    clock: Callable[[], float] = time.monotonic,
) -> RunResult:
    if mode not in ("smoke", "nightly"):
        raise ValueError("mode must be 'smoke' or 'nightly'")

    tools = {t.name: t for t in config.tools}
    metrics = Metrics(cases_total=len(config.cases))
    budget = Budget(config.max_tokens_per_run, config.max_minutes, clock=clock)

    started_at = _utcnow()
    with session_factory() as session:
        run = EvalRun(
            org_id=as_uuid(org_id),
            site_id=as_uuid(site_id),
            suite_name=config.suite_name,
            mode=mode,
            status="failed",
            started_at=started_at,
            cache_hit_rate=0.0,
            total_tokens=0,
        )
        session.add(run)
        session.commit()
        run_id = run.id

    result = RunResult(run_id=run_id, status="completed", exit_code=EXIT_OK, metrics=metrics)
    use_cache = mode == "smoke"

    for index, case in enumerate(config.cases):
        # Circuit breaker: check BEFORE starting any new case.
        if budget.exceeded():
            result.status = "budget_exceeded"
            result.exit_code = EXIT_BUDGET_EXCEEDED
            result.skipped_case_ids = [c.id for c in config.cases[index:]]
            _persist_skipped(session_factory, org_id, site_id, run_id, config.cases[index:])
            break

        tool = tools[case.tool]
        subject_key = build_subject_cache_key(
            org_id, site_id, tool.name, tool.prompt_version, tool.model_profile, case.input
        )

        cached_payload = cache_store.get("subject", subject_key) if use_cache else None
        if cached_payload is not None:
            output = cached_payload["output"]
            metrics.record_subject(0, 0, cached=True)
            result.cached_case_ids.append(case.id)
            subject_cached = True
        else:
            subj = subject_fn(tool.name, tool.prompt_version, tool.model_profile, case.input)
            output = subj.output
            metrics.record_subject(subj.tokens, subj.duration_ms, cached=False)
            budget.add_subject(subj.tokens)
            subject_cached = False
            if use_cache:
                cache_store.put(
                    "subject",
                    subject_key,
                    {"output": output},
                    org_id=org_id,
                    site_id=site_id,
                    source_tool=tool.name,
                    prompt_version=tool.prompt_version,
                    model_profile=tool.model_profile,
                )

        review_key = build_review_cache_key(
            org_id, site_id, config.review_prompt_version, config.key_points, output
        )
        review_payload = cache_store.get("review", review_key) if use_cache else None
        case_review_tokens = 0
        if review_payload is not None:
            metrics.record_review(0, 0, cached=True)
        else:
            review = review_fn(config.review_prompt_version, config.key_points, output)
            case_review_tokens = review.tokens
            metrics.record_review(review.tokens, review.duration_ms, cached=False)
            budget.add_review(review.tokens)
            if use_cache:
                cache_store.put(
                    "review",
                    review_key,
                    {"verdict": review.verdict},
                    org_id=org_id,
                    site_id=site_id,
                    source_tool=None,
                    prompt_version=config.review_prompt_version,
                    model_profile=None,
                )

        case_status = "cached" if subject_cached else "completed"
        result.completed_case_ids.append(case.id)
        _persist_case(
            session_factory, org_id, site_id, run_id, case.id, case_status,
            subject_tokens=0 if subject_cached else metrics.subject_tokens,
            review_tokens=case_review_tokens,
        )

    _finalize(session_factory, run_id, result)
    return result


def _persist_case(session_factory, org_id, site_id, run_id, case_id, status, subject_tokens, review_tokens):
    with session_factory() as session:
        session.add(
            EvalRunCase(
                org_id=as_uuid(org_id),
                site_id=as_uuid(site_id),
                run_id=run_id,
                case_id=case_id,
                status=status,
                subject_tokens=int(subject_tokens),
                review_tokens=int(review_tokens),
            )
        )
        session.commit()


def _persist_skipped(session_factory, org_id, site_id, run_id, cases):
    if not cases:
        return
    with session_factory() as session:
        for c in cases:
            session.add(
                EvalRunCase(
                    org_id=as_uuid(org_id),
                    site_id=as_uuid(site_id),
                    run_id=run_id,
                    case_id=c.id,
                    status="skipped_budget",
                    subject_tokens=0,
                    review_tokens=0,
                )
            )
        session.commit()


def _finalize(session_factory, run_id, result: RunResult):
    m = result.metrics
    with session_factory() as session:
        run = session.get(EvalRun, run_id)
        if run is None:
            return
        run.status = result.status
        run.finished_at = _utcnow()
        run.cache_hit_rate = m.cache_hit_rate
        run.total_tokens = m.total_tokens
        run.subject_calls = m.subject_calls
        run.review_calls = m.review_calls
        run.subject_tokens = m.subject_tokens
        run.review_tokens = m.review_tokens
        run.subject_duration_ms = m.subject_duration_ms
        run.review_duration_ms = m.review_duration_ms
        session.commit()
