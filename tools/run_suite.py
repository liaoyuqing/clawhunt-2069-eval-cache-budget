"""CLI entrypoint: python -m tools.run_suite --suite suite.yaml --mode smoke.

Exit codes:
  0  completed
  4  budget exceeded (token or wall-clock) -> remaining cases not started
  2  usage / config error
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

from app.cache import CacheStore
from app.config import ConfigError, Settings
from app.db import make_engine, make_session_factory
from app.models import Base
from app.runner import EXIT_BUDGET_EXCEEDED, SubjectResult, ReviewResult, run_suite
from app.schemas import SuiteConfig


def _load_suite(path: Path) -> SuiteConfig:
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return SuiteConfig.model_validate(raw)


def _subject_fn(tool, prompt_version, model_profile, case_input):
    # Deterministic stub: token count derived from input size, no external call.
    text = json.dumps(case_input, sort_keys=True)
    tokens = 40 + len(text) % 60
    return SubjectResult(output="subject:" + tool + ":" + str(case_input.get("q", "")), tokens=tokens, duration_ms=12)


def _review_fn(review_prompt_version, key_points_text, subject_output):
    tokens = 25 + len(subject_output) % 30
    return ReviewResult(verdict="pass", tokens=tokens, duration_ms=7)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run an eval suite")
    parser.add_argument("--suite", required=True)
    parser.add_argument("--mode", choices=["smoke", "nightly"], required=True)
    parser.add_argument("--keep", action="store_true", help="do not truncate existing tables")
    args = parser.parse_args(argv)

    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print("CONFIG ERROR:", exc, file=sys.stderr)
        return 2

    config = _load_suite(Path(args.suite))

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)

    redis_client = _make_redis(settings.redis_url)
    cache_store = CacheStore(session_factory, redis_client)

    started = time.monotonic()
    result = run_suite(
        config,
        mode=args.mode,
        org_id=settings.default_org_id,
        site_id=settings.site_id,
        session_factory=session_factory,
        cache_store=cache_store,
        subject_fn=_subject_fn,
        review_fn=_review_fn,
    )
    elapsed = time.monotonic() - started

    report = {
        "run_id": str(result.run_id),
        "suite": config.suite_name,
        "mode": args.mode,
        "status": result.status,
        "exit_code": result.exit_code,
        "cases_total": len(config.cases),
        "completed": len(result.completed_case_ids),
        "cached": len(result.cached_case_ids),
        "skipped_budget": len(result.skipped_case_ids),
        "cache_hit_rate": round(result.cache_hit_rate, 4),
        "subject_calls": result.metrics.subject_calls,
        "review_calls": result.metrics.review_calls,
        "subject_tokens": result.metrics.subject_tokens,
        "review_tokens": result.metrics.review_tokens,
        "total_tokens": result.metrics.total_tokens,
        "skipped_case_ids": result.skipped_case_ids,
        "wall_seconds": round(elapsed, 3),
    }
    print(json.dumps(report, ensure_ascii=False))
    print("RESULT " + result.status + " exit_code=" + str(result.exit_code))
    return result.exit_code


def _make_redis(url: str):
    if url.startswith("fakeredis://") or url == "fakeredis":
        import fakeredis

        return fakeredis.FakeRedis()
    import redis

    return redis.Redis.from_url(url)


if __name__ == "__main__":
    sys.exit(main())
