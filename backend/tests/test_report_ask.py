"""Report and Ask agents: code checks (no API) and the endpoints in mock mode."""
from datetime import date

import pytest

from agents import ask, report
from agents.ask import AskDraft, SourceQuote
from agents.common import judges_guilt, neutral_text
from agents.report import ModelClaim, ReportDraft
from models import Case, EvidenceFile, Finding, FindingCitation
from textsource import SourceText

CASE = Case(id="c1", title="Test case", incident_date=date(2026, 12, 10), timezone="Asia/Kolkata")


def _file(fid, name, ftype="document"):
    return EvidenceFile(id=fid, case_id="c1", filename=name, type=ftype, clock_offset_seconds=0,
                        sha256_hash=fid * 8, storage_path="x", mime_type="text/plain")


def _finding(fid, ftype, text, *, file_id="d1", loc="p1 L2", snippet="", decision="pending", kind="observation",
             status="verified", raw=None, time=None):
    f = Finding(id=fid, case_id="c1", finding_type=ftype, text=text, kind=kind, confidence=0.9, raw_time=raw,
                time_basis="wall_clock" if raw else None, verification_status=status, officer_decision=decision,
                time_approximate=False, extra={"time": time} if time else {})
    f.citations = [FindingCitation(id=f"c-{fid}", file_id=file_id, location=loc, quoted_snippet=snippet,
                                   verification_status=status)]
    return f


def cit(f, c):
    return {"finding_id": f.id, "location": c.location, "file_id": c.file_id, "status": c.verification_status}


def quote(file, loc, q, status, note):
    return {"finding_id": None, "location": loc, "file_id": file.id, "status": status}


T930 = {"local": "2026-12-10 21:30:00", "meridiem_inferred": True, "date_source": "incident_date"}


def _report_input():
    files = [_file("d1", "w.txt"), _file("v1", "cam.mp4", "video")]
    fs = [_finding("e1", "event", "Shop closed", raw="रात 9:30 बजे", time=T930, snippet="रात 9:30 बजे बंद"),
          _finding("e2", "event", "Bike seen", file_id="v1", loc="video 00:03-00:04", status="unverified"),
          _finding("l1", "link", "Possibly same bike", kind="inference", status="unverified", file_id="v1",
                   loc="video 00:03-00:04"),
          _finding("x1", "event", "Rejected event", decision="rejected"),
          _finding("a1", "event", "Approved event", decision="approved", raw="10:00 PM")]
    return report.build_input(CASE, files, fs)


def test_report_input_leaves_out_rejected_and_orders_derived_first():
    inp = _report_input()
    assert inp.excluded_rejected == 1
    assert [f.id for f in inp.findings.values()][0] == "l1"
    assert "x1" not in {f.id for f in inp.findings.values()}
    prompt = report.build_prompt(inp)
    assert "Rejected event" not in prompt and "pending officer review" in prompt


def test_report_claims_cited_labelled_and_checked():
    inp = _report_input()
    ids = {f.id: k for k, f in inp.findings.items()}
    draft = ReportDraft(
        summary=[ModelClaim(text="The suspect was seen at 9:30 PM.", finding_ids=[ids["e1"]]),
                 ModelClaim(text="No source.", finding_ids=[]),
                 ModelClaim(text="Uses an unknown id.", finding_ids=["F99"]),
                 ModelClaim(text="The rider is guilty.", finding_ids=[ids["e2"]])],
        timeline=[ModelClaim(text="21:45: bike seen.", finding_ids=[ids["e2"]]),
                  ModelClaim(text="10:00 PM: approved.", finding_ids=[ids["a1"]])],
        contradictions=[], gaps=[],
        possible_links=[ModelClaim(text="Possibly the same bike.", finding_ids=[ids["l1"], "F77"])],
        follow_ups=[])
    sections, dropped = report.to_report(inp, draft, cit)
    by = {s["key"]: s["claims"] for s in sections}
    assert [s["key"] for s in sections] == ["summary", "timeline", "contradictions", "gaps", "possible_links",
                                            "follow_ups"]
    s1 = by["summary"][0]
    assert s1["text"] == "The person was seen at 9:30 PM." and "loaded wording" in s1["checks"][0]
    assert s1["citations"] == [{"finding_id": "e1", "location": "p1 L2", "file_id": "d1", "status": "verified"}]
    assert s1["labels"] == ["pending officer review"] and len(by["summary"]) == 1
    assert sorted(d["reason"][:10] for d in dropped) == ["no valid f", "no valid f", "states or "]
    t1, t2 = by["timeline"]
    assert t1["checks"] == ["time not found in the cited findings: 21:45"]
    assert t1["labels"] == ["pending officer review", "unverified"]
    assert t2["labels"] == [] and t2["checks"] == []  # approved, verified, time matches the raw time
    ln = by["possible_links"][0]
    assert ln["inference"] and "inference" in ln["labels"] and "unknown finding ids ignored: F77" in ln["checks"]


