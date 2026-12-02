import uuid

from app.models import EvalRun, EvalRunCase
from app.runner import EXIT_BUDGET_EXCEEDED, EXIT_OK, run_suite
from tests.conftest import ORG, SITE, ReviewStub, SubjectStub, make_suite


def _run(config, mode="smoke", **kw):
    return run_suite(
        config,
        mode=mode,
        org_id=ORG,
        site_id=SITE,
        session_factory=kw["session_factory"],
        cache_store=kw["cache_store"],
        subject_fn=kw["subject"],
        review_fn=kw["review"],
        clock=kw.get("clock") or __import__("time").monotonic,
    )


# ---------------- AC1: second smoke run makes zero subject calls ----------

def test_ac1_second_run_zero_subject_calls(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    config = make_suite(cases=3)
    _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 3
    subject.calls.clear()
    review.calls.clear()
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 0
    assert result.status == "completed"
    assert result.exit_code == EXIT_OK


def test_ac1_second_run_marks_cached(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    config = make_suite(cases=3)
    _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(result.cached_case_ids) == 3
    with session_factory() as s:
        rows = s.query(EvalRunCase).filter_by(run_id=result.run_id).all()
        assert all(r.status == "cached" for r in rows)


def test_ac1_changing_prompt_version_reinvokes(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    _run(make_suite(cases=2, prompt_version="v1"), session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    subject.calls.clear()
    _run(make_suite(cases=2, prompt_version="v2"), session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 2


def test_ac1_changing_model_profile_reinvokes(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    _run(make_suite(cases=2, model_profile="m-small"), session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    subject.calls.clear()
    _run(make_suite(cases=2, model_profile="m-large"), session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 2


def test_ac1_changing_case_input_reinvokes(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    s1 = make_suite(cases=2)
    _run(s1, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    subject.calls.clear()
    s2 = make_suite(cases=2)
    s2.cases[0].input = {"q": "different-0"}
    _run(s2, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    # only the changed case misses
    assert len(subject.calls) == 1


def test_ac1_second_run_hit_rate_is_full(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    config = make_suite(cases=4)
    _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.cache_hit_rate == 1.0


def test_ac1_first_run_hit_rate_zero(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    result = _run(make_suite(cases=3), session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.cache_hit_rate == 0.0


# ---------------- AC2: nightly bypasses cache ----------------------------

def test_ac2_nightly_always_calls_subject(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    config = make_suite(cases=3)
    _run(config, mode="nightly", session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 3
    subject.calls.clear()
    _run(config, mode="nightly", session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert len(subject.calls) == 3


def test_ac2_nightly_hit_rate_zero(session_factory, cache_store):
    subject, review = SubjectStub(), ReviewStub()
    result = _run(make_suite(cases=2), mode="nightly", session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.cache_hit_rate == 0.0


def test_ac2_nightly_writes_no_cache(session_factory, cache_store, redis_client):
    subject, review = SubjectStub(), ReviewStub()
    _run(make_suite(cases=2), mode="nightly", session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert redis_client.keys("evalcache:*") == []


# ---------------- AC3: token budget -> exit code 4 -----------------------

def test_ac3_token_overrun_exit_code_4(session_factory, cache_store):
    # 5 cases, subject token 100 each, cap 250 -> stops after 3rd case
    subject, review = SubjectStub(tokens=100), ReviewStub(tokens=0)
    config = make_suite(cases=5, max_tokens_per_run=250)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.status == "budget_exceeded"
    assert result.exit_code == EXIT_BUDGET_EXCEEDED
    assert len(subject.calls) == 3


def test_ac3_skipped_cases_listed(session_factory, cache_store):
    subject, review = SubjectStub(tokens=100), ReviewStub(tokens=0)
    config = make_suite(cases=5, max_tokens_per_run=250)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.skipped_case_ids == ["case-3", "case-4"]
    with session_factory() as s:
        rows = s.query(EvalRunCase).filter_by(run_id=result.run_id, status="skipped_budget").all()
        assert len(rows) == 2


def test_ac3_budget_status_persisted(session_factory, cache_store):
    subject, review = SubjectStub(tokens=100), ReviewStub(tokens=0)
    config = make_suite(cases=4, max_tokens_per_run=150)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    with session_factory() as s:
        run = s.get(EvalRun, result.run_id)
        assert run.status == "budget_exceeded"


def test_ac3_max_minutes_overrun_exit_code_4(session_factory, cache_store):
    now = {"t": 0.0}

    def clock():
        return now["t"]

    subject, review = SubjectStub(tokens=10), ReviewStub(tokens=0)
    config = make_suite(cases=4, max_minutes=1.0)

    # advance the fake clock on each subject call via a wrapper
    original = subject

    class Advancing:
        def __init__(self):
            self.calls = []

        def __call__(self, *a, **k):
            self.calls.append(a)
            now["t"] += 40.0  # 40s per case
            return original(*a, **k)

    adv = Advancing()
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=adv, review=review, clock=clock)
    assert result.status == "budget_exceeded"
    assert result.exit_code == EXIT_BUDGET_EXCEEDED


def test_ac3_reverse_control_high_cap_completes_exit_0(session_factory, cache_store):
    subject, review = SubjectStub(tokens=10), ReviewStub(tokens=0)
    config = make_suite(cases=4, max_tokens_per_run=1_000_000)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    assert result.status == "completed"
    assert result.exit_code == EXIT_OK
    assert len(subject.calls) == 4


# ---------------- AC4: separate subject/review token streams -------------

def test_ac4_subject_and_review_tokens_stored_separately(session_factory, cache_store):
    subject, review = SubjectStub(tokens=100), ReviewStub(tokens=40)
    config = make_suite(cases=3)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    with session_factory() as s:
        run = s.get(EvalRun, result.run_id)
        assert run.subject_tokens == 300
        assert run.review_tokens == 120
        assert run.subject_tokens != run.review_tokens
        assert run.total_tokens == 420


def test_ac4_calls_and_durations_separate(session_factory, cache_store):
    subject, review = SubjectStub(tokens=10, duration_ms=11), ReviewStub(tokens=5, duration_ms=7)
    config = make_suite(cases=2)
    result = _run(config, session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    with session_factory() as s:
        run = s.get(EvalRun, result.run_id)
        assert run.subject_calls == 2
        assert run.review_calls == 2
        assert run.subject_duration_ms == 22
        assert run.review_duration_ms == 14


def test_ac4_nightly_cached_none_still_splits(session_factory, cache_store):
    subject, review = SubjectStub(tokens=100), ReviewStub(tokens=30)
    result = _run(make_suite(cases=2), mode="nightly", session_factory=session_factory, cache_store=cache_store, subject=subject, review=review)
    with session_factory() as s:
        run = s.get(EvalRun, result.run_id)
        assert run.subject_tokens == 200
        assert run.review_tokens == 60
