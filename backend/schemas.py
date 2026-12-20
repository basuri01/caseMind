"""API request/response schemas (separate from the agents' Gemini output schemas)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Enumerations (documented in docs/api/API_NOTES.md; keep in sync with models.py) ---
EvidenceType = Literal["document", "image", "audio", "video"]
ProcessingStatus = Literal["uploaded", "queued", "processing", "rate_limited", "done", "failed", "skipped"]
FindingType = Literal["event", "entity", "contradiction", "gap", "link"]
FindingKind = Literal["observation", "inference"]
VerificationStatus = Literal["pending", "verified", "unverified", "failed"]
OfficerDecision = Literal["pending", "approved", "rejected"]
Certainty = Literal["direct", "paraphrase", "inferred"]
Polarity = Literal["affirmative", "negative"]
TimeBasis = Literal["wall_clock", "media_offset", "on_screen_clock"]
ResolvedTimeBasis = Literal["explicit", "24h", "context_word", "surrounding_events", "on_screen_clock"]
CasePipelineStatus = Literal["not_run", "running", "done", "done_with_errors", "failed"]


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
    pipeline_status: CasePipelineStatus = Field(
        default="not_run", description="Latest pipeline run: not_run | running | done | done_with_errors | failed")


class EvidenceFileOut(ORM):
    id: str
    case_id: str
    filename: str
    type: EvidenceType
    mime_type: str
    size_bytes: int
    sha256_hash: str
    uploaded_at: datetime
    clock_offset_seconds: int
    processing_status: ProcessingStatus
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


class Locator(BaseModel):
    """The citation location, parsed. Use it to open the source at the cited spot."""
    kind: Literal["text", "media", "image", "unknown"] = Field(
        description="text: page/line in a document; media: seconds in audio/video; image: a region description")
    page: int | None = Field(default=None, description="1-based page (text)")
    line_start: int | None = Field(default=None, description="1-based first line on that page (text)")
    line_end: int | None = Field(default=None, description="1-based last line, inclusive (text)")
    start_seconds: float | None = Field(default=None, description="Seconds from the start of the file (media)")
    end_seconds: float | None = Field(default=None, description="End of the cited range in seconds (media)")
    region: str | None = Field(default=None, description="Image region, e.g. 'centre-right' (image)")


class CitationOut(ORM):
    id: str
    file_id: str
    filename: str | None = None
    file_type: EvidenceType | None = None
    location: str = Field(description="Human-readable location: 'p1 L12-13', 'audio 00:17-00:19', "
                                      "'video 00:03-00:04', 'image: centre'")
    locator: Locator
    quoted_snippet: str = Field(description="Exact quote from the source (empty for images and video)")
    verification_status: VerificationStatus
    verification_note: str | None
    claim: str | None = Field(default=None, description="For contradictions/gaps/links: what this source says")


class DecisionInfo(BaseModel):
    decided_by: str
    decided_at: datetime
    note: str | None = None


class FindingOut(ORM):
    id: str
    case_id: str
    finding_type: FindingType
    text: str
    kind: FindingKind
    certainty: Certainty | None = Field(default=None, description="direct | paraphrase | inferred (when known)")
    confidence: float
    verification_status: VerificationStatus
    officer_decision: OfficerDecision
    decision: DecisionInfo | None = Field(default=None, description="Who/when of the latest officer decision")
    raw_time: str | None
    time_basis: TimeBasis | None
    media_offset_seconds: float | None
    event_time: datetime | None
    time_approximate: bool
    polarity: Polarity | None = None
    procedural: bool = False
    produced_by: str | None
    extra: dict = Field(description="Agent-specific details; not part of the stable contract")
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
    orchestrator: Literal["python", "adk"] = Field(
        description="Orchestrator that runs the pipeline: ORCHESTRATOR from .env, or python when adk cannot be used")
    orchestrator_detail: str = Field(description="What the active orchestrator is, or why adk fell back to python")
    gemini_concurrency: int
    quota_day: date  # Pacific time; free-tier daily quotas reset at midnight PT
    usage_today: list[ModelUsage]


# ---------------- timeline ----------------
class TimelineEvent(BaseModel):
    finding_id: str
    event_time: datetime | None = Field(description="UTC; null for untimed events")
    local_time: str | None = Field(description="'YYYY-MM-DD HH:MM:SS' in the case timezone, clock offset applied")
    local_end: str | None = Field(description="End of a time range, same format, or null")
    display_time: str = Field(description="Ready-made label, e.g. '~2026-12-10 21:10 (±15 min, AM/PM inferred)'")
    approximate: bool
    tolerance_minutes: int
    time_basis: ResolvedTimeBasis | None = Field(description="How the clock time was decided")
    meridiem_inferred: bool = Field(description="AM/PM was not stated; inferred from a context word or other events")
    time_reason: str | None = Field(description="Why AM/PM was inferred")
    untimed_reason: str | None
    candidates: list[str] | None = Field(description="Possible HH:MM values when AM/PM could not be decided")
    raw_time: str | None = Field(description="The time exactly as written/spoken in the source")
    text: str
    polarity: Polarity
    procedural: bool
    kind: FindingKind
    certainty: Certainty | None
    confidence: float
    verification_status: VerificationStatus
    officer_decision: OfficerDecision
    file_id: str | None
    filename: str | None
    file_type: EvidenceType | None
    location: str | None
    locator: Locator | None
    quoted_snippet: str | None
    entity_ids: list[str] = Field(description="Entities mentioned at the same source location (same file, "
                                              "overlapping lines or time range); for filtering by person/vehicle")


class TimelineOut(BaseModel):
    case_id: str
    timezone: str
    incident_date: date | None
    events: list[TimelineEvent] = Field(description="Timed events, sorted by local_time")
    untimed: list[TimelineEvent] = Field(description="Events without a usable time, in source order")
    hidden_procedural: int = Field(description="How many procedural events were left out")


# ---------------- correlation (contradictions, gaps, possible links) ----------------
class ContradictionOut(FindingOut):
    aspect: Literal["time", "place", "presence", "sequence", "description", "other"] | None
    times: list[str] = Field(description="display_time of each conflicting event, in citation order")
    checks: list[str] = Field(description="Notes from the code checks (e.g. a time was inferred)")


class GapOut(FindingOut):
    references: list[str] = Field(description="What the sources say exists but was never uploaded")
    evidence_kind: list[str] = Field(description="cctv | photo | video | audio | document | other")


class LinkOut(FindingOut):
    link_type: Literal["same_vehicle", "same_person", "same_object", "same_place", "other"] | None
    items: list[str] = Field(description="Names/descriptions of the items possibly linked")
    entity_ids: list[str] = Field(description="Entity ids involved (graph nodes)")
    consistent_points: list[str]
    inconsistent_points: list[str] = Field(description="Details that differ: show them prominently")


class CoveredReference(BaseModel):
    reference: str
    description: str
    source: str
    uploaded_file: str
    reason: str


class ExcludedReference(BaseModel):
    file: str
    location: str
    description: str
    reason: str


class CorrelationOut(BaseModel):
    case_id: str
    contradictions: list[ContradictionOut]
    gaps: list[GapOut]
    links: list[LinkOut]
    covered_references: list[CoveredReference] = Field(
        description="Evidence mentioned in a source that IS uploaded (so not a gap), with the matching file")
    excluded_references: list[ExcludedReference] = Field(
        description="Evidence references that can never be gaps (e.g. 'there is no camera'), and why")


# ---------------- graph ----------------
class GraphNode(BaseModel):
    id: str = Field(description="'file:<file_id>' or 'entity:<entity_id>'")
    node_type: Literal["evidence", "entity"]
    label: str
    file_type: EvidenceType | None = Field(default=None, description="evidence nodes")
    entity_type: str | None = Field(default=None, description="entity nodes: person | vehicle | phone | place | "
                                                              "object | organization | other")
    ref_id: str = Field(description="file_id or entity_id")
    attributes: dict = Field(default_factory=dict)
    finding_ids: list[str] = Field(default_factory=list,
                                   description="Findings to show in the side panel (mentions, events, analysis)")


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    edge_type: Literal["mentioned_in", "relation", "contradiction", "possible_link"]
    label: str | None = None
    finding_id: str | None = Field(default=None, description="The finding behind this edge, if any")
    officer_decision: OfficerDecision | None = None


class GraphOut(BaseModel):
    case_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]


# ---------------- source viewers ----------------
class NumberedTextOut(BaseModel):
    file_id: str
    filename: str
    method: Literal["text", "pdf_text", "pdf_scanned"]
    has_text_layer: bool
    pages: list[list[str]] = Field(description="pages[p-1][l-1] = text of page p, line l (citation numbering)")


class SpokenValueOut(BaseModel):
    spoken: str = Field(description="Exactly as spoken, e.g. 'सवा दस बजे'")
    kind: str = Field(description="time | date | phone | registration | amount | number")
    normalised: str = Field(description="Normalised form, e.g. '9875643210'; may be empty")
    in_text: bool | None = Field(default=None, description="Whether the spoken form is in the segment text")


class TranscriptSegment(BaseModel):
    start: str = Field(description="MM:SS from the start of the recording")
    end: str = Field(description="MM:SS")
    start_seconds: float | None = Field(description="start in seconds (for player.currentTime)")
    end_seconds: float | None
    speaker: str = Field(description="Role label (Operator, Caller...); a name only if the speaker said it")
    language: str | None = None
    text: str = Field(description="As spoken, original script (Hindi in Devanagari)")
    text_en: str | None = Field(default=None, description="English translation")
    values: list[SpokenValueOut] = Field(default_factory=list)


class TranscriptOut(BaseModel):
    file_id: str
    filename: str
    language: str | None
    transcript: list[TranscriptSegment]


# ---------------- report and ask (Phase 6) ----------------
def quote_citation_id(file_id: str, location: str, quote: str) -> str:
    """Stable opaque id for a direct quote (it has no citation row)."""
    import hashlib

    return hashlib.sha256(f"{file_id}|{location}|{quote}".encode("utf-8")).hexdigest()[:32]


class ClaimCitation(CitationOut):
    """A source behind a report claim or an Ask answer: every CitationOut field (same names and types) plus the
    finding it came from. For a citation of a finding, id = citation_id (the finding citation's id)."""
    finding_id: str | None = Field(description="The finding this citation came from (null for a direct quote of "
                                               "the source text cited by the Ask agent)")
    citation_id: str | None = Field(description="The finding citation's id, when it came from a finding "
                                                "(null for a direct quote)")
    filename: str
    file_type: EvidenceType

    @model_validator(mode="before")
    @classmethod
    def _fill_ids(cls, data):
        # Reports and answers stored before contract 0.7.0 have no id/claim.
        if isinstance(data, dict) and not data.get("id"):
            data = {**data, "id": data.get("citation_id") or quote_citation_id(
                data.get("file_id", ""), data.get("location", ""), data.get("quoted_snippet", ""))}
        return data


ReportSectionKey = Literal["summary", "timeline", "contradictions", "gaps", "possible_links", "follow_ups"]


class ReportClaim(BaseModel):
    id: str = Field(description="Stable within one report, e.g. 'summary-1'")
    text: str
    finding_ids: list[str] = Field(description="Findings this claim rests on (open them in the traceability panel)")
    citations: list[ClaimCitation] = Field(description="All citations of those findings, attached in code")
    pending_review: bool = Field(description="At least one cited finding is still pending officer review")
    inference: bool = Field(description="At least one cited finding is an inference")
    verification_status: VerificationStatus = Field(description="Worst verification status of the cited findings")
    labels: list[str] = Field(description="Ready-made badges: 'pending officer review', 'inference', "
                                          "'unverified', 'citation failed'")
    checks: list[str] = Field(description="Warnings from code checks, e.g. a time not found in the cited findings")


class ReportSection(BaseModel):
    key: ReportSectionKey
    title: str
    claims: list[ReportClaim]


class DroppedClaim(BaseModel):
    section: str
    text: str
    reason: str


class ReportFile(BaseModel):
    file_id: str
    filename: str
    type: EvidenceType
    sha256: str


class ReportOut(BaseModel):
    id: str
    case_id: str
    case_title: str
    incident_date: date | None
    timezone: str
    created_at: datetime
    model: str | None = Field(description="Model that wrote it ('mock' in mock mode)")
    disclaimer: str
    files: list[ReportFile]
    sections: list[ReportSection] = Field(description="Always the six sections, in report order (may be empty)")
    dropped: list[DroppedClaim] = Field(description="Claims removed by code checks (no valid citation, guilt...)")
    dropped_count: int
    excluded_rejected: int = Field(description="Findings left out because the officer rejected them")
    pending_review_count: int = Field(description="Cited findings still pending officer review")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000, description="Hindi or English")


