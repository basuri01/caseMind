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


# ---------------- audio / video agent output (Phase 3) ----------------
MEDIA_TIME_HELP = "Position in the recording as MM:SS from its start (e.g. 01:05)"


class MediaQuote(BaseModel):
    start: str = Field(description=MEDIA_TIME_HELP)
    end: str = Field(description=MEDIA_TIME_HELP)
    quote: str = Field(description="The words from the transcript that support this item, copied exactly "
                                   "(same language and script)")


SpokenValueKind = Literal["time", "date", "phone", "registration", "amount", "number"]


class SpokenValue(BaseModel):
    spoken: str = Field(description="Exactly as it appears in the segment text (words stay words)")
    kind: SpokenValueKind
    normalised: str = Field(description="time: HH:MM 24-hour, using context such as morning/evening/night; "
                                        "date: YYYY-MM-DD; phone and number: digits only; registration: "
                                        "uppercase with spaces, e.g. 'DL 3C AB 1234'; amount: digits only. "
                                        "Empty if it cannot be worked out")


class AudioSegment(BaseModel):
    start: str = Field(description=MEDIA_TIME_HELP)
    end: str = Field(description=MEDIA_TIME_HELP)
    speaker: str = Field(description="Role label such as 'Operator' or 'Caller', or 'Speaker 1'. Add a name only "
                                     "if the speaker states it, as 'Caller (says his name is X)'")
    language: str = Field(description="Language(s) of this segment, e.g. 'Hindi', 'Hindi + English'")
    text: str = Field(description="Exactly what was said, in the original language and script: Hindi in "
                                  "Devanagari, English words in Latin script as spoken. Numbers and times exactly "
                                  "as spoken: words stay words, digits only if spoken digit by digit. Do not "
                                  "correct, complete or translate.")
    text_en: str = Field(description="English translation of this segment")
    values: list[SpokenValue] = Field(description="Every number, time, date, phone number, registration number "
                                                  "and amount said in this segment")


class AudioEvent(BaseModel):
    description: str = Field(description="One action, observation or statement, in neutral English")
    raw_time: str = Field(description="Clock time stated by the speaker, exactly as spoken (words stay words), "
                                      "or empty")
    time_normalised: str = Field(description="raw_time as HH:MM 24-hour, using context such as "
                                             "morning/evening/night; empty if no time or it cannot be worked out")
    date_text: str = Field(description="Date stated by the speaker exactly as spoken, or empty")
    place: str
    participants: list[str]
    polarity: Polarity
    certainty: Certainty
    citation: MediaQuote


class AudioEntity(BaseModel):
    entity_type: EntityType
    name: str = Field(description="As spoken, in the original script")
    name_en: str = Field(description="English / Latin-script form")
    description: str
    role: str = Field(description="Role in the recording, e.g. caller, operator, complainant; never suspect")
    identifiers_spoken: list[str] = Field(description="Registration or phone numbers exactly as spoken in the "
                                                      "transcript (words stay words)")
    identifiers: list[str] = Field(description="The same identifiers normalised, in the same order: phone numbers "
                                               "as digits, registrations uppercase with spaces")
    certainty: Certainty
    citation: MediaQuote


class AudioEvidenceReference(BaseModel):
    description: str
    evidence_kind: EvidenceKind
    status: EvidenceStatus
    citation: MediaQuote


class AudioExtraction(BaseModel):
    language: str
    summary: str = Field(description="Two or three neutral English sentences")
    transcript: list[AudioSegment] = Field(description="The whole recording, in order, one segment per turn")
    events: list[AudioEvent]
    entities: list[AudioEntity]
    evidence_references: list[AudioEvidenceReference]


class ClockReading(BaseModel):
    at: str = Field(description=MEDIA_TIME_HELP)
    text: str = Field(description="On-screen date/time exactly as shown at that moment")


