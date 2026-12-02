"""Token and wall-clock budget accounting with a circuit-breaker verdict.

Both counters are kept separately (subject vs review) and compared against the
combined cap, matching the requirement that the two token streams are tracked
apart but limited together.
"""
from __future__ import annotations

import time
from typing import Callable


class Budget:
    def __init__(
        self,
        max_tokens_per_run: int | None = None,
        max_minutes: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_tokens_per_run = max_tokens_per_run
        self.max_minutes = max_minutes
        self._clock = clock
        self._started_at = clock()
        self.subject_tokens = 0
        self.review_tokens = 0

    @property
    def total_tokens(self) -> int:
        return self.subject_tokens + self.review_tokens

    def add_subject(self, tokens: int) -> None:
        self.subject_tokens += int(tokens)

    def add_review(self, tokens: int) -> None:
        self.review_tokens += int(tokens)

    def elapsed_minutes(self) -> float:
        return (self._clock() - self._started_at) / 60.0

    def tokens_exceeded(self) -> bool:
        return self.max_tokens_per_run is not None and self.total_tokens > self.max_tokens_per_run

    def minutes_exceeded(self) -> bool:
        return self.max_minutes is not None and self.elapsed_minutes() > self.max_minutes

    def exceeded(self) -> bool:
        return self.tokens_exceeded() or self.minutes_exceeded()

    def reason(self) -> str | None:
        if self.tokens_exceeded():
            return "max_tokens_per_run"
        if self.minutes_exceeded():
            return "max_minutes"
        return None
