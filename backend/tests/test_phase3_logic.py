"""Non-AI logic added with Phase 3 and the pre-Phase-3 fixes."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents import audio, video
from agents.common import (AudioExtraction, AudioSegment, ClockReading, DocEvidenceReference, DocumentExtraction,
                           EntityGroup, EntityResolution, MediaQuote, TextCitation, VideoExtraction,
                           media_location, parse_media_time)
from agents.document import checked_dump
from agents.entity import (Candidate, group_candidates, normalize_name, police_station_key,
                           possessive_owner_links)
from agents.rules import NEUTRAL_ROLE, neutral_role
from textsource import extract

SAMPLE = Path(__file__).resolve().parents[2] / "sample_case"


# ---------------- media times ----------------
@pytest.mark.parametrize("raw,sec", [("00:05", 5.0), ("01:05", 65.0), ("1:02:03", 3723.0), ("75s", 75.0),
                                     ("12", 12.0), ("00:03.5", 3.5), ("", None), ("soon", None), (None, None)])
def test_parse_media_time(raw, sec):
    assert parse_media_time(raw) == sec


def test_media_location_normalises_times():
    assert media_location("audio", "0:31", "00:35") == ("audio 00:31-00:35", 31.0)
    assert media_location("video", "00:05", "00:05") == ("video 00:05", 5.0)
    assert media_location("video", "?", "00:05") == ("video ?", None)


# ---------------- audio quotes vs the agent's own transcript ----------------
def _audio(*segs):
    return AudioExtraction(language="hi", summary="", events=[], entities=[], evidence_references=[],
                           transcript=[AudioSegment(start=a, end=b, speaker="S", language="hi", text=t, text_en="",
                                                    values=[])
                                       for a, b, t in segs])


AUD = _audio(("00:00", "00:03", "112 emergency, बताइए क्या समस्या है?"),
             ("00:17", "00:24", "लगभग नौ बजे, Sharma General Store के बाहर। मैं सवा दस बजे वापस आया तो bike नहीं थी।"),
             ("00:33", "00:36", "98756 43210।"))


def test_audio_quote_in_transcript_at_cited_time_is_unverified_not_failed():
    status, note = audio.check_quote(MediaQuote(start="00:20", end="00:24", quote="मैं सवा दस बजे वापस आया"), AUD)
    assert status == "unverified" and "00:20" in note and "not been re-checked" in note


def test_audio_quote_at_wrong_time_or_missing_fails():
    status, note = audio.check_quote(MediaQuote(start="00:01", end="00:02", quote="98756 43210"), AUD)
    assert status == "failed" and "00:33" in note
    status, note = audio.check_quote(MediaQuote(start="00:33", end="00:36", quote="98765 43210"), AUD)
    assert status == "failed" and "not in the transcript" in note


# ---------------- audio-v2: spoken vs normalised numbers and times ----------------
@pytest.mark.parametrize("raw,out,noted", [
    ("22:15", "22:15", False), ("9:00", "09:00", False), ("२२:१५", "22:15", False), ("21.30", "21:30", False),
    ("", "", False), ("10:15 PM", "", True), ("25:00", "", True), ("सवा दस", "", True),
])
def test_clean_hhmm(raw, out, noted):
    value, note = audio.clean_hhmm(raw)
    assert value == out and (note is not None) == noted


def test_spoken_in_text_words_and_digit_spacing():
    seg = "लगभग नौ बजे, Sharma General Store के बाहर। मैं सवा दस बजे वापस आया। नंबर 98756 43210।"
    assert audio.spoken_in_text("सवा दस बजे", seg)
    assert audio.spoken_in_text("9875643210", seg)       # digit string: spacing ignored
    assert not audio.spoken_in_text("10:15 बजे", seg)    # converted form is not what was said
    assert not audio.spoken_in_text("9876543210", seg)
    assert not audio.spoken_in_text("", seg)


def _aud_ex(entity_spoken, quote):
    from agents.common import AudioEntity, AudioEvent
    seg = AudioSegment(start="00:17", end="00:24", speaker="Caller", language="hi", text_en="",
                       text="मैं सवा दस बजे वापस आया। नंबर नौ आठ सात पाँच छह", values=[])
    ev = AudioEvent(description="Caller came back", raw_time="सवा दस बजे", time_normalised="22:15", date_text="",
                    place="", participants=[], polarity="affirmative", certainty="direct",
                    citation=MediaQuote(start="00:17", end="00:24", quote="मैं सवा दस बजे वापस आया"))
    en = AudioEntity(entity_type="phone", name="x", name_en="x", description="", role="caller",
                     identifiers_spoken=[entity_spoken], identifiers=["98756"], certainty="direct",
                     citation=MediaQuote(start="00:17", end="00:24", quote=quote))
    return AudioExtraction(language="hi", summary="", transcript=[seg], events=[ev], entities=[en],
                           evidence_references=[])


def test_audio_v2_findings_keep_spoken_time_and_normalised_value():
    ex = _aud_ex("नौ आठ सात पाँच छह", "नंबर नौ आठ सात पाँच छह")
    ev, en = audio.to_findings("c1", SimpleNamespace(id="f1"), ex)
    assert ev.raw_time == "सवा दस बजे" and ev.extra["time_normalised"] == "22:15"
    assert ev.extra["certainty"] == "direct"           # spoken time is in the quote
    # spoken identifier is in the quote -> stays direct although the digits are not
    assert en.extra["certainty"] == "direct"
    assert en.extra["identifiers"] == ["98756"] and en.extra["identifiers_spoken"] == ["नौ आठ सात पाँच छह"]


def test_audio_v2_entity_downgraded_when_spoken_identifier_not_in_quote():
    ex = _aud_ex("नौ आठ सात पाँच छह", "नंबर")
    _, en = audio.to_findings("c1", SimpleNamespace(id="f1"), ex)
    assert en.extra["certainty"] == "paraphrase" and "not in the quoted text" in en.extra["certainty_rule"]


def test_audio_checked_dump_marks_values_found_in_segment_text():
    from agents.common import SpokenValue
    ex = _aud_ex("x", "x")
    ex.transcript[0].values = [SpokenValue(spoken="सवा दस बजे", kind="time", normalised="22:15"),
                               SpokenValue(spoken="10:15", kind="time", normalised="22:15")]
    vals = audio.checked_dump(ex)["transcript"][0]["values"]
    assert [v["in_text"] for v in vals] == [True, False]


# ---------------- video on-screen clock ----------------
@pytest.mark.parametrize("text,dt", [
    ("10-12-2026 21:42:05", datetime(2026, 12, 10, 21, 42, 5)),
    ("CAM 02  10/12/2026 21:42:05", datetime(2026, 12, 10, 21, 42, 5)),
    ("2026-12-10 21:42:05", datetime(2026, 12, 10, 21, 42, 5)),
    ("10-12-26 09:42 PM", datetime(2026, 12, 10, 21, 42, 0)),
    ("no clock", None), ("32-13-2026 21:42:05", None),
])
def test_parse_clock_text(text, dt):
    assert video.parse_clock_text(text) == dt


def _video(readings, events=()):
    return VideoExtraction(summary="", camera_view="", overlay_text="", entities=[], events=list(events),
                           clock_readings=[ClockReading(at=a, text=t) for a, t in readings])


def test_clock_start_uses_median_so_one_misread_does_not_move_it():
    ex = _video([("00:00", "10-12-2026 21:42:02"), ("00:07", "10-12-2026 21:42:09"),
                 ("00:15", "10-12-2026 21:52:17")])  # last one misread by 10 minutes
    assert video.clock_start(ex) == datetime(2026, 12, 10, 21, 42, 2)


def test_clock_check_flags_inconsistent_reading():
    origin = datetime(2026, 12, 10, 21, 42, 2)
    ok = video.clock_check("10-12-2026 21:42:05", "00:03", origin)
    bad = video.clock_check("10-12-2026 21:24:05", "00:03", origin)
    assert ok["consistent"] is True and ok["diff_seconds"] == 0
    assert bad["consistent"] is False and bad["expected"] == "10-12-2026 21:42:05"
    assert video.clock_check("", "00:03", origin) is None


# ---------------- police stations, Hindi names ----------------
@pytest.mark.parametrize("name,key", [
    ("Police Station Sector 20, Noida, Gautam Buddh Nagar", "sector 20"), ("PS Sector 20, Noida", "sector 20"),
    ("थाना सेक्टर 20, नोएडा", "sector 20"), ("Sector 20 थाने", "sector 20"), ("थाना सेक्टर २०", "sector 20"),
    ("Sector 20 police station", "sector 20"), ("P.S. Sector 39", "sector 39"),
    ("Sharma General Store", None), ("Sector 20, Noida", None), ("Mobile Crime Team", None),
])
def test_police_station_key(name, key):
    assert police_station_key(name) == key


def test_normalize_name_keeps_hindi_vowel_signs():
    assert normalize_name("राहुल वर्मा") == "राहुल वर्मा"
    assert normalize_name("Rahul  Verma.") == "rahul verma"


def cand(cid, etype, name, *, file_id="F1", ids=(), role="", appearance=False, visual=False):
    f = SimpleNamespace(id=f"f{cid}", extra={"role": role}, citations=[SimpleNamespace(file_id=file_id)])
    return Candidate(cid=cid, finding=f, entity_type=etype, name=name, name_en=name, identifiers=list(ids),
                     appearance_only=appearance, filename="x", location="", snippet="", visual=visual)


def test_police_station_merges_across_type_and_language():
    cs = [cand("C1", "place", "Police Station Sector 20, Noida"), cand("C2", "organization", "थाना सेक्टर 20, नोएडा"),
          cand("C3", "organization", "Mobile Crime Team")]
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, None)}
    assert groups == {frozenset({"C1", "C2"}), frozenset({"C3"})}


# ---------------- "my <vehicle>" -> owner_of ----------------
FIR_TEXT = ("I, Rahul Verma, state that on 10/12/2026 at about 9:00 PM I parked my black\n"
            "   Hero Splendor motorcycle, registration UP16 AB 4521, outside Sharma General")


def _ents(cands):
    return {c.cid: SimpleNamespace(id=f"E{c.cid}") for c in cands}


def test_owner_rule_links_complainant_to_plated_vehicle():
    cs = [cand("C1", "person", "Rahul Verma", role="complainant"),
          cand("C2", "vehicle", "Hero Splendor", ids=["UP16 AB 4521"]), cand("C3", "person", "SI Pooja Rawat",
                                                                           role="investigating officer")]
    links = possessive_owner_links("case", cs, _ents(cs), [], {"F1": FIR_TEXT})
    assert [(l.entity_id, l.relation, l.target_entity_id) for l in links] == [("EC1", "owner_of", "EC2")]


def test_owner_rule_works_on_hindi_transcript():
    cs = [cand("C1", "person", "राहुल वर्मा", role="caller"), cand("C2", "vehicle", "UP16 AB 4521", ids=["UP16 AB 4521"])]
    links = possessive_owner_links("case", cs, _ents(cs), [], {"F1": "मेरी bike चोरी हो गई है। नंबर है UP16 AB 4521।"})
    assert len(links) == 1


@pytest.mark.parametrize("text,cands", [
    ("I saw a black motorcycle UP16 AB 4521.", [("person", "Amit", "witness", ()), ("vehicle", "bike", "", ("UP16 AB 4521",))]),
    (FIR_TEXT, [("person", "Rahul", "complainant", ()), ("vehicle", "black motorcycle", "", ())]),       # no plate
    (FIR_TEXT, [("person", "Rahul", "complainant", ()), ("person", "Ravi", "informant", ()),
                ("vehicle", "bike", "", ("UP16 AB 4521",))]),                                           # two owners
    (FIR_TEXT, [("person", "Rahul", "complainant", ()), ("vehicle", "a", "", ("UP16 AB 4521",)),
                ("vehicle", "b", "", ("UP14 CD 1234",))]),                                              # two plates
])
def test_owner_rule_does_nothing_when_ambiguous(text, cands):
    cs = [cand(f"C{i}", t, n, role=r, ids=ids) for i, (t, n, r, ids) in enumerate(cands, start=1)]
    assert possessive_owner_links("case", cs, _ents(cs), [], {"F1": text}) == []


def test_owner_rule_does_not_duplicate_model_relation():
    cs = [cand("C1", "person", "Rahul Verma", role="complainant"), cand("C2", "vehicle", "bike", ids=["UP16 AB 4521"])]
    existing = [SimpleNamespace(entity_id="EC1", target_entity_id="EC2", relation="owner_of")]
    assert possessive_owner_links("case", cs, _ents(cs), existing, {"F1": FIR_TEXT}) == []


# ---------------- neutral roles ----------------
@pytest.mark.parametrize("role,out,changed", [("suspect", NEUTRAL_ROLE, True), ("Accused person", NEUTRAL_ROLE, True),
                                               ("संदिग्ध", NEUTRAL_ROLE, True), ("witness", "witness", False),
                                               ("", "", False), (None, "", False)])
def test_neutral_role(role, out, changed):
    assert neutral_role(role) == (out, changed)


# ---------------- evidence references checked like findings ----------------
def _ref(ls, le, quote):
    return DocEvidenceReference(description="petrol pump camera", evidence_kind="cctv", status="exists",
                                citation=TextCitation(page=1, line_start=ls, line_end=le, quoted_snippet=quote,
                                                      snippet_en=""))


def test_evidence_reference_range_is_corrected():
    src = extract(SAMPLE / "witness_1_statement_en.txt", "text/plain")
    quote = "The petrol pump camera at the corner of Market Road faces the road, so it may have recorded him going past."
    ex = DocumentExtraction(document_type="", language="", summary="", events=[], entities=[],
                            evidence_references=[_ref(21, 21, quote), _ref(21, 22, "[p1 L21] " + quote),
                                                 _ref(3, 3, "a camera that is not in this statement")])
    refs = checked_dump(ex, src)["evidence_references"]
    assert (refs[0]["citation"]["line_start"], refs[0]["citation"]["line_end"]) == (21, 22)
    assert refs[0]["citation_check"]["corrected"] is True and refs[0]["citation_check"]["model_location"] == "p1 L21"
    assert refs[1]["citation_check"] == {**refs[1]["citation_check"], "status": "verified", "corrected": False}
    assert refs[1]["citation"]["quoted_snippet"] == quote  # [pX Ly] marker stripped
    assert refs[2]["citation_check"]["status"] == "failed"


# ---------------- anything seen in footage is never merged by the model ----------------
def test_model_cannot_merge_cctv_person_with_witness_description():
    cs = [cand("C1", "person", "man in dark jacket and helmet", appearance=True),
          cand("C2", "person", "rider in dark jacket and black helmet", appearance=True, visual=True)]
    res = EntityResolution(groups=[EntityGroup(canonical_name="man in dark jacket", entity_type="person",
                                               member_ids=["C1", "C2"], aliases=[], description="",
                                               certainty="inferred")], relations=[])
    groups = {frozenset(c.cid for c in m) for m, _ in group_candidates(cs, res)}
    assert groups == {frozenset({"C1"}), frozenset({"C2"})}


def test_fuzzy_match_never_accepts_a_changed_number():
    from snippets import check_in_text
    assert check_in_text("Mobile: +91 98765 43210", "Mobile: +91 98756 43210").status == "failed"
    assert check_in_text("Mobile +91 98756 43210", "Mobile: +91 98756 43210.").status == "verified"
    assert check_in_text("रात ९:३० बजे दुकान बंद की", "मैंने अपनी दुकान रात 9:30 बजे बंद की").status == "failed"  # words differ
