"""Audio agent: calls, voice notes, recorded statements (Hindi, English or mixed).

One job: listen to one recording and return a timestamped transcript plus the events, entities and mentions
of other evidence in it, each citing a time range and a quote copied from the transcript.

Checks in code: every quote must appear in the agent's own transcript at the cited time; the audio itself is
not re-checked here (Phase 4 verification re-queries media only for contradictions and gaps), so a consistent
quote stays "unverified" and an inconsistent one is "failed" with confidence capped.
"""
from __future__ import annotations

import re

from pathlib import Path

from agents.common import (
    CERTAINTY_CONFIDENCE,
    FAILED_CITATION_CONFIDENCE,
    GUARDRAILS,
    AudioExtraction,
    MediaQuote,
    certainty_kind,
    fmt_media_time,
    make_finding,
    media_location,
    parse_media_time,
)
from agents.rules import ascii_digits, is_procedural, neutral_role, rule_certainty
from db import utcnow
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding
from snippets import check_in_text, normalize

AGENT = "audio"
PROMPT_VERSION = "audio-v2"
TIME_SLACK_SECONDS = 2.0

INSTRUCTIONS = """Listen to this audio evidence (for example a police helpline call) for an investigating
officer.
1. transcript: the whole recording in order, one segment per speaker turn, with start and end as MM:SS.
   Write exactly what is said in the original language and script (Hindi in Devanagari, English words in
   Latin script as spoken). Numbers and times are transcribed exactly as spoken: words stay words (e.g.
   "साढ़े आठ बजे", "पौने बारह", "twenty past six"), digits only where the speaker says digits. Never
   convert, correct or complete them. Put each number, time, date, phone number, registration number and
   amount of the segment in values, with the spoken form copied from the text and the normalised value in a
   separate field. Label speakers by role (e.g. Operator, Caller) or Speaker 1/2; a name only if the
   speaker says it.
2. events: one per distinct action, observation or time mentioned (parking, leaving, returning, finding
   something missing, calling). raw_time is the time exactly as spoken (e.g. "करीब आठ बजे"), and
   time_normalised the same time as HH:MM 24-hour; if a time is stated once for a sequence, repeat it for
   each event of that sequence. Negative statements ("nobody saw anything") are events with polarity
   "negative".
3. entities: every person, vehicle, phone number, place, object and organisation mentioned, with
   identifiers_spoken exactly as spoken and identifiers normalised. role is the part they play in the
   recording (caller, operator, complainant); never "suspect".
4. evidence_references: other evidence mentioned (cameras, footage, documents). status "exists" if said to
   exist or possibly exist, "does_not_exist" if said not to exist, otherwise "unclear".
Every event, entity and reference cites the time range where it is said and a quote copied exactly from your
transcript text for that range.
"""


def run(
    file: EvidenceFile, client: GeminiClient, *, force: bool = False, on_status: StatusCallback | None = None,
) -> AudioExtraction:
    return client.generate_structured(
        agent=AGENT, schema=AudioExtraction, prompt=f"{INSTRUCTIONS}\nAudio file name: {file.filename}",
        system_instruction=GUARDRAILS,
        files=[FileInput(path=Path(file.storage_path), mime_type=file.mime_type, display_name=file.filename,
                         sha256=file.sha256_hash)],
        mock_key=Path(file.filename).stem, on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
    )


_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def clean_hhmm(value: str | None) -> tuple[str, str | None]:
    """Model's normalised time -> 'HH:MM' (24-hour) or '' with a note when it is not a valid time."""
    v = ascii_digits((value or "").strip()).replace(".", ":")
    if not v:
        return "", None
    m = _HHMM.match(v)
    if not m:
        return "", f"model gave '{value}', not an HH:MM time"
    return f"{int(m.group(1)):02d}:{m.group(2)}", None


def spoken_in_text(spoken: str, text: str) -> bool:
    """Is the spoken form (words or digits) in the text? Normalised; digit strings ignore spacing."""
    if not spoken.strip():
        return False
    if normalize(spoken) in normalize(text):
        return True
    sp = ascii_digits(spoken)
    if not re.fullmatch(r"[\d\s+\-]+", sp):  # only digit strings get the spacing-insensitive match
        return False
    digits = re.sub(r"\D", "", sp)
    return len(digits) >= 3 and digits in re.sub(r"\D", "", ascii_digits(text))


def transcript_text(ex: AudioExtraction) -> str:
    return "\n".join(seg.text for seg in ex.transcript)