def test_markdown_has_disclaimer_labels_and_numbered_sources():
    content = {
        "case_title": "T", "incident_date": "2026-12-10", "timezone": "Asia/Kolkata", "created_at": "2026-12-20",
        "model": "mock", "disclaimer": report.DISCLAIMER, "excluded_rejected": 1, "pending_review_count": 2,
        "files": [{"filename": "w.txt", "type": "document", "sha256": "ab" * 32}], "dropped_count": 1,
        "sections": [{"key": "summary", "title": "Summary", "claims": [
            {"text": "A claim.", "labels": ["pending officer review"], "citations": [
                {"file_id": "d1", "filename": "w.txt", "location": "p1 L2", "quoted_snippet": "रात 9:30",
                 "verification_status": "verified"}]},
            {"text": "Same source.", "labels": [], "citations": [
                {"file_id": "d1", "filename": "w.txt", "location": "p1 L2", "quoted_snippet": "रात 9:30",
                 "verification_status": "verified"}]}]},
            {"key": "gaps", "title": "Gaps", "claims": []}]}
    md = report.render_markdown(content)
    assert md.count(report.DISCLAIMER) == 2
    assert "- A claim. _(pending officer review)_ [1]" in md and "- Same source. [1]" in md
    assert '1. w.txt, p1 L2 "रात 9:30" (verified)' in md and "_Nothing to report._" in md
    assert "1 draft claim(s) were removed" in md


@pytest.mark.parametrize("text,new", [
    ("The thief ran.", "The person ran."), ("Two suspects", "Two person"), ("चोर भाग गया", "व्यक्ति भाग गया"),
    ("बाइक चोरी हुई", "बाइक चोरी हुई"), ("संदिग्ध व्यक्ति दिखा", "व्यक्ति दिखा"), ("Possibly the rider", "Possibly the rider"),
])
def test_neutral_text(text, new):
    assert neutral_text(text)[0] == new


def test_judges_guilt():
    assert judges_guilt("He is guilty") and judges_guilt("वह निर्दोष है") and not judges_guilt("Possibly the same")


# ---------------- ask ----------------
def _ask_input(tmp_path):
    src = SourceText(pages=[["Statement", "The bike number is UP16 AB 4521.", "", "रात 9:30 बजे दुकान बंद की।"]])
    d = _file("d1", "w.txt")
    f = _finding("e1", "event", "Shop closed", snippet="रात 9:30 बजे")
    audio = {"transcript": [{"start": "00:10", "end": "00:15", "speaker": "Caller", "language": "Hindi",
                             "text": "नंबर है UP16 AB 4521।", "text_en": "", "values": []}],
             "language": "Hindi", "summary": "", "events": [], "entities": [], "evidence_references": []}
    a = _file("a1", "call.mp3", "audio")
    return ask.AskInput(findings={"F1": f}, documents={"D1": (d, src)}, audio={"A1": (a, audio)},
                        files={"d1": d, "a1": a})


def test_ask_quotes_are_checked_against_the_source(tmp_path):
    inp = _ask_input(tmp_path)
    draft = AskDraft(answerable="yes", answer="The number is UP16 AB 4521.", finding_ids=["F1", "F9"], quotes=[
        SourceQuote(source_id="D1", location="p1 L2", quote="The bike number is UP16 AB 4521."),
        SourceQuote(source_id="D1", location="p1 L4", quote="रात 9:30 बजे दुकान बंद की।"),
        SourceQuote(source_id="A1", location="00:10-00:15", quote="नंबर है UP16 AB 4521।"),
        SourceQuote(source_id="D1", location="p1 L1", quote="UP16 AB 4522"),  # wrong number -> removed
        SourceQuote(source_id="Z9", location="p1 L1", quote="x"),  # unknown source -> removed
    ])
    out = ask.to_answer(inp, "What is the number?", draft, cit, quote)
    locs = [(c["location"], c["status"]) for c in out["citations"]]
    assert locs == [("p1 L2", "verified"), ("p1 L4", "verified"), ("audio 00:10-00:15", "unverified")]
    assert out["cited"] and any("2 quote(s)" in w for w in out["warnings"])
    assert any("F9" in w for w in out["warnings"])


def test_ask_uncited_answer_is_flagged_and_unanswerable_is_not(tmp_path):
    inp = _ask_input(tmp_path)
    out = ask.to_answer(inp, "Q?", AskDraft(answerable="yes", answer="It was red.", finding_ids=[], quotes=[]),
                        cit, quote)
    assert not out["cited"] and ask.UNCITED_WARNING in out["warnings"]
    out = ask.to_answer(inp, "Q?", AskDraft(answerable="no", answer="The evidence does not say.", finding_ids=[],
                                            quotes=[]), cit, quote)
    assert out["warnings"] == [] and out["answerable"] == "no"


