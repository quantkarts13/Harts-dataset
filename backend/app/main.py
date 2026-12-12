"""FastAPI entry point for the H&R Agent Orchestrator B2B SaaS platform."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import (
    agent_assistant,
    analytics_reports,
    auth,
    billing_integrations,
    campaigns,
    creatives,
    evidence,
    experiments,
    organizations,
)
from .core.config import settings
from .core.logging import logger
from .db.session import Base, engine
import app.models  # noqa: F401


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    logger.info("H&R Agent Orchestrator SaaS API initialized (%s).", settings.DATABASE_URL.split("://")[0])
    yield


app = FastAPI(
    title="H&R Agent Orchestrator B2B SaaS API",
    description="Multi-tenant Agentic AI Marketing Decision Intelligence Platform.",
    version="2.0.0",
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
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
    }


for router in [
    auth.router,
    organizations.router,
    campaigns.router,
    creatives.router,
    evidence.router,
    experiments.router,
    agent_assistant.router,
    analytics_reports.router,
    billing_integrations.router,
]:
    app.include_router(router, prefix=settings.API_PREFIX)
