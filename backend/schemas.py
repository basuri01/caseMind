"""API request/response schemas (separate from the agents' Gemini output schemas)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _check_tz(v: str) -> str:
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"Unknown timezone '{v}'") from e
    return v


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    incident_date: date | None = None
    timezone: str = "Asia/Kolkata"

    _tz = field_validator("timezone")(_check_tz)


class CaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    incident_date: date | None = None
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        return None if v is None else _check_tz(v)


class CaseOut(ORM):
    id: str
    title: str
    incident_date: date | None
    timezone: str
    created_at: datetime
    file_count: int = 0
    finding_count: int = 0


class EvidenceFileOut(ORM):
    id: str
    case_id: str
    filename: str
    type: str
    mime_type: str
    size_bytes: int
    sha256_hash: str
    uploaded_at: datetime
    clock_offset_seconds: int
    processing_status: str
    status_message: str | None
    error_message: str | None


class ClockOffsetUpdate(BaseModel):
    clock_offset_seconds: int = Field(ge=-7 * 24 * 3600, le=7 * 24 * 3600)


class IntegrityItem(BaseModel):
    file_id: str
    filename: str
    expected_sha256: str
    actual_sha256: str | None
    status: Literal["ok", "modified", "missing"]


class IntegrityReport(BaseModel):
    case_id: str
    checked_at: datetime
    all_ok: bool
    files: list[IntegrityItem]


class CitationOut(ORM):
    id: str
    file_id: str
    filename: str | None = None
    file_type: str | None = None
    location: str
    quoted_snippet: str
    verification_status: str
    verification_note: str | None


class FindingOut(ORM):
    id: str
    case_id: str
    finding_type: str
    text: str
    kind: str
    confidence: float
    verification_status: str
    officer_decision: str
    raw_time: str | None
    time_basis: str | None
    media_offset_seconds: float | None
    event_time: datetime | None
    time_approximate: bool
    produced_by: str | None
    extra: dict
    created_at: datetime
    citations: list[CitationOut]


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected", "pending"]
    note: str | None = Field(default=None, max_length=2000)


class AuditOut(ORM):
    id: int
    timestamp: datetime
    case_id: str | None
    actor: str
    action: str
    target_type: str | None
    target_id: str | None
    details: dict


class ModelUsage(BaseModel):
    model: str
    requests: int  # every real HTTP request to generate_content today, incl. retried/failed ones
    rate_limited: int
    errors: int


class SystemStatus(BaseModel):
    mock_gemini: bool
    gemini_model: str | None  # used by document, image, entity, verification, ask
    gemini_model_heavy: str | None  # used by audio, video, correlation, report
    gemini_api_key_configured: bool
    gemini_cache_enabled: bool
    gemini_cache_entries: int
    orchestrator: str
    gemini_concurrency: int
    quota_day: date  # Pacific time; free-tier daily quotas reset at midnight PT
    usage_today: list[ModelUsage]
