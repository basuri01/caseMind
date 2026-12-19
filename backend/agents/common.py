"""Shared pieces for agents: Gemini output schemas, guardrail instructions, finding builders."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from models import EvidenceFile, Finding, FindingCitation

GUARDRAILS = """You are an evidence-reading assistant for an Indian police investigating officer.
Rules you must always follow:
- Report only what the source actually says or shows. Do not guess, embellish or fill gaps.
- Never identify a person from their face or appearance. Describe unnamed people only by visible appearance
  (for example "man in red jacket"). Only use a person's name when the source itself states it.
- Never state or imply that anyone is guilty or is the offender. Describe actions neutrally.
- For every finding give its certainty: "direct" when the source states or shows it explicitly and your
  quote says it; "paraphrase" when the source states it but you reworded or combined parts; "inferred" when
  the source does not state it and you deduced it. Certainty is about how faithfully you read the source,
  not about whether the event is true.
- Sources may be in Hindi, English or a mix. Write descriptions in English. Copy quoted snippets exactly in
  the source's original language and script, never translated.
"""

EntityType = Literal["person", "vehicle", "phone", "place", "object", "organization"]
Certainty = Literal["direct", "paraphrase", "inferred"]
Polarity = Literal["affirmative", "negative"]
EvidenceKind = Literal["cctv", "photo", "audio", "video", "document", "physical", "other"]
EvidenceStatus = Literal["exists", "does_not_exist", "unclear"]

# Fixed confidence per certainty level (the model never picks a free number).
CERTAINTY_CONFIDENCE: dict[str, float] = {"direct": 0.95, "paraphrase": 0.75, "inferred": 0.5}
# Confidence of a finding whose citation failed verification (the quote is not where it says).
FAILED_CITATION_CONFIDENCE = 0.25

_CERTAINTY_DESC = ("direct = explicitly stated and the quote says it; paraphrase = stated but reworded or "
                   "combined; inferred = not stated, deduced")


def certainty_kind(certainty: str) -> str:
    """Map certainty to the finding kind shown to the officer."""
    return "inference" if certainty == "inferred" else "observation"


# ---------------- document agent output ----------------
class TextCitation(BaseModel):
    page: int = Field(description="Page number from the [pX Ly] marker")
    line_start: int = Field(description="First line number of the quoted text, from the [pX Ly] marker")
    line_end: int = Field(description="Last line number of the quoted text (same as line_start for one line)")
    quoted_snippet: str = Field(
        description="Exact text copied character for character from the cited lines, in the original language "
        "and script, without the [pX Ly] markers. Keep it short (under 200 characters) but long enough to "
        "support the finding."
    )
    snippet_en: str = Field(description="English translation of quoted_snippet if it is not English, else empty")


class DocEvent(BaseModel):
    description: str = Field(description="One distinct action, occurrence or state, in neutral English")
    raw_time: str = Field(description="The time exactly as written in the source (e.g. 'around 9:10 PM', "
                          "'रात 9:30 बजे'), or empty if no time is given")
    date_text: str = Field(description="The date exactly as written, or empty")
    place: str = Field(description="Where it happened, as stated, or empty")
    participants: list[str] = Field(description="People involved, by name if the source names them, otherwise "
                                    "by appearance")
    polarity: Polarity = Field(description="negative when the source says something did NOT happen, was NOT "
                               "seen or was NOT found (e.g. 'I did not see anyone take it', 'no usable "
                               "fingerprints were found'); otherwise affirmative")
    certainty: Certainty = Field(description=_CERTAINTY_DESC)
    citation: TextCitation


class DocEntity(BaseModel):
    entity_type: EntityType
    name: str = Field(description="As written in the source (original script)")
    name_en: str = Field(description="English or transliterated form of the name")
    description: str
    role: str = Field(description="Role in the case as stated, e.g. complainant, witness, stolen vehicle; or empty")
    identifiers: list[str] = Field(description="Registration numbers, phone numbers, exhibit numbers, etc.")
    appearance_only: bool = Field(description="True if this is a person known only by appearance, not by name")
    certainty: Certainty = Field(description=_CERTAINTY_DESC)
    citation: TextCitation


class DocEvidenceReference(BaseModel):
    description: str = Field(description="Evidence that the source mentions, e.g. 'petrol pump camera footage'")
    evidence_kind: EvidenceKind
    status: EvidenceStatus = Field(
        description="exists = the source says this evidence exists or may exist (e.g. 'the petrol pump camera "
        "faces the road', 'footage has been requested'); does_not_exist = the source says there is no such "
        "evidence (e.g. 'there is no camera outside my shop'); unclear = the source is ambiguous"
    )
    citation: TextCitation


class DocumentExtraction(BaseModel):
    document_type: str = Field(description="e.g. FIR, witness statement, forensic report")
    language: str = Field(description="Main language(s) of the document")
    summary: str = Field(description="Two or three neutral English sentences")
    events: list[DocEvent]
    entities: list[DocEntity]
    evidence_references: list[DocEvidenceReference]


# ---------------- image agent output ----------------
class ImageObservation(BaseModel):
    description: str = Field(description="What is visible, in neutral English")
    region: str = Field(description="Where in the image, e.g. 'centre', 'top-left', 'foreground'")
    visible_text: str = Field(description="Any text readable in that region exactly as shown, or empty")
    certainty: Certainty = Field(description="direct = clearly visible; paraphrase = visible but summarised; "
                                 "inferred = not directly visible, deduced")


class ImageEntity(BaseModel):
    entity_type: EntityType
    name: str = Field(description="For people: an appearance description only, never a name or identity. "
                      "For vehicles/objects: a short description.")
    description: str
    identifiers: list[str] = Field(description="Readable registration plates, phone numbers or signage text")
    region: str
    visible_text: str


class ImageExtraction(BaseModel):
    summary: str
    visible_timestamp: str = Field(description="Any date/time printed in the image exactly as shown, or empty")
    observations: list[ImageObservation]
    entities: list[ImageEntity]


# ---------------- entity agent output ----------------
class EntityGroup(BaseModel):
    canonical_name: str = Field(description="Best English name/description for the merged entity")
    entity_type: EntityType
    member_ids: list[str] = Field(description="Candidate ids (C1, C2, ...) that refer to this same entity")
    aliases: list[str]
    description: str
    certainty: Certainty = Field(description="direct = the sources explicitly show these are the same; "
                                 "paraphrase = clearly the same but described differently; inferred = deduced")


Predicate = Literal["phone_of", "owner_of", "located_at", "resides_at", "works_at", "seen_at", "seen_with",
                    "possession_of", "related_to"]

PREDICATE_GUIDE = """Allowed predicates (read as: subject PREDICATE object):
  phone_of       phone -> person/organisation   '+91 90000 12345' phone_of 'Rahul Verma'
  owner_of       person/organisation -> vehicle/object/place/business
                                                'Rahul Verma' owner_of 'UP16 AB 4521';
                                                'Ramesh Kumar Sharma' owner_of 'Sharma General Store'
  located_at     vehicle/object/organisation -> place
                                                'UP16 AB 4521' located_at 'Sharma General Store' (it was parked there);
                                                'Exhibit A' located_at 'Sharma General Store' (it was found there)
  resides_at     person -> place                'Amit Sharma' resides_at 'Market Road, Sector 18' (lives there)
  works_at       person -> organisation/place   'SI Pooja Rawat' works_at 'PS Sector 20, Noida'
  seen_at        person/vehicle -> place        'man in red jacket' seen_at 'Sharma General Store'
  seen_with      person -> vehicle/object/person 'man in red jacket' seen_with 'black motorcycle'
  possession_of  person/organisation -> object/vehicle/phone, when the source says it is held but not owned
                                                'Forensic Science Laboratory' possession_of 'Exhibit A'
  related_to     anything else the source states; use only when none of the above fits
