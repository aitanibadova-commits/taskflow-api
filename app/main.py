from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import Settings
from .db import Database
from .ratelimit import RateLimitMiddleware
from .routers import auth, projects, tasks

log = logging.getLogger("taskflow")

DESCRIPTION = """
Task management API for teams: projects, role-based access, tasks with filters,
comments and stats.

**Auth:** register, then press *Authorize* and log in with your email and password.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db.create_all()
        yield
        app.state.db.engine.dispose()

    app = FastAPI(title="TaskFlow API", version="1.0.0", description=DESCRIPTION, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = Database(settings.database_url)

    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute,
                       login_per_minute=settings.login_rate_limit_per_minute)
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                           allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def request_id_and_timing(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = rid
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
        log.info("%s %s %s %.1fms rid=%s", request.method, request.url.path, response.status_code, ms, rid)
        return response

    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(tasks.router)

    @app.get("/health", tags=["meta"])
    def health():
        with app.state.db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
