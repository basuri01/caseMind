from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from config import settings
from gemini_client import GeminiError, get_client
from schemas import SystemStatus

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def status():
    return SystemStatus(
        mock_gemini=settings.mock_gemini,
        gemini_model_configured=bool(settings.gemini_model),
        gemini_api_key_configured=bool(settings.gemini_api_key),
        orchestrator=settings.orchestrator,
        gemini_concurrency=settings.gemini_concurrency,
    )


class _Ping(BaseModel):
    ok: bool
    message: str


@router.post("/gemini-check")
def gemini_check():
    """Make one tiny structured Gemini call to confirm the key/model work (or that mocks load)."""
    try:
        r = get_client().generate_structured(
            agent="healthcheck",
            schema=_Ping,
            prompt='Reply with JSON {"ok": true, "message": "pong"}.',
        )
    except GeminiError as e:
        raise HTTPException(status_code=502, detail={"kind": e.kind, "message": e.message}) from e
    return {"mock": settings.mock_gemini, "model": settings.gemini_model or None, "response": r.model_dump()}
