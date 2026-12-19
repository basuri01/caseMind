"""Spoken English/Hindi time parsing and the cross-file timeline (code only, no API)."""
from datetime import date

import pytest

from agents import timeline
from models import Case, EvidenceFile, Finding, FindingCitation
from timeparse import APPROX_TOLERANCE_MINUTES, fmt_minutes, parse_date, parse_time


def hm(pt):
    return [fmt_minutes(m) for m in pt.start]


# ---------------- parse_time ----------------
@pytest.mark.parametrize("raw,expected,basis,approx", [
    ("around 9:10 PM", ["21:10"], "explicit", True),
    ("at about 10:15 PM", ["22:15"], "explicit", True),
    ("9.10 p.m.", ["21:10"], "explicit", False),
    ("21:10 hrs", ["21:10"], "24h", False),
    ("09:40", ["09:40"], "24h", False),
    ("रात 9:30 बजे", ["21:30"], "context_word", False),
    ("सवा दस बजे", ["10:15", "22:15"], "unknown", False),
    ("लगभग नौ बजे", ["09:00", "21:00"], "unknown", True),
    ("रात सवा दस बजे", ["22:15"], "context_word", False),
    ("साढ़े आठ बजे शाम", ["20:30"], "context_word", False),
    ("पौने बारह बजे", ["11:45", "23:45"], "unknown", False),
    ("सुबह 6 बजे", ["06:00"], "context_word", False),
    ("शाम सात बजे", ["19:00"], "context_word", False),
    ("रात 12:30", ["00:30"], "context_word", False),
    ("करीब ढाई बजे दोपहर", ["14:30"], "context_word", True),
    ("half past nine at night", ["21:30"], "context_word", False),
    ("twenty past six", ["06:20", "18:20"], "unknown", False),
    ("10 to 9", ["08:50", "20:50"], "unknown", False),
    ("९:३० बजे", ["09:30", "21:30"], "unknown", False),
    ("nine pm", ["21:00"], "explicit", False),
])
def test_parse_time(raw, expected, basis, approx):
    pt = parse_time(raw)
    assert pt is not None, raw
    assert hm(pt) == expected
    assert pt.basis == basis
    assert pt.approximate is approx
    assert pt.tolerance_minutes == (APPROX_TOLERANCE_MINUTES if approx else 0)


def test_context_word_marks_meridiem_inferred_but_written_pm_does_not():
    assert parse_time("रात 9:30 बजे").meridiem_inferred is True
    assert parse_time("रात 9:30 बजे").context == "रात"
    assert parse_time("around 9:10 PM").meridiem_inferred is False
    assert parse_time("21:10").meridiem_inferred is False


def test_ranges_share_am_pm():
    pt = parse_time("9:40 to 10:30 pm")
    assert hm(pt) == ["21:40"] and [fmt_minutes(m) for m in pt.end] == ["22:30"]
    pt = parse_time("09:40 to 10:30")
    assert hm(pt) == ["09:40"] and [fmt_minutes(m) for m in pt.end] == ["10:30"] and pt.basis == "24h"


@pytest.mark.parametrize("raw", ["", None, "Sector 18", "112 helpline", "evening", "Flat 7B"])
def test_no_time(raw):
    assert parse_time(raw) is None


