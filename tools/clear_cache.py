"""CLI: python -m tools.clear_cache --tool <name> [--kind subject|review].

Defaults to clearing only that tool's SUBJECT cache; the review cache is left
untouched unless --kind review (or --kind all) is given explicitly. Both the
Redis fast path and the durable DB mirror are cleared.
"""
from __future__ import annotations

import argparse
import sys

from app.cache import CacheStore
from app.config import ConfigError, Settings
from app.db import make_engine, make_session_factory
from app.models import Base


def _make_redis(url: str):
    if url.startswith("fakeredis://") or url == "fakeredis":
        import fakeredis

        return fakeredis.FakeRedis()
    import redis

    return redis.Redis.from_url(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clear eval cache by tool")
    parser.add_argument("--tool", required=True)
    parser.add_argument("--kind", default="subject", choices=["subject", "review", "all"])
    args = parser.parse_args(argv)

    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print("CONFIG ERROR:", exc, file=sys.stderr)
        return 2

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    store = CacheStore(session_factory, _make_redis(settings.redis_url))

    kinds: list[str | None]
    if args.kind == "all":
        kinds = [None]
    else:
        kinds = [args.kind]

    total = 0
    for kind in kinds:
        total += store.clear_by_tool(args.tool, settings.default_org_id, settings.site_id, cache_kind=kind)
    print("cleared " + str(total) + " cache entries for tool=" + args.tool + " kind=" + args.kind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
