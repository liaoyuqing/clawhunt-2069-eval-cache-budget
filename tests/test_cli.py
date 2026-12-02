"""End-to-end CLI tests: real subprocess exit codes with a temp SQLite DB and
fakeredis. These prove AC3's exit code 4 at the process boundary, not just in
the library."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def _env(tmp_path, db_name="cli.db"):
    env = dict(os.environ)
    env["EVAL_DATABASE_URL"] = "sqlite+pysqlite:///" + str(tmp_path / db_name)
    env["EVAL_REDIS_URL"] = "fakeredis://"
    env["EVAL_SITE_ID"] = "22222222-2222-2222-2222-222222222222"
    env["EVAL_ORG_ID"] = "11111111-1111-1111-1111-111111111111"
    env["PYTHONPATH"] = str(ROOT)
    return env


def _write_suite(tmp_path, max_tokens=None, cases=3):
    lines = [
        "suite_name: cli-suite",
        "review_prompt_version: rev-v1",
        "key_points: cite the policy",
    ]
    if max_tokens is not None:
        lines.append("max_tokens_per_run: " + str(max_tokens))
    lines += [
        "tools:",
        "  - name: search",
        "    prompt_version: v1",
        "    model_profile: m-small",
        "cases:",
    ]
    for i in range(cases):
        lines += [
            "  - id: case-" + str(i),
            "    tool: search",
            "    input: {q: \"query-" + str(i) + "\"}",
        ]
    p = tmp_path / "suite.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _run(suite, mode, env):
    proc = subprocess.run(
        [PY, "-m", "tools.run_suite", "--suite", str(suite), "--mode", mode],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    return proc


def test_cli_smoke_completes_exit_0(tmp_path):
    env = _env(tmp_path)
    suite = _write_suite(tmp_path, max_tokens=1_000_000, cases=3)
    proc = _run(suite, "smoke", env)
    assert proc.returncode == 0, proc.stderr
    assert "RESULT completed exit_code=0" in proc.stdout


def test_cli_budget_exceeds_exit_4(tmp_path):
    env = _env(tmp_path)
    suite = _write_suite(tmp_path, max_tokens=100, cases=6)
    proc = _run(suite, "smoke", env)
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "RESULT budget_exceeded exit_code=4" in proc.stdout


def test_cli_second_smoke_run_all_cached(tmp_path):
    # Two separate CLI processes share the durable DB mirror (fakeredis is
    # per-process, so the second run's redis starts cold and must fall back to
    # the eval_cache_entry rows). The second run should therefore be all-cached.
    env = _env(tmp_path)
    suite = _write_suite(tmp_path, max_tokens=1_000_000, cases=3)
    first = _run(suite, "smoke", env)
    assert first.returncode == 0
    first_report = json.loads(first.stdout.splitlines()[0])
    assert first_report["cached"] == 0
    assert first_report["subject_calls"] == 3
    second = _run(suite, "smoke", env)
    assert second.returncode == 0
    second_report = json.loads(second.stdout.splitlines()[0])
    assert second_report["cached"] == 3
    assert second_report["subject_calls"] == 0
    assert second_report["cache_hit_rate"] == 1.0


def test_cli_nightly_report_shape(tmp_path):
    env = _env(tmp_path)
    suite = _write_suite(tmp_path, max_tokens=1_000_000, cases=2)
    proc = _run(suite, "nightly", env)
    assert proc.returncode == 0
    report = json.loads(proc.stdout.splitlines()[0])
    assert report["mode"] == "nightly"
    assert report["cached"] == 0


def test_cli_bad_config_exit_2(tmp_path):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    for k in ["EVAL_DATABASE_URL", "EVAL_REDIS_URL", "EVAL_SITE_ID", "EVAL_ORG_ID"]:
        env.pop(k, None)
    suite = _write_suite(tmp_path, max_tokens=1_000_000, cases=1)
    proc = subprocess.run([PY, "-m", "tools.run_suite", "--suite", str(suite), "--mode", "smoke"], cwd=str(ROOT), env=env, capture_output=True, text=True)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "CONFIG ERROR" in proc.stderr
