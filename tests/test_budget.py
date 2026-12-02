import pytest

from app.budget import Budget


def test_token_accumulation_split():
    b = Budget(max_tokens_per_run=1000)
    b.add_subject(120)
    b.add_review(30)
    assert b.subject_tokens == 120
    assert b.review_tokens == 30
    assert b.total_tokens == 150


def test_not_exceeded_within_cap():
    b = Budget(max_tokens_per_run=1000)
    b.add_subject(500)
    assert b.exceeded() is False


def test_token_exceeded():
    b = Budget(max_tokens_per_run=100)
    b.add_subject(60)
    b.add_review(60)
    assert b.tokens_exceeded() is True
    assert b.exceeded() is True
    assert b.reason() == "max_tokens_per_run"


def test_minutes_exceeded_with_fake_clock():
    now = {"t": 0.0}
    b = Budget(max_minutes=1.0, clock=lambda: now["t"])
    now["t"] = 61.0
    assert b.minutes_exceeded() is True
    assert b.reason() == "max_minutes"


def test_minutes_not_exceeded():
    now = {"t": 0.0}
    b = Budget(max_minutes=2.0, clock=lambda: now["t"])
    now["t"] = 30.0
    assert b.minutes_exceeded() is False


def test_no_limits_never_exceeds():
    b = Budget()
    b.add_subject(10_000_000)
    assert b.exceeded() is False
