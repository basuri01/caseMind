"""Timeline: one sorted timeline across all files. Code only, no API; recomputed whenever asked.

For every event finding:
- on-screen clock (video): the clock text as read, e.g. '10-12-2026 21:42:05'.
- wall clock (documents, audio): timeparse.parse_time on raw_time; the date from the event's date_text, else
  the case's incident date. AM/PM: written (explicit), 24-hour clock, a context word in the same phrase
  (रात, night, evening -> inferred), else the surrounding events: the candidate nearest the other timed
  events of the same file and date (else of the whole case on that date) is chosen if it is clearly nearer
  (MARGIN_MINUTES), and marked inferred with the reason. Otherwise the event goes to the untimed list.
- the file's clock offset (seconds to add to the file's own times to get true time) is applied on top.
- approximate times ("around", "लगभग") keep their tolerance.
Procedural events (reading/signing a statement) are hidden unless include_procedural.
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.video import parse_clock_text
from models import Case, EvidenceFile, Finding
from timeparse import fmt_minutes, parse_date, parse_time

MARGIN_MINUTES = 60


@dataclass
class TimeInfo:
    local: str | None = None  # 'YYYY-MM-DD HH:MM' in the case timezone, clock offset applied
    local_end: str | None = None
    approximate: bool = False
    tolerance_minutes: int = 0
    basis: str | None = None  # explicit | 24h | context_word | surrounding_events | on_screen_clock
    meridiem_inferred: bool = False
    date_source: str | None = None  # stated | incident_date | on_screen_clock
    offset_seconds: int = 0
    reason: str | None = None  # why AM/PM was inferred
    untimed_reason: str | None = None
    candidates: list[str] | None = None  # when AM/PM could not be decided


@dataclass
class _Pending:
    finding: Finding
    day: date
    start: list[int]
    end: list[int] | None
    approximate: bool
    tolerance: int


def _minutes_distance(a: int, b: int) -> int:
    d = abs(a - b) % 1440
    return min(d, 1440 - d)


def _local(day: date, minutes: int) -> datetime:
    return datetime(day.year, day.month, day.day) + timedelta(minutes=minutes)


def resolve(case: Case, files: dict[str, EvidenceFile], events: list[Finding]) -> dict[str, TimeInfo]:
    """finding id -> TimeInfo (local times are naive, in the case timezone, before the clock offset)."""
    out: dict[str, TimeInfo] = {}
    raw_local: dict[str, tuple[datetime, datetime | None]] = {}
    pending: list[_Pending] = []
    decided_points: list[tuple[str, date, int]] = []  # (file_id, day, minutes) for AM/PM decisions

    for f in events:
        file_id = f.citations[0].file_id if f.citations else None
        raw = (f.raw_time or "").strip()
        if not raw:
            out[f.id] = TimeInfo(untimed_reason="no time stated")
            continue
        if f.time_basis == "on_screen_clock":
            dt = parse_clock_text(raw)
            if dt is None:
                out[f.id] = TimeInfo(untimed_reason=f"on-screen clock '{raw}' could not be read")
                continue
            out[f.id] = TimeInfo(basis="on_screen_clock", date_source="on_screen_clock")
            raw_local[f.id] = (dt, None)
            decided_points.append((file_id, dt.date(), dt.hour * 60 + dt.minute))
            continue
        pt = parse_time(raw)
        if pt is None:
            out[f.id] = TimeInfo(untimed_reason=f"no clock time in '{raw}'")
            continue
        date_text = (f.extra or {}).get("date_text") or ""
        default_year = case.incident_date.year if case.incident_date else None
        day = parse_date(date_text, default_year=default_year)
        date_source = "stated"
        if day is None:
            day, date_source = case.incident_date, "incident_date"
        if day is None:
            out[f.id] = TimeInfo(untimed_reason="no date stated and the case has no incident date")
            continue
        info = TimeInfo(approximate=pt.approximate, tolerance_minutes=pt.tolerance_minutes, date_source=date_source)
        out[f.id] = info
        if pt.decided:
            info.basis = pt.basis
            info.meridiem_inferred = pt.meridiem_inferred
            if pt.meridiem_inferred:
                info.reason = f"AM/PM from the word '{pt.context}'"
            start = _local(day, pt.start[0])
            end = _local(day, pt.end[0]) if pt.end else None
            raw_local[f.id] = (start, end)
            decided_points.append((file_id, day, pt.start[0]))
        else:
            pending.append(_Pending(f, day, pt.start, pt.end, pt.approximate, pt.tolerance_minutes))

    for p in pending:
        f = p.finding
        file_id = f.citations[0].file_id if f.citations else None
        info = out[f.id]
        choice = None
        for scope, pts in (("this file", [m for fid, d, m in decided_points if fid == file_id and d == p.day]),
                           ("the case", [m for _, d, m in decided_points if d == p.day])):
            if not pts:
                continue
            med = int(statistics.median(pts))
            dists = [_minutes_distance(c, med) for c in p.start]
            best = min(range(len(p.start)), key=lambda i: dists[i])
            others = [d for i, d in enumerate(dists) if i != best]
            if all(o - dists[best] >= MARGIN_MINUTES for o in others):
                choice = (best, scope, med, len(pts))
            break  # only the nearest scope with timed events is used
        if choice is None:
            info.untimed_reason = "AM/PM not stated and the other timed events do not decide it"
            info.candidates = [fmt_minutes(c) for c in p.start]
            continue
        i, scope, med, n = choice
        info.basis, info.meridiem_inferred = "surrounding_events", True
        info.reason = (f"AM/PM not stated; {fmt_minutes(p.start[i])} is nearest to the {n} other timed "
                       f"event(s) of {scope} on {p.day.isoformat()} (median {fmt_minutes(med)})")
        start = _local(p.day, p.start[i])
        end = _local(p.day, p.end[i]) if p.end else None
        raw_local[f.id] = (start, end)

    for f in events:
        if f.id not in raw_local:
            continue
        start, end = raw_local[f.id]
        if end is not None and end < start:
            end += timedelta(days=1)
        file = files.get(f.citations[0].file_id) if f.citations else None
        offset = int(file.clock_offset_seconds or 0) if file else 0
        info = out[f.id]
        info.offset_seconds = offset
        info.local = (start + timedelta(seconds=offset)).strftime("%Y-%m-%d %H:%M:%S")
        info.local_end = (end + timedelta(seconds=offset)).strftime("%Y-%m-%d %H:%M:%S") if end else None
    return out


def to_utc(local: str, tz: str) -> datetime:
    return datetime.strptime(local, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)


def apply(case: Case, files: dict[str, EvidenceFile], events: list[Finding]) -> dict[str, TimeInfo]:
    """Resolve and store on the findings: event_time (UTC), time_approximate, extra['time']."""
    infos = resolve(case, files, events)
    for f in events:
        info = infos[f.id]
        f.event_time = to_utc(info.local, case.timezone) if info.local else None
        f.time_approximate = info.approximate
        f.extra = {**(f.extra or {}), "time": asdict(info)}
    return infos


def display_time(info: TimeInfo | dict) -> str:
    """'~21:10 (±15 min, AM/PM inferred)' style label for the UI and the correlation prompt."""
    i = info if isinstance(info, dict) else asdict(info)
    if not i.get("local"):
        return "untimed"
    t = i["local"][11:16] if i["local"].endswith(":00") else i["local"][11:19]
    s = ("~" if i.get("approximate") else "") + f"{i['local'][:10]} {t}"
    if i.get("local_end"):
        s += f" to {i['local_end'][11:16]}"
    notes = []
    if i.get("approximate"):
        notes.append(f"±{i.get('tolerance_minutes', 0)} min")
    if i.get("meridiem_inferred"):
        notes.append("AM/PM inferred")
    if i.get("date_source") == "incident_date":
        notes.append("date = incident date")
    if i.get("offset_seconds"):
        notes.append(f"clock offset {i['offset_seconds']:+d}s applied")
    return s + (f" ({', '.join(notes)})" if notes else "")


def interval(info: TimeInfo | dict) -> tuple[datetime, datetime] | None:
    """Local [start - tolerance, end + tolerance] for overlap checks."""
    i = info if isinstance(info, dict) else asdict(info)
    if not i.get("local"):
        return None
    tol = timedelta(minutes=i.get("tolerance_minutes") or 0)
    start = datetime.strptime(i["local"], "%Y-%m-%d %H:%M:%S")
    end = datetime.strptime(i["local_end"], "%Y-%m-%d %H:%M:%S") if i.get("local_end") else start
    return start - tol, end + tol


def build_view(case: Case, files: dict[str, EvidenceFile], events: list[Finding], *,
               include_procedural: bool = False) -> dict:
    """Sorted timeline + untimed list. Uses extra['time'] (call apply() first)."""
    timed, untimed, hidden = [], [], 0
    for f in events:
        if (f.extra or {}).get("procedural") and not include_procedural:
            hidden += 1
            continue
        c = f.citations[0] if f.citations else None
        file = files.get(c.file_id) if c else None
        t = (f.extra or {}).get("time") or {}
        item = {
            "finding_id": f.id, "event_time": f.event_time, "local_time": t.get("local"),
            "local_end": t.get("local_end"), "display_time": display_time(t), "approximate": f.time_approximate,
            "tolerance_minutes": t.get("tolerance_minutes", 0), "time_basis": t.get("basis"),
            "meridiem_inferred": t.get("meridiem_inferred", False), "time_reason": t.get("reason"),
            "untimed_reason": t.get("untimed_reason"), "candidates": t.get("candidates"),
            "raw_time": f.raw_time, "text": f.text, "polarity": (f.extra or {}).get("polarity", "affirmative"),
            "procedural": bool((f.extra or {}).get("procedural")), "kind": f.kind, "confidence": f.confidence,
            "verification_status": f.verification_status, "officer_decision": f.officer_decision,
            "file_id": c.file_id if c else None, "filename": file.filename if file else None,
            "file_type": file.type if file else None, "location": c.location if c else None,
            "quoted_snippet": c.quoted_snippet if c else None, "seq": (f.extra or {}).get("seq", 0),
        }
        (timed if t.get("local") else untimed).append(item)
    timed.sort(key=lambda x: (x["local_time"], x["filename"] or "", x["location"] or ""))
    untimed.sort(key=lambda x: (x["filename"] or "", x["seq"], x["location"] or ""))
    for x in (*timed, *untimed):
        x.pop("seq")
    return {"case_id": case.id, "timezone": case.timezone, "incident_date": case.incident_date,
            "events": timed, "untimed": untimed, "hidden_procedural": hidden}