def check_quote(q: MediaQuote, ex: AudioExtraction) -> tuple[str, str]:
    """(status, note). 'unverified' = quote matches the transcript at the cited time (audio not re-checked)."""
    a, b = parse_media_time(q.start), parse_media_time(q.end)
    if a is None:
        return "failed", f"Unreadable time '{q.start}'"
    b = b if b is not None and b >= a else a
    near = [s for s in ex.transcript
            if (parse_media_time(s.start) or 0) <= b + TIME_SLACK_SECONDS
            and (parse_media_time(s.end) or parse_media_time(s.start) or 0) >= a - TIME_SLACK_SECONDS]
    res = check_in_text(q.quote, " ".join(s.text for s in near))
    if res.status == "verified":
        return "unverified", (f"Quote matches the transcript at {fmt_media_time(a)} [{res.method}]; "
                              "the audio itself has not been re-checked")
    for s in ex.transcript:
        if check_in_text(q.quote, s.text).status == "verified":
            return "failed", f"Quote is in the transcript at {s.start}, not at the cited time {q.start}"
    return "failed", "Quote is not in the transcript"


def _finding(case_id, file, ex, *, finding_type, text, certainty, q: MediaQuote, extra, raw_time=None) -> Finding:
    loc, offset = media_location("audio", q.start, q.end)
    f = make_finding(case_id=case_id, file=file, finding_type=finding_type, text=text,
                     kind=certainty_kind(certainty), confidence=CERTAINTY_CONFIDENCE[certainty], location=loc,
                     snippet=q.quote, produced_by=AGENT, extra={**extra, "media": "audio"}, raw_time=raw_time)
    f.media_offset_seconds = offset
    status, note = check_quote(q, ex)
    cit = f.citations[0]
    cit.verification_status, cit.verification_note, cit.verified_at = status, note, utcnow()
    f.verification_status = status
    if status == "failed":
        f.confidence = min(f.confidence, FAILED_CITATION_CONFIDENCE)
    return f


def to_findings(case_id: str, file: EvidenceFile, ex: AudioExtraction) -> list[Finding]:
    out: list[Finding] = []
    for seq, ev in enumerate(ex.events):
        certainty, reason = rule_certainty(ev.certainty, ev.citation.quote, raw_time=ev.raw_time,
                                           texts=(ev.description,))
        time_norm, time_note = clean_hhmm(ev.time_normalised)
        out.append(_finding(
            case_id, file, ex, finding_type="event", text=ev.description, certainty=certainty, q=ev.citation,
            raw_time=ev.raw_time or None,
            extra={"time_normalised": time_norm, **({"time_normalised_note": time_note} if time_note else {}),
                   "date_text": ev.date_text, "place": ev.place, "participants": ev.participants,
                   "polarity": ev.polarity, "certainty": certainty, "certainty_model": ev.certainty,
                   "certainty_rule": reason, "procedural": is_procedural(ev.description, ev.citation.quote),
                   "seq": seq},
        ))
    for seq, en in enumerate(ex.entities):
        # The quote holds the spoken form; normalised identifiers (digits) are not expected in it.
        certainty, reason = rule_certainty(en.certainty, en.citation.quote, texts=tuple(en.identifiers_spoken))
        if certainty == "direct":
            missing = [x for x in en.identifiers_spoken if not spoken_in_text(x, en.citation.quote)]
            if missing:
                certainty, reason = "paraphrase", f"identifier '{missing[0]}' is not in the quoted text"
        role, changed = neutral_role(en.role)
        extra = {"entity_type": en.entity_type, "name": en.name, "name_en": en.name_en, "role": role,
                 "identifiers": en.identifiers, "identifiers_spoken": en.identifiers_spoken,
                 "appearance_only": False, "certainty": certainty,
                 "certainty_model": en.certainty, "certainty_rule": reason, "description": en.description,
                 "seq": seq}
        if changed:
            extra["role_model"] = en.role
        out.append(_finding(
            case_id, file, ex, finding_type="entity", certainty=certainty, q=en.citation, extra=extra,
            text=f"{en.entity_type.capitalize()}: {en.name_en or en.name}"
                 + (f" ({en.description})" if en.description else ""),
        ))
    return out


def checked_dump(ex: AudioExtraction) -> dict:
    """Saved as <file>.audio.json: model output with each evidence reference's quote checked (Phase 4 gaps)."""
    data = ex.model_dump(mode="json")
    for seg, model_seg in zip(data["transcript"], ex.transcript):
        for val, model_val in zip(seg["values"], model_seg.values):
            val["in_text"] = spoken_in_text(model_val.spoken, model_seg.text)
    for ref, model_ref in zip(data["evidence_references"], ex.evidence_references):
        status, note = check_quote(model_ref.citation, ex)
        ref["citation_check"] = {"status": status, "note": note}
    return data
