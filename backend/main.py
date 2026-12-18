"""CaseMind AI backend. Run: uvicorn main:app --reload (from /backend)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import settings
from db import init_db
from routers import cases, evidence, findings, pipeline, system

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("casemind")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.originals_dir.mkdir(parents=True, exist_ok=True)
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    log.info("CaseMind started. MOCK_GEMINI=%s model=%s", settings.mock_gemini, settings.gemini_model or "(unset)")
    yield


app = FastAPI(
    title="CaseMind AI",
    description="Investigative assistance only. Findings require officer verification.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    # Never fail silently: log and return a readable message.
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {type(exc).__name__}: {exc}"})


@app.get("/health")
def health():
    return {"ok": True, "mock_gemini": settings.mock_gemini}


app.include_router(system.router)
app.include_router(cases.router)
app.include_router(evidence.router)
app.include_router(findings.router)
app.include_router(pipeline.router)
