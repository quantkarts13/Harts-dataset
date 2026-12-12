"""FastAPI application entry point for the Zero-Cost Autonomous Campaign AI Agent."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import load_dataset_cached
from api.database import init_db
from api.routes import agent, campaigns, evaluation, health


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("campaign_api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    load_dataset_cached()
    logger.info("Campaign API initialized with SQLite state and read-only campaign dataset.")
    yield


app = FastAPI(
    title="Orchestrate Autonomous Campaign AI Agent API",
    description=(
        "Zero-cost autonomous campaign AI agent platform powered by local Ollama (or transparent deterministic fallback), "
        "dynamic tool orchestration, scikit-learn advisory ML, and the deterministic decision engine."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins_env = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
)
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "message": str(exc)},
    )


app.include_router(health.router)
app.include_router(campaigns.router)
app.include_router(agent.router)
app.include_router(evaluation.router)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Orchestrate Autonomous Campaign AI Agent API",
        "docs": "/docs",
        "health": "/api/health",
    }

