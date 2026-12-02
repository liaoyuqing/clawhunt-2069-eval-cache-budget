"""FastAPI application factory.

Endpoints:
  GET  /health
  POST /api/eval/cache/clear   clear subject (or explicit-kind) cache for one tool
  GET  /api/eval/runs/{run_id}  read back a persisted run summary
"""
from __future__ import annotations

from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException

from .cache import CacheStore
from .config import Settings
from .models import EvalRun
from .schemas import ClearCacheRequest, ClearCacheResponse, RunSummary


def create_app(
    settings: Settings | None = None,
    session_factory=None,
    cache_store: CacheStore | None = None,
    redis_client=None,
) -> FastAPI:
    app = FastAPI(title="Eval Cache & Budget Runner", version="1.0.0")

    # Lazy default wiring (only when not injected) so importing the module is
    # cheap and tests can inject fakes.
    state: dict = {}

    def get_settings() -> Settings:
        if settings is not None:
            return settings
        if "settings" not in state:
            state["settings"] = Settings.from_env()
        return state["settings"]

    def get_session_factory():
        if session_factory is not None:
            return session_factory
        if "sf" not in state:
            from .db import make_engine, make_session_factory

            engine = make_engine(get_settings().database_url)
            state["sf"] = make_session_factory(engine)
        return state["sf"]

    def get_cache_store() -> CacheStore:
        if cache_store is not None:
            return cache_store
        if "cache" not in state:
            import redis

            rc = redis_client or redis.Redis.from_url(get_settings().redis_url)
            state["cache"] = CacheStore(get_session_factory(), rc)
        return state["cache"]

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/api/eval/cache/clear", response_model=ClearCacheResponse)
    def clear_cache(req: ClearCacheRequest, cfg: Settings = Depends(get_settings), store: CacheStore = Depends(get_cache_store)) -> ClearCacheResponse:
        kind = req.kind or "subject"
        cleared = store.clear_by_tool(req.tool, cfg.default_org_id, cfg.site_id, cache_kind=kind)
        return ClearCacheResponse(cleared=cleared)

    @app.get("/api/eval/runs/{run_id}", response_model=RunSummary)
    def get_run(run_id: UUID, sf=Depends(get_session_factory)) -> RunSummary:
        with sf() as session:
            run = session.get(EvalRun, run_id)
            if run is None or run.deleted_at is not None:
                raise HTTPException(status_code=404, detail="run not found")
            return RunSummary.model_validate(run)

    return app


app = create_app()
