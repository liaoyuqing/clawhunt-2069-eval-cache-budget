from fastapi.testclient import TestClient

from app.cache import build_subject_cache_key
from app.config import Settings
from app.main import create_app
from tests.conftest import ORG, SITE


def _client(session_factory, cache_store):
    settings = Settings(
        database_url="sqlite+pysqlite://",
        redis_url="fakeredis://",
        site_id=str(SITE),
        default_org_id=str(ORG),
    )
    app = create_app(settings=settings, session_factory=session_factory, cache_store=cache_store)
    return TestClient(app)


def test_health(session_factory, cache_store):
    client = _client(session_factory, cache_store)
    assert client.get("/health").json() == {"status": "ok"}


def test_clear_endpoint_clears_subject(session_factory, cache_store):
    key = build_subject_cache_key(ORG, SITE, "search", "v1", "m", {"q": "a"})
    cache_store.put("subject", key, {"output": "x"}, org_id=ORG, site_id=SITE, source_tool="search")
    client = _client(session_factory, cache_store)
    resp = client.post("/api/eval/cache/clear", json={"tool": "search"})
    assert resp.status_code == 200
    assert resp.json()["cleared"] == 1
    assert cache_store.get("subject", key) is None


def test_clear_endpoint_404s_for_missing_run(session_factory, cache_store):
    client = _client(session_factory, cache_store)
    resp = client.get("/api/eval/runs/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