class AskConflict(BaseModel):
    finding_id: str = Field(description="The contradiction finding")
    text: str
    both_sides_cited: bool = Field(description="false = the model cited one side only; code added the other "
                                               "side's citations and a warning")


class AskOut(BaseModel):
    id: str
    case_id: str
    created_at: datetime
    question: str
    answer: str = Field(description="In the language of the question")
    answerable: Literal["yes", "partly", "no"] = Field(
        description="no = the evidence does not answer the question (the answer says so)")
    cited: bool = Field(description="At least one citation backs the answer")
    uncited: bool = Field(description="true = the answer claims to answer (yes/partly) but no valid "
                                                     "citation supports it: never present it as fact")
    warnings: list[str] = Field(description="Show prominently, e.g. 'uncited answer'")
    finding_ids: list[str] = Field(
        description="Findings the answer rests on (open them in the traceability panel)")
    citations: list[ClaimCitation]
    conflicts: list[AskConflict] = Field(
        description="Recorded contradictions the answer touches, and whether it cites every side")
    model: str | None

    @model_validator(mode="before")
    @classmethod
    def _fill_new_fields(cls, data):
        # Answers stored before contract 0.7.0 lack uncited / finding_ids.
        if isinstance(data, dict):
            data = dict(data)
            if "uncited" not in data:
                data["uncited"] = data.get("answerable") != "no" and not data.get("citations")
            data.setdefault("conflicts", [])
            if "finding_ids" not in data:
                data["finding_ids"] = list(dict.fromkeys(
                    c.get("finding_id") for c in data.get("citations") or [] if c.get("finding_id")))
        return data