def test_ask_never_judges_guilt_and_replies_in_question_language(tmp_path):
    inp = _ask_input(tmp_path)
    d = AskDraft(answerable="yes", answer="वह दोषी है।", finding_ids=["F1"], quotes=[])
    out = ask.to_answer(inp, "क्या वह दोषी है?", d, cit, quote)
    assert out["answer"] == ask.GUILT_REPLY["hi"]
    d = AskDraft(answerable="yes", answer="He is guilty.", finding_ids=["F1"], quotes=[])
    assert ask.to_answer(inp, "Is he guilty?", d, cit, quote)["answer"] == ask.GUILT_REPLY["en"]


def _conflict_input():
    w1, w2 = _file("w1", "w1.txt"), _file("w2", "w2.txt")
    e1 = _finding("e1", "event", "Rode away at 9:10", file_id="w1", loc="p1 L14-15")
    e2 = _finding("e2", "event", "Still parked at 9:30", file_id="w2", loc="p1 L11-12")
    e3 = _finding("e3", "event", "Owner reported it", file_id="w1", loc="p1 L2")
    con = _finding("x1", "contradiction", "9:10 departure vs 9:30 parked", file_id="w1", loc="p1 L14-15")
    con.citations.append(FindingCitation(id="c-x1b", file_id="w2", location="p1 L11-12", quoted_snippet="",
                                         verification_status="verified"))
    con.extra = {"source_finding_ids": ["e1", "e2"]}
    return ask.AskInput(findings={"F1": con, "F2": e1, "F3": e2, "F4": e3}, documents={}, audio={},
                        files={"w1": w1, "w2": w2})


def _answer(inp, ids):
    return ask.to_answer(inp, "When was it last seen parked?",
                         AskDraft(answerable="yes", answer="At 9:30.", finding_ids=ids, quotes=[]), cit, quote)


def test_ask_conflict_one_side_only_is_flagged_and_completed():
    inp = _conflict_input()
    out = _answer(inp, ["F3"])  # only the shopkeeper's side
    assert out["conflicts"] == [{"finding_id": "x1", "text": "9:10 departure vs 9:30 parked",
                                 "both_sides_cited": False}]
    assert any(w.startswith("The evidence conflicts on this point") for w in out["warnings"])
    assert "x1" in out["finding_ids"]
    assert {(c["file_id"], c["location"]) for c in out["citations"]} == {("w2", "p1 L11-12"), ("w1", "p1 L14-15")}


def test_ask_conflict_both_sides_cited_is_not_flagged():
    inp = _conflict_input()
    for ids in (["F2", "F3"], ["F1"]):
        out = _answer(inp, ids)
        assert out["conflicts"][0]["both_sides_cited"] is True
        assert not any("conflicts" in w for w in out["warnings"])
    out = _answer(inp, ["F4"])  # unrelated finding: no conflict reported
    assert out["conflicts"] == [] and out["finding_ids"] == ["e3"] and out["uncited"] is False


def test_mock_key_normalises_question():
    assert ask.mock_key("  When was it?  ") == ask.mock_key("when   was it?")
    assert ask.is_hindi("मोटरसाइकिल का नंबर?") and not ask.is_hindi("number?")


# ---------------- endpoints (mock mode) ----------------
@pytest.fixture(scope="module")
def seeded(client):
    from scripts.seed import seed_sample

    return seed_sample(client, new=True)["case"]["id"]


def test_report_endpoints(client, seeded):
    r = client.get(f"/cases/{seeded}/report")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_available"
    r = client.post(f"/cases/{seeded}/report")
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["dropped_count"] == 1 and rep["model"] == "mock" and len(rep["sections"]) == 6
    claims = [c for s in rep["sections"] for c in s["claims"]]
    assert claims and all(c["citations"] and c["finding_ids"] for c in claims)
    assert client.get(f"/cases/{seeded}/report").json()["id"] == rep["id"]
    md = client.get(f"/cases/{seeded}/report/markdown")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"] and "# Case report:" in md.text
    acts = [a for a in client.get(f"/cases/{seeded}/audit").json() if a["action"] == "export"]
    assert acts and acts[0]["details"]["format"] == "markdown"


