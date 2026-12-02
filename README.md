# Eval cache & budget runner (ticket 2069)

A reproducible evaluation runner that cuts model calls and wall-clock time for the
quality/review pipeline. It provides:

* **Subject-output cache** keyed by `(tool, prompt_version, model_profile, sha256(case_input))`
  and mixed with `org_id`/`site_id`. Hits skip the subject model call and are
  reported as `cached`. Nightly full runs bypass the cache entirely.
* **Review cache** keyed by `(review_prompt_version, sha256(key_points), sha256(subject_output))`.
* **Redis (14-day TTL) + durable PostgreSQL mirror** for both caches, with a
  `clear_cache` command that removes only one tool's subject entries unless a kind
  is requested explicitly.
* **Budget circuit breaker**: `suite.yaml` sets `max_tokens_per_run` and `max_minutes`;
  when either is exceeded the run stops starting new cases and the CLI exits with
  **code 4**, listing completed and skipped cases.
* **Separate metrics**: subject vs review token counts, call counts and durations are
  stored as distinct `eval_run` columns; per-case status goes to `eval_run_case`.

## Requirements

* Python 3.11+
* PostgreSQL 16 (pgvector available; the tables use plain JSONB, so the vector
  extension is optional for this ticket)
* Redis 7 compatible server for the fast path (tests use `fakeredis`)

```
pip install -r requirements.txt
```

## Configuration (environment only)

All connection settings come from environment variables; there are no embedded
defaults and a missing/blank value raises `ConfigError` at startup (`app/config.py`).

| Variable | Meaning |
| --- | --- |
| `EVAL_DATABASE_URL` | SQLAlchemy URL, e.g. a `postgresql+psycopg://` DSN |
| `EVAL_REDIS_URL` | Redis URL, or `fakeredis://` for an in-process fake |
| `EVAL_SITE_ID` | UUID of the site |
| `EVAL_ORG_ID` | UUID of the organisation |

`app/db.py::normalise_url` rewrites a bare `postgres://` / `postgresql://` scheme to the
psycopg driver so a plain URL does not fail with a driver mismatch.

## Database schema

Run migrations with `alembic upgrade head` (Alembic reads `EVAL_DATABASE_URL` in
`alembic/env.py`). Tables:

* `eval_run` – one row per run; separate `subject_*` / `review_*` token, call and
  duration columns, `cache_hit_rate`, `status` (`completed` / `budget_exceeded` / `failed`).
* `eval_cache_entry` – durable cache mirror; `cache_key` unique, `payload` JSONB,
  `expires_at = now + 14 days`, `hit_count`.
* `eval_run_case` – per case `completed` / `cached` / `skipped_budget`.

All tables carry `id`, `org_id`, `site_id`, `created_at`, `created_by`, `updated_at`,
`deleted_at` (soft delete).

## Running

```
# smoke run (uses the cache)
python -m tools.run_suite --suite suite.yaml --mode smoke
# nightly full run (bypasses the cache)
python -m tools.run_suite --suite suite.yaml --mode nightly
# clear one tool's subject cache (review cache untouched)
python -m tools.clear_cache --tool search
```

The CLI prints a one-line JSON report and a `RESULT <status> exit_code=<n>` line.
Exit code `0` = completed, `4` = budget exceeded, `2` = config/usage error.

## Tests

```
python -m pytest -o addopts= -q
# 58 passed
```

Tests use `fakeredis` and an in-memory SQLite database, so they need no live
services. `tests/test_cli.py` runs the real CLI as a subprocess to assert the
process exit codes (0, 4, 2) at the boundary.

## Acceptance criteria mapping

| AC | Test |
| --- | --- |
| 1. second smoke run = 0 subject calls, results `cached` | `tests/test_runner.py::test_ac1_second_run_zero_subject_calls`, `::test_ac1_second_run_marks_cached` |
| 2. nightly mode ignores the cache | `tests/test_runner.py::test_ac2_nightly_always_calls_subject`, `::test_ac2_nightly_writes_no_cache` |
| 3. token over budget stops run, exit code 4 | `tests/test_runner.py::test_ac3_token_overrun_exit_code_4`, `tests/test_cli.py::test_cli_budget_exceeds_exit_4` |
| 4. subject and review tokens stored separately | `tests/test_runner.py::test_ac4_subject_and_review_tokens_stored_separately` |

Reverse controls prove the checks can go red: `tests/test_reverse_controls.py`
drops the `model_profile` dimension from the key and shows two profiles then share
one cache entry (the positive twin shows they do not).

## Dependencies on other tickets

The subject and review model calls are injected as callables; the CLI wires a
deterministic stub (`tools/run_suite.py`) so this ticket runs without any external
model service. Swap the two callables for the real quality-toolchain adapters when
that ticket lands; the cache, budget and metrics layers are unchanged.