Use owner_of for a shopkeeper and their own shop (not resides_at, unless the source says they live there).
"""


class EntityRelation(BaseModel):
    """Read as one sentence: <subject> <predicate> <object>."""

    subject_id: str = Field(description="Candidate id of the SUBJECT. In '+91 90000 12345 phone_of Rahul Verma' "
                            "the subject is the phone number.")
    predicate: Predicate = Field(description=PREDICATE_GUIDE)
    object_id: str = Field(description="Candidate id of the OBJECT. In '+91 90000 12345 phone_of Rahul Verma' "
                           "the object is Rahul Verma.")
    basis_ids: list[str] = Field(description="Candidate ids whose source text supports this relation")


class EntityResolution(BaseModel):
    groups: list[EntityGroup]
    relations: list[EntityRelation]


# ---------------- helpers ----------------
_MARKER_RE = re.compile(r"\[p\d+\s*L\d+\]\s?")


def clean_snippet(s: str) -> str:
    """Remove [pX Ly] line markers a model sometimes copies into multi-line quotes. The raw model output is
    kept unchanged in the processed extraction file; only the finding's snippet is cleaned."""
    return _MARKER_RE.sub("", s or "").strip()


def gap_eligible(ref: DocEvidenceReference) -> bool:
    """Only evidence the source says exists can ever become a gap. 'There is no camera' never can."""
    return ref.status == "exists"


def text_location(c: TextCitation) -> str:
    if c.line_end and c.line_end != c.line_start:
        return f"p{c.page} L{c.line_start}-{c.line_end}"
    return f"p{c.page} L{c.line_start}"


def make_finding(
    *, case_id: str, file: EvidenceFile, finding_type: str, text: str, kind: str, confidence: float,
    location: str, snippet: str, produced_by: str, extra: dict | None = None, raw_time: str | None = None,
) -> Finding:
    f = Finding(
        case_id=case_id, finding_type=finding_type, text=text.strip(), kind=kind,
        confidence=max(0.0, min(1.0, float(confidence))), produced_by=produced_by, extra=extra or {},
        raw_time=(raw_time or None), time_basis="wall_clock" if raw_time else None,
        verification_status="pending", officer_decision="pending",
    )
    f.citations.append(FindingCitation(file_id=file.id, position=0, location=location, quoted_snippet=snippet or ""))
    return f
