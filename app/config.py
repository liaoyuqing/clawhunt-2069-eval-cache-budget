"""Configuration loading.

Every connection/credential value comes from the environment; there are no
embedded defaults. Missing or blank values raise ConfigError immediately so
that a misconfigured deployment fails at startup instead of at query time.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    """Raised when a required environment variable is missing or blank."""


def _require(name: str) -> str:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        raise ConfigError("missing required environment variable: " + name)
    return value


@dataclass(frozen=True)
class Settings:
    """Runtime settings, all sourced from environment variables."""

    database_url: str
    redis_url: str
    site_id: str
    default_org_id: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=_require("EVAL_DATABASE_URL"),
            redis_url=_require("EVAL_REDIS_URL"),
            site_id=_require("EVAL_SITE_ID"),
            default_org_id=_require("EVAL_ORG_ID"),
        )