# ---------------- parse_date ----------------
@pytest.mark.parametrize("raw,expected", [
    ("10/12/2026", date(2026, 12, 10)),
    ("10-12-26", date(2026, 12, 10)),
    ("दिनांक 10/12", date(2026, 12, 10)),
    ("10 दिसंबर", date(2026, 12, 10)),
    ("10 December 2026", date(2026, 12, 10)),
    ("2026-12-11", date(2026, 12, 11)),
    ("31/02/2026", None),
    ("", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw, default_year=2026) == expected


# ---------------- timeline ----------------
CASE = Case(id="c1", title="t", incident_date=date(2026, 12, 10), timezone="Asia/Kolkata")


def _file(fid, name, ftype="document", offset=0):
    return EvidenceFile(id=fid, case_id="c1", filename=name, type=ftype, clock_offset_seconds=offset)


def _event(eid, file_id, raw, *, basis="wall_clock", date_text=None, procedural=False, loc="p1 L1", seq=0):
    f = Finding(id=eid, case_id="c1", finding_type="event", text=f"event {eid}", kind="observation",
                confidence=0.95, raw_time=raw, time_basis=basis, verification_status="verified",
                officer_decision="pending", time_approximate=False,
                extra={"date_text": date_text, "procedural": procedural, "seq": seq})
    f.citations = [FindingCitation(file_id=file_id, location=loc, quoted_snippet=raw or "")]
    return f


def _files(*fs):
    return {f.id: f for f in fs}


def test_hindi_word_time_takes_pm_from_surrounding_events_and_is_marked_inferred():
    files = _files(_file("doc", "fir.pdf"), _file("aud", "call.mp3", "audio"))
    evs = [_event("a", "doc", "at about 9:00 PM"), _event("b", "doc", "at about 10:20 PM"),
           _event("c", "aud", "सवा दस बजे", loc="audio 00:20-00:24")]
    infos = timeline.apply(CASE, files, evs)
    c = infos["c"]
    assert c.local == "2026-12-10 22:15:00"
    assert c.basis == "surrounding_events" and c.meridiem_inferred and "the case" in c.reason
    assert c.date_source == "incident_date"
    assert infos["a"].approximate and infos["a"].tolerance_minutes == 15 and not infos["a"].meridiem_inferred
    # stored as UTC (IST = UTC+5:30)
    assert evs[2].event_time.isoformat() == "2026-12-10T16:45:00+00:00"
    assert "AM/PM inferred" in timeline.display_time(c)


def test_ambiguous_time_without_context_goes_to_untimed_with_candidates():
    files = _files(_file("aud", "call.mp3", "audio"))
    infos = timeline.apply(CASE, files, [_event("x", "aud", "सवा दस बजे")])
    assert infos["x"].local is None
    assert infos["x"].candidates == ["10:15", "22:15"]
    assert "AM/PM" in infos["x"].untimed_reason


def test_margin_tie_stays_untimed():
    # The only other timed event is at 12:00: 06:20 is 340 min away, 18:20 is 380 min away. The difference
    # (40 min) is below MARGIN_MINUTES, so AM/PM is not decided.
    files = _files(_file("d", "a.txt"), _file("e", "b.txt"))
    evs = [_event("p", "d", "12:00 hrs"), _event("q", "e", "twenty past six")]
    infos = timeline.apply(CASE, files, evs)
    assert infos["q"].local is None and infos["q"].candidates == ["06:20", "18:20"]


def test_clock_offset_is_applied_and_sorting_is_across_files():
    files = _files(_file("v", "cctv.mp4", "video", offset=-120), _file("w", "w.txt"))
    evs = [_event("v1", "v", "10-12-2026 21:42:05", basis="on_screen_clock", loc="video 00:03-00:04"),
           _event("w1", "w", "रात 9:41 बजे")]
    timeline.apply(CASE, files, evs)
    view = timeline.build_view(CASE, files, evs)
    assert [e["finding_id"] for e in view["events"]] == ["v1", "w1"]  # 21:40:05 (offset) before 21:41
    assert view["events"][0]["local_time"] == "2026-12-10 21:40:05"
    assert "clock offset -120s applied" in view["events"][0]["display_time"]


def test_stated_date_wins_over_incident_date_and_ranges_are_kept():
    files = _files(_file("i", "inspection.txt"))
    infos = timeline.apply(CASE, files, [_event("r", "i", "09:40 to 10:30", date_text="11/12/2026")])
    assert infos["r"].local == "2026-12-11 09:40:00" and infos["r"].local_end == "2026-12-11 10:30:00"
    assert infos["r"].date_source == "stated"


def test_untimed_and_procedural_events():
    files = _files(_file("d", "a.txt"))
    evs = [_event("t", "d", "9:00 PM"), _event("u", "d", None, seq=2),
           _event("p", "d", "9:05 PM", procedural=True, seq=3)]
    timeline.apply(CASE, files, evs)
    view = timeline.build_view(CASE, files, evs)
    assert [e["finding_id"] for e in view["events"]] == ["t"]
    assert [e["finding_id"] for e in view["untimed"]] == ["u"]
    assert view["untimed"][0]["untimed_reason"] == "no time stated"
    assert view["hidden_procedural"] == 1
    shown = timeline.build_view(CASE, files, evs, include_procedural=True)
    assert [e["finding_id"] for e in shown["events"]] == ["t", "p"] and shown["hidden_procedural"] == 0


def test_interval_uses_tolerance():
    files = _files(_file("d", "a.txt"))
    infos = timeline.apply(CASE, files, [_event("a", "d", "around 9:10 PM")])
    lo, hi = timeline.interval(infos["a"])
    assert (lo.strftime("%H:%M"), hi.strftime("%H:%M")) == ("20:55", "21:25")
