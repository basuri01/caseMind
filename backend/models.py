"""ORM models. Traceability is the core: every Finding points to its sources via FindingCitation."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base, UTCDateTime, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


# --- Enumerations (stored as plain strings for DB portability) ---
EVIDENCE_TYPES = ("document", "image", "audio", "video")
PROCESSING_STATUSES = ("uploaded", "queued", "processing", "rate_limited", "done", "failed", "skipped")
FINDING_TYPES = ("event", "entity", "contradiction", "gap", "link")  # link = possible same item (inference)
FINDING_KINDS = ("observation", "inference")
VERIFICATION_STATUSES = ("pending", "verified", "unverified", "failed")
OFFICER_DECISIONS = ("pending", "approved", "rejected")


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(300))
    incident_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    files: Mapped[list[EvidenceFile]] = relationship(back_populates="case", cascade="all, delete-orphan")
    findings: Mapped[list[Finding]] = relationship(back_populates="case", cascade="all, delete-orphan")


class EvidenceFile(Base):
    __tablename__ = "evidence_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(500))
    type: Mapped[str] = mapped_column(String(20))  # document | image | audio | video
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    storage_path: Mapped[str] = mapped_column(String(1000))  # original, never modified
    processed_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # agent outputs
    clock_offset_seconds: Mapped[int] = mapped_column(Integer, default=0)
    processing_status: Mapped[str] = mapped_column(String(20), default="uploaded")
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)  # e.g. "rate limited, retrying"
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    case: Mapped[Case] = relationship(back_populates="files")


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    finding_type: Mapped[str] = mapped_column(String(20))  # event | entity | contradiction | gap
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="observation")  # observation | inference
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    verification_status: Mapped[str] = mapped_column(String(20), default="pending")
    officer_decision: Mapped[str] = mapped_column(String(20), default="pending")
    # Timeline fields (events only)
    raw_time: Mapped[str | None] = mapped_column(String(200), nullable=True)
    time_basis: Mapped[str | None] = mapped_column(String(20), nullable=True)  # wall_clock | media_offset
    media_offset_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    event_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # computed, offset applied
    time_approximate: Mapped[bool] = mapped_column(default=False)
    # Agent that produced it and any agent-specific extras (kept separate from core fields)
    produced_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    case: Mapped[Case] = relationship(back_populates="findings")
    citations: Mapped[list[FindingCitation]] = relationship(
        back_populates="finding", cascade="all, delete-orphan", order_by="FindingCitation.position"
    )


class FindingCitation(Base):
    """One source of a finding. Contradictions have two or more."""

    __tablename__ = "finding_citations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("evidence_files.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    location: Mapped[str] = mapped_column(String(200))  # "p1 L12" or "00:01:23"
    quoted_snippet: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="pending")
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # cache marker

    finding: Mapped[Finding] = relationship(back_populates="citations")
    file: Mapped[EvidenceFile] = relationship()


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(20))  # person | vehicle | phone | place | object
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    finding_id: Mapped[str | None] = mapped_column(
        ForeignKey("findings.id", ondelete="SET NULL"), nullable=True
    )  # the 'entity' finding that carries its traceability
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class EntityLink(Base):
    """Graph edge: entity <-> evidence file, or entity <-> entity."""

    __tablename__ = "entity_links"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    target_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=True
    )
    target_entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=True
    )
    relation: Mapped[str] = mapped_column(String(100), default="mentioned_in")
    finding_id: Mapped[str | None] = mapped_column(ForeignKey("findings.id", ondelete="SET NULL"), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    case_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)  # no FK: log outlives rows
    actor: Mapped[str] = mapped_column(String(100), default="officer")
    action: Mapped[str] = mapped_column(String(50))  # upload | view | decision | export | ...
    target_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class PipelineStage(Base):
    """Status of one pipeline stage for a case (optionally for one file)."""

    __tablename__ = "pipeline_stages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str] = mapped_column(String(50))
    file_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|running|rate_limited|done|failed|skipped
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class GeminiUsage(Base):
    """Real (non-mock, non-cached) Gemini generate_content requests per model per quota day."""

    __tablename__ = "gemini_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # quota day (Pacific time, when free-tier quotas reset)
    model: Mapped[str] = mapped_column(String(100), index=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)  # every HTTP attempt, incl. failed/retried ones
    rate_limited: Mapped[int] = mapped_column(Integer, default=0)  # of which answered 429
    errors: Mapped[int] = mapped_column(Integer, default=0)  # of which other errors
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Report(Base):
    """A generated case report (latest one is served). content = the API shape (sections, claims, citations)."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)


class AskEntry(Base):
    """One question to the Ask agent and its checked answer (content = the API shape)."""

    __tablename__ = "ask_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    question: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
