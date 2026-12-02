import pytest

from app.config import ConfigError, Settings

REQUIRED = ["EVAL_DATABASE_URL", "EVAL_REDIS_URL", "EVAL_SITE_ID", "EVAL_ORG_ID"]


def _clear(monkeypatch):
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)


def test_from_env_reads_all_four(monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", "postgresql+psycopg://u@h/db")
    monkeypatch.setenv("EVAL_REDIS_URL", "redis://h:6379/0")
    monkeypatch.setenv("EVAL_SITE_ID", "site")
    monkeypatch.setenv("EVAL_ORG_ID", "org")
    s = Settings.from_env()
    assert s.database_url.startswith("postgresql+psycopg")
    assert s.redis_url == "redis://h:6379/0"
    assert s.site_id == "site"
    assert s.default_org_id == "org"


def test_missing_database_url_raises(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("EVAL_REDIS_URL", "redis://h")
    monkeypatch.setenv("EVAL_SITE_ID", "site")
    monkeypatch.setenv("EVAL_ORG_ID", "org")
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_blank_value_raises(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("EVAL_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("EVAL_REDIS_URL", "   ")
    monkeypatch.setenv("EVAL_SITE_ID", "site")
    monkeypatch.setenv("EVAL_ORG_ID", "org")
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_no_default_is_silently_applied(monkeypatch):
    _clear(monkeypatch)
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_missing_one_of_many_names_the_variable(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("EVAL_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("EVAL_REDIS_URL", "redis://h")
    monkeypatch.setenv("EVAL_SITE_ID", "site")
    # EVAL_ORG_ID intentionally absent
    with pytest.raises(ConfigError) as exc:
        Settings.from_env()
    assert "EVAL_ORG_ID" in str(exc.value)
