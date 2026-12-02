import json

from app.cache import CacheStore, build_subject_cache_key
from app.models import EvalCacheEntry
from tests.conftest import ORG, SITE


def _put(store, key, tool="search"):
    store.put("subject", key, {"output": "o1"}, org_id=ORG, site_id=SITE, source_tool=tool)


def test_put_then_get_roundtrip(cache_store):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key)
    assert cache_store.get("subject", key) == {"output": "o1"}


def test_miss_returns_none(cache_store):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "zz"})
    assert cache_store.get("subject", key) is None


def test_redis_and_db_both_hold_payload(cache_store, session_factory, redis_client):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key)
    assert redis_client.get("evalcache:" + key) is not None
    with session_factory() as s:
        rows = s.query(EvalCacheEntry).filter_by(cache_key=key).all()
        assert len(rows) == 1


def test_expires_at_is_14_days_out(cache_store, session_factory):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key)
    with session_factory() as s:
        row = s.query(EvalCacheEntry).filter_by(cache_key=key).one()
        delta = (row.expires_at - row.created_at).total_seconds()
        assert 14 * 86400 - 5 <= delta <= 14 * 86400 + 5


def test_db_backed_get_after_redis_flush(cache_store, session_factory, redis_client):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key)
    redis_client.flushall()
    assert cache_store.get("subject", key) == {"output": "o1"}


def test_expired_db_entry_is_not_returned(session_factory, redis_client):
    from datetime import datetime, timedelta, timezone

    store = CacheStore(session_factory, redis_client)
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(store, key)
    with session_factory() as s:
        row = s.query(EvalCacheEntry).filter_by(cache_key=key).one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        s.commit()
    redis_client.flushall()
    assert store.get("subject", key) is None


def test_clear_by_tool_only_subject(cache_store, session_factory):
    s_key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    r_key = "r" * 32
    _put(cache_store, s_key, tool="search")
    cache_store.put("review", r_key, {"verdict": "pass"}, org_id=ORG, site_id=SITE, source_tool="search")
    cleared = cache_store.clear_by_tool("search", ORG, SITE)
    assert cleared == 1
    assert cache_store.get("subject", s_key) is None
    assert cache_store.get("review", r_key) == {"verdict": "pass"}


def test_clear_by_tool_removes_redis_and_db(cache_store, session_factory, redis_client):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key, tool="search")
    cache_store.clear_by_tool("search", ORG, SITE)
    assert redis_client.get("evalcache:" + key) is None
    with session_factory() as s:
        live = s.query(EvalCacheEntry).filter_by(cache_key=key, deleted_at=None).all()
        assert live == []


def test_clear_by_tool_leaves_other_tools(cache_store):
    k1 = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    k2 = build_subject_cache_key(ORG, SITE, "summarize", "v1", "m", {"q": "a"})
    _put(cache_store, k1, tool="search")
    _put(cache_store, k2, tool="summarize")
    cache_store.clear_by_tool("search", ORG, SITE)
    assert cache_store.get("subject", k1) is None
    assert cache_store.get("subject", k2) == {"output": "o1"}


def test_hit_count_increments_on_db_backed_hit(cache_store, session_factory, redis_client):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    _put(cache_store, key)
    redis_client.flushall()
    cache_store.get("subject", key)
    with session_factory() as s:
        row = s.query(EvalCacheEntry).filter_by(cache_key=key).one()
        assert row.hit_count >= 1
