"""Daily count of real Gemini requests per model (free-tier daily quotas reset at midnight Pacific time)."""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

QUOTA_TZ = ZoneInfo("America/Los_Angeles")
log = logging.getLogger("casemind.usage")
_lock = threading.Lock()


def quota_day(now: datetime | None = None) -> date:
    now = now or datetime.now(QUOTA_TZ)
    return now.astimezone(QUOTA_TZ).date()


def record_request(model: str, outcome: str) -> None:
    """outcome: ok | rate_limited | error. Never raises: counting must not break a pipeline run."""
    from db import SessionLocal
    from models import GeminiUsage

    try:
        with _lock, SessionLocal() as db:
            day = quota_day()
            row = db.scalar(select(GeminiUsage).where(GeminiUsage.day == day, GeminiUsage.model == model))
            if row is None:
                row = GeminiUsage(day=day, model=model, requests=0, rate_limited=0, errors=0)
                db.add(row)
            row.requests += 1
            if outcome == "rate_limited":
                row.rate_limited += 1
            elif outcome == "error":
                row.errors += 1
            db.commit()
    except Exception:  # pragma: no cover - logged, not swallowed silently
        log.exception("Could not record Gemini usage for %s", model)


def usage_for_day(day: date | None = None) -> list[dict]:
    from db import SessionLocal
    from models import GeminiUsage

    day = day or quota_day()
    with SessionLocal() as db:
        rows = db.scalars(select(GeminiUsage).where(GeminiUsage.day == day).order_by(GeminiUsage.model)).all()
        return [
            {"model": r.model, "requests": r.requests, "rate_limited": r.rate_limited, "errors": r.errors}
            for r in rows
        ]