def test_rejected_finding_is_left_out_of_the_report(client, seeded):
    link = client.get(f"/cases/{seeded}/findings", params={"finding_type": "link"}).json()[0]
    client.post(f"/cases/{seeded}/findings/{link['id']}/decision", json={"decision": "rejected"})
    rep = client.post(f"/cases/{seeded}/report").json()
    assert rep["excluded_rejected"] == 1
    assert all(link["id"] not in c["finding_ids"] for s in rep["sections"] for c in s["claims"])
    client.post(f"/cases/{seeded}/findings/{link['id']}/decision", json={"decision": "pending"})


def test_ask_endpoints(client, seeded):
    r = client.post(f"/cases/{seeded}/ask", json={"question": "मोटरसाइकिल का नंबर क्या है?"})
    a = r.json()
    assert r.status_code == 200 and a["answerable"] == "yes" and a["cited"] and "UP16 AB 4521" in a["answer"]
    assert {c["verification_status"] for c in a["citations"]} <= {"verified", "unverified"}
    r = client.post(f"/cases/{seeded}/ask", json={"question": "What colour was the thief's shoes?"})
    a = r.json()
    assert a["answerable"] == "no" and "thief" not in a["answer"]
    hist = client.get(f"/cases/{seeded}/ask").json()
    assert [h["question"] for h in hist][-2:] == ["मोटरसाइकिल का नंबर क्या है?", "What colour was the thief's shoes?"]
    assert client.post(f"/cases/{seeded}/ask", json={"question": ""}).status_code == 422


def test_report_and_ask_need_an_analysed_case(client):
    cid = client.post("/cases", json={"title": "Empty"}).json()["id"]
    for r in (client.post(f"/cases/{cid}/report"), client.post(f"/cases/{cid}/ask", json={"question": "Q?"})):
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready"


def test_answers_and_reports_stored_before_0_7_still_load():
    from schemas import AskOut, ClaimCitation

    old_cit = {"finding_id": "f1", "citation_id": "c1", "file_id": "d1", "filename": "w.txt", "file_type": "document",
               "location": "p1 L2", "locator": {"kind": "text", "page": 1, "line_start": 2, "line_end": 2},
               "quoted_snippet": "x", "verification_status": "verified", "verification_note": None}
    quote_cit = {**old_cit, "finding_id": None, "citation_id": None}
    c = ClaimCitation.model_validate(old_cit)
    assert c.id == "c1" and c.claim is None
    q = ClaimCitation.model_validate(quote_cit)
    assert len(q.id) == 32 and q.id == ClaimCitation.model_validate(quote_cit).id  # stable
    old = {"id": "a1", "case_id": "c", "created_at": "2026-12-20T00:00:00Z", "question": "q", "answer": "a",
           "answerable": "yes", "cited": True, "warnings": [], "citations": [old_cit, quote_cit], "model": "m"}
    a = AskOut.model_validate(old)
    assert a.finding_ids == ["f1"] and a.uncited is False and a.conflicts == []
    a = AskOut.model_validate({**old, "cited": False, "citations": []})
    assert a.uncited is True and a.finding_ids == []


def test_internal_ids_are_removed_from_texts():
    from agents.correlation import strip_ids

    assert strip_ids("In E7, Amit Sharma states X. In E9, Ramesh states Y (E9).") == \
           "Amit Sharma states X. Ramesh states Y."
    assert strip_ids("According to E3, the bike left.") == "The bike left."
    assert strip_ids("In F6, Amit says X. Conversely, in F7, Ramesh says Y.") == \
           "Amit says X. Conversely, Ramesh says Y."
    assert strip_ids("Conversely, , witness") == "Conversely, witness"  # text stored before the fix
    assert strip_ids("Sector E7 market") == "Sector E7 market"  # not an id reference
    assert ask.strip_refs("It left at 21:10 [D3 p1 L12-15]. It was parked at 21:30 [D4 p1 L11-13] (F12, F13).") == \
           "It left at 21:10. It was parked at 21:30."
    assert ask.strip_refs("सवा दस बजे [A1 00:31-00:35]।") == "सवा दस बजे।"


def test_ask_citations_are_deduplicated_by_place_and_quote():
    inp = _conflict_input()
    out = _answer(inp, ["F1", "F2", "F3"])  # the contradiction shares both places with its events
    places = [(c["file_id"], c["location"]) for c in out["citations"]]
    assert sorted(places) == [("w1", "p1 L14-15"), ("w2", "p1 L11-12")]


def test_markdown_download_is_utf8_with_devanagari_and_disclaimer(client, seeded):
    client.post(f"/cases/{seeded}/report")
    r = client.get(f"/cases/{seeded}/report/markdown", headers={"Origin": "http://localhost:3000"})
    assert r.headers["content-type"] == "text/markdown; charset=utf-8"
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8")  # strict: fails on any invalid byte
    assert "रात" in text  # Devanagari quotes survive byte for byte
    assert text.count("Investigative assistance only. Findings require officer verification.") == 2