# --- Demo snapshots ---
class SnapshotOut(BaseModel):
    """A snapshot on disk, shaped like a row of the cases list."""
    name: str = Field(description="Folder name under snapshots/; pass it to POST /snapshots/load")
    ok: bool = Field(description="false = the folder is unreadable; error says why (it cannot be loaded)")
    error: str | None = None
    is_default: bool = Field(description="The demo snapshot (DEMO_SNAPSHOT); the 'Load demo snapshot' button loads it")
    title: str | None = None
    incident_date: date | None = None
    timezone: str | None = None
    created_at: datetime | None = Field(default=None, description="When the snapshot was saved")
    source_case_id: str | None = None
    pipeline_status: CasePipelineStatus | None = None
    file_count: int = 0
    finding_count: int = 0
    has_report: bool = False
    ask_count: int = 0
    size_bytes: int = 0
    loaded_case_ids: list[str] = Field(default_factory=list,
                                       description="Existing cases loaded from this snapshot (oldest first)")


class SnapshotLoadIn(BaseModel):
    name: str | None = Field(default=None, description="Snapshot name; empty = the demo snapshot (DEMO_SNAPSHOT)")
    reset: bool = Field(default=False, description="Delete the cases loaded earlier from this snapshot first "
                                                   "(demo reset). Other cases are never touched.")


class SnapshotLoadOut(BaseModel):
    case: CaseOut = Field(description="The new case (new ids); refresh the cases list and highlight it")
    snapshot: str
    source_case_id: str | None
    removed_case_ids: list[str] = Field(description="Earlier copies deleted because reset was true")
    integrity: IntegrityReport = Field(description="Every imported original re-hashed after copying")
