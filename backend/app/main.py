"""FastAPI entry point for the H&R Agent Orchestrator B2B SaaS platform."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from .api import (
    agent_assistant,
    analytics_reports,
    auth,
    billing_integrations,
    campaigns,
    creatives,
    evidence,
    experiments,
    geo,
    harts,
    harts_converter,
    harts_copilot,
    harts_platform,
    organizations,
)
from .core.cache import cache
from .core.config import COMPETITION_CODE_DIR, settings
from .core.logging import logger
from .db.session import Base, engine, get_db
from .services.geo_service import is_postgis_available
import app.models  # noqa: F401


if str(COMPETITION_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_CODE_DIR))

from agent.engine_bridge import load_dataset_cached
from api import database as legacy_db
from api.routes import (
    agent as legacy_agent,
    campaigns as legacy_campaigns,
    evaluation as legacy_evaluation,
    health as legacy_health,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not settings.DATABASE_URL.startswith("sqlite"):
        try:
            with engine.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
                conn.commit()
        except Exception as exc:
            logger.warning("PostGIS extension check skipped: %s", exc)

    Base.metadata.create_all(bind=engine)
    legacy_db.init_db()
    load_dataset_cached()
    logger.info("H&R Agent Orchestrator SaaS API initialized (%s).", settings.DATABASE_URL.split("://")[0])
    yield


app = FastAPI(
    title="H&R Agent Orchestrator B2B SaaS API",
    description="Multi-tenant Agentic AI Marketing Decision Intelligence Platform with Redis & PostGIS.",
    version="2.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get(f"{settings.API_PREFIX}/health", tags=["System"])
def health_check(db: Session = Depends(get_db)) -> dict:
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "database_dialect": db.bind.dialect.name if db.bind else "unknown",
        "postgis_enabled": is_postgis_available(db),
        "cache": cache.health(),
    }


# SaaS v1 routes (/api/v1/*)
for router in [
    auth.router,
    organizations.router,
    campaigns.router,
    creatives.router,
    evidence.router,
    experiments.router,
    geo.router,
    agent_assistant.router,
    analytics_reports.router,
    billing_integrations.router,
    harts.router,
    harts_converter.router,
    harts_copilot.router,
    harts_platform.router,
]:
    app.include_router(router, prefix=settings.API_PREFIX)

# Archive / Dashboard compatibility routes (/api/*)
for legacy_router in [
    legacy_health.router,
    legacy_campaigns.router,
    legacy_agent.router,
    legacy_evaluation.router,
]:
    app.include_router(legacy_router)
