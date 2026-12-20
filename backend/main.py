"""CaseMind AI backend. Run: uvicorn main:app --reload (from /backend)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import errors
from config import settings
from db import init_db
from routers import cases, evidence, findings, graph, pipeline, report, snapshots, system

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("casemind")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.originals_dir.mkdir(parents=True, exist_ok=True)
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    from agents.orchestrator import recover_interrupted_runs

    recover_interrupted_runs()  # runs left open by a stopped server become failed with a clear message
    log.info("CaseMind started. MOCK_GEMINI=%s model=%s", settings.mock_gemini, settings.gemini_model or "(unset)")
    yield


app = FastAPI(
    title="CaseMind AI",
    description="Investigative assistance only. Findings require officer verification.",
    version="0.7.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    # Media players and downloads need these when the frontend runs on another origin.
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length", "Content-Disposition"],
)
errors.install(app)


class Health(BaseModel):
    ok: bool
    mock_gemini: bool


@app.get("/health", response_model=Health, tags=["system"])
def health():
    return Health(ok=True, mock_gemini=settings.mock_gemini)


for r in (system.router, cases.router, evidence.router, findings.router, graph.router, pipeline.router,
          report.router, snapshots.router):
    app.include_router(r, responses=errors.ERROR_RESPONSES)
