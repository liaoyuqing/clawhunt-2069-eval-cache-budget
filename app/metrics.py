"""Accumulators for the eval_run metrics (separate subject/review streams)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Metrics:
    subject_calls: int = 0
    review_calls: int = 0
    subject_tokens: int = 0
    review_tokens: int = 0
    subject_duration_ms: int = 0
    review_duration_ms: int = 0
    cache_hits: int = 0
    cases_total: int = 0

    def record_subject(self, tokens: int, duration_ms: int, cached: bool) -> None:
        if cached:
            self.cache_hits += 1
            return
        self.subject_calls += 1
        self.subject_tokens += int(tokens)
        self.subject_duration_ms += int(duration_ms)

    def record_review(self, tokens: int, duration_ms: int, cached: bool) -> None:
        if cached:
            return
        self.review_calls += 1
        self.review_tokens += int(tokens)
        self.review_duration_ms += int(duration_ms)

    @property
    def total_tokens(self) -> int:
        return self.subject_tokens + self.review_tokens

    @property
    def cache_hit_rate(self) -> float:
        if self.cases_total == 0:
            return 0.0
        return self.cache_hits / self.cases_total
