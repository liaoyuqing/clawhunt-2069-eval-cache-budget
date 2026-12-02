"""Engine / session factory helpers.

The URL is never hard-coded; it always comes from Settings (environment). A
plain `postgres` or `postgresql` scheme is normalised to the psycopg driver so
that a bare URL does not fail with a driver-mismatch error.
"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def normalise_url(url: str) -> str:
    """Rewrite bare postgres/postgresql schemes to the psycopg 3 driver."""
    for bare in ("postgresql://", "postgres://"):
        if url.startswith(bare):
            return "postgresql+psycopg://" + url[len(bare):]
    return url


def make_engine(database_url: str) -> Engine:
    return create_engine(normalise_url(database_url), pool_pre_ping=True, future=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