class VideoEvent(BaseModel):
    start: str = Field(description=MEDIA_TIME_HELP)
    end: str = Field(description=MEDIA_TIME_HELP)
    clock_text: str = Field(description="On-screen clock exactly as shown at the start of the event, or empty")
    description: str = Field(description="What happens, neutrally: vehicles and people's actions with vehicles")
    subjects: list[str] = Field(description="Vehicles and people involved, by visible appearance only")
    region: str = Field(description="Where in the frame, e.g. 'top centre', 'bottom right'")
    direction: str = Field(description="Direction of movement in the frame, or empty")
    certainty: Certainty


class VideoEntity(BaseModel):
    entity_type: EntityType
    name: str = Field(description="Short description; for people visible appearance only")
    description: str = Field(description="Visible details; for vehicles the colour of each visible part")
    identifiers: list[str] = Field(description="Registration plates or text only if clearly readable")
    first_seen: str = Field(description=MEDIA_TIME_HELP)
    last_seen: str = Field(description=MEDIA_TIME_HELP)
    region: str


class VideoExtraction(BaseModel):
    summary: str
    camera_view: str = Field(description="Camera position and what the scene is, in one or two sentences")
    overlay_text: str = Field(description="Fixed text burned into the picture other than the clock (camera "
                                          "name, channel, location label), exactly as shown; empty if none")
    clock_readings: list[ClockReading] = Field(description="The on-screen clock at the start, middle and end "
                                                           "of the clip, exactly as shown; empty if none")
    events: list[VideoEvent]
    entities: list[VideoEntity]


_MEDIA_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(\d{1,3}):(\d{1,2}(?:\.\d+)?)\s*$")


def parse_media_time(s: str | None) -> float | None:
    """'01:05' -> 65.0, '1:02:03' -> 3723.0, '75s' / '75' -> 75.0; None if unreadable."""
    if s is None:
        return None
    t = str(s).strip().lower()
    if not t:
        return None
    m = _MEDIA_TIME_RE.match(t)
    if m:
        h, mnt, sec = m.groups()
        return int(h or 0) * 3600 + int(mnt) * 60 + float(sec)
    t = t.removesuffix("s").strip()
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v >= 0 else None


def fmt_media_time(sec: float | None) -> str:
    if sec is None:
        return "?"
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


def media_location(kind: str, start: str, end: str) -> tuple[str, float | None]:
    """('audio', '00:31', '00:35') -> ('audio 00:31-00:35', 31.0). Times normalised to MM:SS."""
    a, b = parse_media_time(start), parse_media_time(end)
    loc = f"{kind} {fmt_media_time(a)}"
    if b is not None and a is not None and b > a:
        loc += f"-{fmt_media_time(b)}"
    return loc, a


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


# ---------------- neutral language (correlation, report, ask) ----------------
_DEV = "\u0900-\u097F"
_LOADED_EN = re.compile(r"\b(suspects?|thie(?:f|ves)|culprits?|offenders?|accused|criminals?|perpetrators?)\b", re.I)
_LOADED_HI = re.compile(rf"(?<![\w{_DEV}])(चोरों|चोर|संदिग्धों|संदिग्ध|अपराधियों|अपराधी|मुलजिम|आरोपी)(?![\w{_DEV}])")
_GUILT = re.compile(rf"\b(guilty|guilt|culpable|innocent|innocence)\b|(?<![\w{_DEV}])(दोषी|निर्दोष|गुनहगार)(?![\w{_DEV}])",
                    re.I)


def neutral_text(s: str) -> tuple[str, bool]:
    """Loaded labels for people (suspect, thief, culprit, चोर, संदिग्ध...) -> 'person' / 'व्यक्ति'.
    Returns (text, changed)."""
    new = _LOADED_EN.sub("person", s or "")
    new = re.sub(r"(संदिग्ध|आरोपी|अपराधी)\s+व्यक्ति", "व्यक्ति", new)  # "suspect person" -> "person"
    new = _LOADED_HI.sub("व्यक्ति", new)
    return new, new != (s or "")


def judges_guilt(s: str) -> bool:
    """True when the text states or denies guilt (guilty, innocent, दोषी...): the app never decides guilt."""
    return bool(_GUILT.search(s or ""))
