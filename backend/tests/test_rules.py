from types import SimpleNamespace

import pytest

from agents import document
from agents.common import DocumentExtraction
from agents.rules import clean_name, is_procedural, rule_certainty, split_labelled, time_in_snippet
from textsource import SourceText


@pytest.mark.parametrize("raw,snippet,expected", [
    ("22:35", "Case registered and investigation entrusted to SI Pooja Rawat", "paraphrase"),
    ("22:35", "Date and time of FIR: 10/12/2026, 22:35", "direct"),
    ("around 9:10 PM", "At around 9:10 PM I saw a man", "direct"),
    ("around 9:10 PM", "Then he started the bike", "paraphrase"),
    ("9.10 pm", "At around 9:10 PM I saw a man", "direct"),
    ("रात 9:30 बजे", "मैंने अपनी दुकान रात 9:30 बजे बंद की।", "direct"),
    ("रात ९:३० बजे", "मैंने अपनी दुकान रात 9:30 बजे बंद की।", "direct"),  # Devanagari digits
    ("09:40 to 10:30", "The lock fragments show fresh tool marks", "paraphrase"),
    ("09:40 to 10:30", "Date and time of inspection: 11/12/2026, 09:40 to 10:30", "direct"),
    ("साढ़े नौ बजे", "मैंने दुकान साढ़े नौ बजे बंद की", "direct"),  # time without digits must appear as text
    ("साढ़े नौ बजे", "मैंने दुकान बंद की", "paraphrase"),
    ("9:30", "closed at 19:30", "paraphrase"),  # 9:30 must not match inside 19:30
    ("", "anything", "direct"),
])
def test_time_rule(raw, snippet, expected):
    assert rule_certainty("direct", snippet, raw_time=raw)[0] == expected


@pytest.mark.parametrize("text,snippet,expected", [
    ("Rahul parked UP16 AB 4521", "Registration No.: UP16 AB 4521", "direct"),
    ("Rahul parked UP16 AB 4521", "I parked my black motorcycle", "paraphrase"),
    ("Called from +91 98765 43210", "Mobile: 98765-43210", "direct"),
    ("Called from +91 98765 43210", "I called the police helpline", "paraphrase"),
    ("Bike worth Rs. 62,000 stolen", "Approximate value: Rs. 62,000", "direct"),
    ("Bike worth Rs. 62,000 stolen", "Motorcycle, Hero Splendor Plus", "paraphrase"),
])
def test_key_value_rule(text, snippet, expected):
    assert rule_certainty("direct", snippet, texts=(text,))[0] == expected


def test_rule_never_upgrades_and_gives_reason():
    assert rule_certainty("inferred", "no time here", raw_time="9:10 PM") == ("inferred", None)
    assert rule_certainty("paraphrase", "At 9:10 PM", raw_time="9:10 PM") == ("paraphrase", None)
    c, reason = rule_certainty("direct", "no time here", raw_time="9:10 PM")
    assert c == "paraphrase" and "9:10 PM" in reason


def test_time_in_snippet_tolerates_dot_separator():
    assert time_in_snippet("about 10.15 pm", "When I returned at about 10:15 PM")


@pytest.mark.parametrize("texts,expected", [
    (("Amit Sharma read his statement", "I have read this statement"), True),
    (("Witness signed the statement", ""), True),
    (("", "Signature of complainant: Rahul Verma"), False),  # a signature line alone is not an event phrase
    (("Statement recorded by SI Pooja Rawat", ""), True),
    (("Witness read the statement", "मैंने यह बयान पढ़ लिया है और यह सही है।"), True),
    (("", "हस्ताक्षर: रमेश कुमार शर्मा"), True),
    (("The man was alone", "He was alone."), False),
    (("Rahul Verma called the police helpline", ""), False),
])
def test_procedural(texts, expected):
    assert is_procedural(*texts) is expected


def test_clean_labelled_names():
    name, fields = clean_name("District: Gautam Buddh Nagar          Police Station: Sector 20, Noida")
    assert name == "Police Station Sector 20, Noida, Gautam Buddh Nagar"
    assert fields == {"District": "Gautam Buddh Nagar", "Police Station": "Sector 20, Noida"}
    assert clean_name("2. Place of occurrence: Outside Sharma General Store, Market Road")[0] == \
        "Outside Sharma General Store, Market Road"
    assert clean_name("Location: Outside Sharma General Store")[0] == "Outside Sharma General Store"
    assert clean_name("थाना: सेक्टर 20, नोएडा")[0] == "थाना सेक्टर 20, नोएडा"
    # Unlabelled names are left alone (apart from whitespace)
    assert clean_name("Sharma General Store,  Market Road") == ("Sharma General Store, Market Road", {})
    assert clean_name("SI Pooja Rawat") == ("SI Pooja Rawat", {})
    assert split_labelled("Rahul said: I parked it") == {}  # text before the first label -> not a label list


SRC = SourceText(pages=[[
    "FIR No.: 0412/2026   Date and time of FIR: 10/12/2026, 22:35",
    "Case registered and investigation entrusted to SI Pooja Rawat.",
    "I have read this statement and it is correct.",
    "District: Gautam Buddh Nagar          Police Station: Sector 20, Noida",
]])
FILE = SimpleNamespace(id="f1", case_id="c1", filename="fir.txt")


def _cit(line, snip):
    return {"page": 1, "line_start": line, "line_end": line, "quoted_snippet": snip, "snippet_en": ""}


def test_to_findings_applies_rules():
    ex = DocumentExtraction.model_validate({
        "document_type": "FIR", "language": "English", "summary": "s",
        "events": [
            {"description": "Case registered", "raw_time": "22:35", "date_text": "", "place": "", "participants": [],
             "polarity": "affirmative", "certainty": "direct",
             "citation": _cit(2, "Case registered and investigation entrusted to SI Pooja Rawat.")},
            {"description": "Witness read his statement", "raw_time": "", "date_text": "", "place": "",
             "participants": [], "polarity": "affirmative", "certainty": "direct",
             "citation": _cit(3, "I have read this statement and it is correct.")},
            {"description": "FIR registered", "raw_time": "22:35", "date_text": "", "place": "", "participants": [],
             "polarity": "affirmative", "certainty": "direct", "citation": _cit(2, "registered at 22:35 sharp")},
        ],
        "entities": [{"entity_type": "place", "name": "District: Gautam Buddh Nagar          Police Station: Sector 20, Noida",
                      "name_en": "District: Gautam Buddh Nagar          Police Station: Sector 20, Noida",
                      "description": "", "role": "", "identifiers": [], "appearance_only": False,
                      "certainty": "direct", "citation": _cit(4, "Police Station: Sector 20, Noida")}],
        "evidence_references": []})
    registered, read, wrong = document.to_findings("c1", FILE, ex, SRC)[:3]
    ent = document.to_findings("c1", FILE, ex, SRC)[3]
    assert registered.extra["certainty"] == "paraphrase" and registered.confidence == 0.75
    assert registered.extra["certainty_model"] == "direct" and "22:35" in registered.extra["certainty_rule"]
    assert read.extra["procedural"] is True and registered.extra["procedural"] is False
    # Failed citation still wins over the rule: 0.25
    assert wrong.verification_status == "failed" and wrong.confidence == 0.25
    assert ent.extra["name_en"] == "Police Station Sector 20, Noida, Gautam Buddh Nagar"
    assert ent.extra["name_fields"]["District"] == "Gautam Buddh Nagar"
    assert ent.extra["raw_name"].startswith("District:")
