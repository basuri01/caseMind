from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from agents.orchestrator import orchestrator_mode
from config import settings
from errors import api_error
from gemini_client import GeminiError, get_client
from schemas import ModelUsage, SystemStatus
from usage import quota_day, usage_for_day

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def status():
    cache_dir = settings.cache_dir
    entries = sum(1 for _ in cache_dir.rglob("*.json")) if cache_dir.exists() else 0
    day = quota_day()
    mode, detail = orchestrator_mode()
    return SystemStatus(
        mock_gemini=settings.mock_gemini,
        gemini_model=settings.gemini_model or None,
        gemini_model_heavy=settings.gemini_model_heavy or None,
        gemini_api_key_configured=bool(settings.gemini_api_key),
        gemini_cache_enabled=settings.gemini_cache,
        gemini_cache_entries=entries,
        orchestrator=mode,
        orchestrator_detail=detail,
        gemini_concurrency=settings.gemini_concurrency,
        quota_day=day,
        usage_today=[ModelUsage(**u) for u in usage_for_day(day)],
    )


class _Ping(BaseModel):
    ok: bool
    message: str


@router.post("/gemini-check")
def gemini_check(tier: Literal["standard", "heavy"] = "standard"):
    """One tiny structured Gemini call (cache bypassed) to confirm the key and model work.

    tier=standard checks GEMINI_MODEL, tier=heavy checks GEMINI_MODEL_HEAVY.
    """
    client = get_client()
    model = client.model_for("healthcheck", tier)
    try:
        r = client.generate_structured(
            agent="healthcheck", schema=_Ping, prompt='Reply with JSON {"ok": true, "message": "pong"}.',
            force=True, tier=tier,
        )
    except GeminiError as e:
        raise api_error(502, "upstream_error", e.message, {"kind": e.kind, "model": model}) from e
    return {"mock": settings.mock_gemini, "tier": tier, "model": model or None, "response": r.model_dump()}
