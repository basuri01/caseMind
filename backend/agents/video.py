"""Video agent: CCTV and other footage. Never identifies people; never calls anyone a suspect.

One job: watch one clip and return the case-relevant events (vehicles and what people do with them) with
MM:SS positions and the on-screen clock as shown, plus the vehicles, people (appearance only) and objects
involved.

Checks in code: every person is appearance-only; each event's clock text is compared with the clock the
clip's own readings predict for that position (a misread clock shows up as inconsistent). Footage is not
re-checked here, so findings stay "unverified" (Phase 4 re-queries media for contradictions and gaps).
"""
from __future__ import annotations

import re
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from agents.common import (
    CERTAINTY_CONFIDENCE,
    GUARDRAILS,
    VideoExtraction,
    certainty_kind,
    make_finding,
    media_location,
    parse_media_time,
)
from db import utcnow
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding

AGENT = "video"
PROMPT_VERSION = "video-v2"
CLOCK_TOLERANCE_SECONDS = 2.0
UNVERIFIED_NOTE = "Footage not re-checked in code; verify by watching the cited time"

INSTRUCTIONS = """Watch this video evidence (for example a CCTV clip) for an investigating officer.
Focus on vehicles and on what people do with vehicles or other relevant objects:
- events: vehicles appearing, parked, moving, stopping or leaving (with direction in the frame), and people
  approaching, touching, starting, pushing, riding or getting on/off a vehicle. One event per distinct action.
  Do NOT create events or entities for pedestrians who only walk past or stand around; describe the general
  scene (crowd, stalls, lighting) once in camera_view instead.
- Describe actions neutrally. Never call anyone a suspect, thief or offender, never say anyone is stealing,
  and never say which vehicle is a particular vehicle from the case; just describe what is visible.
- People only by visible appearance and clothing (for example "rider in dark jacket and black helmet");
  never guess who they are.
- Vehicles: type and the colour of each visible part (body, fuel tank, side or front panels, wheels). If
  parts have different colours say so (for example "dark motorcycle with a white front panel"); never assume
  a colour you cannot see. Give a registration plate only if it is clearly readable.
- Positions: start and end of each event as MM:SS from the start of the video.
- On-screen clock: if the video shows a date/time overlay, copy it exactly as shown, character for character,
  as clock_text at the start of each event, and give clock_readings at the start, middle and end of the clip.
- Other on-screen text: copy any fixed overlay (camera name, channel number, location label) exactly as shown
  into overlay_text.
Only report what is visible. If something is unclear, say so and use certainty "inferred".
"""


def run(
    file: EvidenceFile, client: GeminiClient, *, force: bool = False, on_status: StatusCallback | None = None,
) -> VideoExtraction:
    return client.generate_structured(
        agent=AGENT, schema=VideoExtraction, prompt=f"{INSTRUCTIONS}\nVideo file name: {file.filename}",
        system_instruction=GUARDRAILS,
        files=[FileInput(path=Path(file.storage_path), mime_type=file.mime_type, display_name=file.filename,
                         sha256=file.sha256_hash, fps=client.cfg.gemini_video_fps or None,
                         media_resolution=client.cfg.gemini_video_resolution or None)],
        mock_key=Path(file.filename).stem, on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
    )


# ---------------- on-screen clock ----------------
_CLOCK_RE = re.compile(r"(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?")


def parse_clock_text(text: str | None) -> datetime | None:
    """'10-12-2026 21:42:05' (DD-MM-YYYY, the Indian DVR default) or '2026-12-10 21:42:05' -> naive datetime."""
    m = _CLOCK_RE.search(text or "")
    if not m:
        return None
    a, b, c, hh, mm, ss, ampm = m.groups()
    if len(a) == 4:
        year, month, day = int(a), int(b), int(c)
    else:
        day, month, year = int(a), int(b), int(c)
        year += 2000 if year < 100 else 0
    hour = int(hh)
    if ampm:
        hour = hour % 12 + (12 if ampm.lower() == "pm" else 0)
    try:
        return datetime(year, month, day, hour, int(mm), int(ss or 0))
    except ValueError:
        return None


def clock_start(ex: VideoExtraction) -> datetime | None:
    """Clock time at 00:00 of the clip, from the clock readings (median, so one misread does not move it)."""
    epoch = datetime(2000, 1, 1)  # naive arithmetic only; no time-zone conversion
    starts = []
    for r in ex.clock_readings:
        dt, at = parse_clock_text(r.text), parse_media_time(r.at)
        if dt is not None and at is not None:
            starts.append((dt - epoch).total_seconds() - at)
    return epoch + timedelta(seconds=statistics.median(starts)) if starts else None


def clock_check(clock_text: str, start: str, origin: datetime | None) -> dict | None:
    shown, at = parse_clock_text(clock_text), parse_media_time(start)
    if shown is None or at is None or origin is None:
        return None
    expected = origin + timedelta(seconds=at)
    diff = (shown - expected).total_seconds()
    return {"expected": expected.strftime("%d-%m-%Y %H:%M:%S"), "diff_seconds": round(diff, 1),
            "consistent": abs(diff) <= CLOCK_TOLERANCE_SECONDS}


# ---------------- findings ----------------
def to_findings(case_id: str, file: EvidenceFile, ex: VideoExtraction) -> list[Finding]:
    origin = clock_start(ex)
    out: list[Finding] = []

    def unverified(f: Finding) -> Finding:
        cit = f.citations[0]
        cit.verification_status, cit.verification_note, cit.verified_at = "unverified", UNVERIFIED_NOTE, utcnow()
        f.verification_status = "unverified"
        return f

    for seq, ev in enumerate(ex.events):
        loc, offset = media_location("video", ev.start, ev.end)
        f = make_finding(
            case_id=case_id, file=file, finding_type="event", text=ev.description,
            kind=certainty_kind(ev.certainty), confidence=CERTAINTY_CONFIDENCE[ev.certainty], location=loc,
            snippet=ev.clock_text, produced_by=AGENT, raw_time=ev.clock_text or None,
            extra={"subjects": ev.subjects, "region": ev.region, "direction": ev.direction, "media": "video",
                   "certainty": ev.certainty, "polarity": "affirmative", "seq": seq,
                   "clock_check": clock_check(ev.clock_text, ev.start, origin)},
        )
        f.time_basis = "on_screen_clock" if ev.clock_text else "media_offset"
        f.media_offset_seconds = offset
        out.append(unverified(f))
    for seq, en in enumerate(ex.entities):
        loc, offset = media_location("video", en.first_seen, en.last_seen)
        f = make_finding(
            case_id=case_id, file=file, finding_type="entity",
            text=f"{en.entity_type.capitalize()}: {en.name}" + (f" ({en.description})" if en.description else ""),
            kind="observation", confidence=CERTAINTY_CONFIDENCE["direct"], location=loc, snippet="",
            produced_by=AGENT,
            # Guardrail enforced in code: any person seen in footage is appearance-only.
            extra={"entity_type": en.entity_type, "name": en.name, "name_en": en.name, "role": "",
                   "identifiers": en.identifiers, "appearance_only": en.entity_type == "person",
                   "description": en.description, "region": en.region, "media": "video", "seq": seq},
        )
        f.media_offset_seconds = offset
        out.append(unverified(f))
    return out


def checked_dump(ex: VideoExtraction) -> dict:
    data = ex.model_dump(mode="json")
    origin = clock_start(ex)
    data["clock_start"] = origin.strftime("%d-%m-%Y %H:%M:%S") if origin else None
    return data
