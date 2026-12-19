"""Document agent post-processing: marker stripping, certainty -> confidence, failed citations, evidence status."""
from types import SimpleNamespace

from agents import document
from agents.common import (
    CERTAINTY_CONFIDENCE,
    FAILED_CITATION_CONFIDENCE,
    DocEvidenceReference,
    DocumentExtraction,
    TextCitation,
    gap_eligible,
)
from agents.entity import check_relation_direction
from textsource import SourceText

SRC = SourceText(pages=[[
    "Name of witness: Amit Sharma",
    "was standing on my balcony. At around 9:10 PM I saw a man",
    "in a red jacket near the black motorcycle parked outside the store.",
    "Then he started the bike and rode it away.",
    "No usable fingerprints were found on the lock fragments.",
]])
FILE = SimpleNamespace(id="file1", case_id="case1", filename="w1.txt")


def cit(a, b, snip):
    return {"page": 1, "line_start": a, "line_end": b, "quoted_snippet": snip, "snippet_en": ""}


def ev(desc, certainty, c, polarity="affirmative", raw_time="around 9:10 PM"):
    return {"description": desc, "raw_time": raw_time, "date_text": "", "place": "", "participants": [],
            "polarity": polarity, "certainty": certainty, "citation": c}


def extraction(events, refs=()):
    return DocumentExtraction.model_validate({
        "document_type": "statement", "language": "English", "summary": "s", "events": events, "entities": [],
        "evidence_references": list(refs)})


def test_markers_stripped_and_multiline_quote_verified():
    ex = extraction([ev("Man seen near the motorcycle", "direct",
                        cit(2, 3, "At around 9:10 PM I saw a man\n[p1 L3] in a red jacket near the black motorcycle"))])
    [f] = document.to_findings("case1", FILE, ex, SRC)
    c = f.citations[0]
    assert "[p1" not in c.quoted_snippet
    assert c.quoted_snippet == "At around 9:10 PM I saw a man\nin a red jacket near the black motorcycle"
    assert c.verification_status == "verified" and f.verification_status == "verified"
    assert f.confidence == CERTAINTY_CONFIDENCE["direct"] == 0.95


def test_certainty_levels_map_to_fixed_confidence_and_kind():
    ex = extraction([
        ev("Rode the bike away", "direct", cit(4, 4, "Then he started the bike and rode it away."), raw_time=""),
        ev("Man rode away from the store", "paraphrase", cit(4, 4, "rode it away"), raw_time=""),
        ev("The man may have broken the lock", "inferred", cit(4, 4, "started the bike"), raw_time=""),
    ])
    fs = document.to_findings("case1", FILE, ex, SRC)
    assert [f.confidence for f in fs] == [0.95, 0.75, 0.5]
    assert [f.kind for f in fs] == ["observation", "observation", "inference"]


def test_failed_citation_lowers_confidence():
    ex = extraction([ev("Bike taken at 11 PM", "direct", cit(4, 4, "the bike was taken at 11 PM by two men"))])
    [f] = document.to_findings("case1", FILE, ex, SRC)
    assert f.verification_status == "failed"
    assert f.confidence == FAILED_CITATION_CONFIDENCE


def test_quote_at_wrong_lines_fails_and_says_where():
    ex = extraction([ev("No fingerprints", "direct", cit(1, 1, "No usable fingerprints were found"), "negative", "")])
    [f] = document.to_findings("case1", FILE, ex, SRC)
    assert f.verification_status == "failed" and "p1 L5" in f.citations[0].verification_note


def test_negative_events_kept_with_polarity():
    ex = extraction([ev("No usable fingerprints found", "direct",
                        cit(5, 5, "No usable fingerprints were found on the lock fragments."), "negative", "")])
    [f] = document.to_findings("case1", FILE, ex, SRC)
    assert f.extra["polarity"] == "negative" and f.verification_status == "verified"


def test_evidence_status_rule_only_existing_evidence_can_be_a_gap():
    def ref(status):
        return DocEvidenceReference.model_validate({"description": "camera", "evidence_kind": "cctv",
                                                    "status": status, "citation": cit(1, 1, "x")})
    assert gap_eligible(ref("exists")) is True
    assert gap_eligible(ref("does_not_exist")) is False
    assert gap_eligible(ref("unclear")) is False


def test_relation_direction_rules():
    assert check_relation_direction("phone", "phone_of", "person") == "keep"
    assert check_relation_direction("person", "phone_of", "phone") == "flip"
    assert check_relation_direction("vehicle", "owner_of", "person") == "flip"
    assert check_relation_direction("person", "owner_of", "vehicle") == "keep"
    assert check_relation_direction("person", "owner_of", "place") == "keep"  # shopkeeper owner_of shop
    assert check_relation_direction("vehicle", "located_at", "place") == "keep"
    assert check_relation_direction("place", "located_at", "vehicle") == "flip"
    assert check_relation_direction("person", "works_at", "organization") == "keep"
    assert check_relation_direction("vehicle", "phone_of", "object") == "reject"
    assert check_relation_direction("person", "related_to", "person") == "keep"  # no rule: unchanged
