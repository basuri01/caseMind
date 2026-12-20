"""Correlation + verification code checks (no API): ids, copied citations, gaps, links, re-checks."""
from datetime import date
from types import SimpleNamespace

from agents import correlation as corr
from agents import timeline, verification
from agents.correlation import Contradiction, CorrelationOutput, Gap, PossibleLink, ReferenceCheck
from agents.verification import ClaimCheck, MediaVerification
from models import Case, Entity, EvidenceFile, Finding, FindingCitation

CASE = Case(id="c1", title="t", incident_date=date(2026, 12, 10), timezone="Asia/Kolkata")


def _file(fid, name, ftype, path="x"):
    return EvidenceFile(id=fid, case_id="c1", filename=name, type=ftype, clock_offset_seconds=0,
                        storage_path=path, mime_type="text/plain", sha256_hash=fid * 8)


def _event(eid, file_id, raw, loc, snippet, conf=0.95):
    f = Finding(id=eid, case_id="c1", finding_type="event", text=f"event {eid}", kind="observation",
                confidence=conf, raw_time=raw, time_basis="wall_clock", verification_status="verified",
                officer_decision="pending", time_approximate=False, extra={})
    f.citations = [FindingCitation(file_id=file_id, location=loc, quoted_snippet=snippet)]
    return f


def _mention(mid, file_id, entity_id, loc):
    f = Finding(id=mid, case_id="c1", finding_type="entity", text=f"mention {mid}", kind="observation",
                confidence=0.95, extra={"entity_id": entity_id})
    f.citations = [FindingCitation(file_id=file_id, location=loc, quoted_snippet=f"quote {mid}")]
    return f


FILES = [_file("w1", "witness_1.txt", "document"), _file("w2", "witness_2.txt", "document"),
         _file("cam", "camera.mp4", "video"), _file("pic", "photo.jpg", "image"), _file("aud", "call.mp3", "audio")]


def _ref(desc, kind, status="exists", check="verified", loc="p1 L9", snippet="the camera"):
    return {"description": desc, "kind": kind, "status": status, "location": loc, "snippet": snippet,
            "check_status": check}


def build():
    evs = [_event("e1", "w1", "around 9:10 PM", "p1 L14", "rode it away"),
           _event("e2", "w2", "रात 9:30 बजे", "p1 L11", "मोटरसाइकिल खड़ी थी", conf=0.75),
           _event("e3", "w2", "around 9:15 PM", "p1 L12", "still parked")]
    timeline.apply(CASE, {f.id: f for f in FILES}, evs)
    ents = [Entity(id="v1", case_id="c1", entity_type="vehicle", name="black motorcycle"),
            Entity(id="v2", case_id="c1", entity_type="vehicle", name="dark motorcycle"),
            Entity(id="o1", case_id="c1", entity_type="object", name="cloth")]
    ments = [_mention("m1", "w1", "v1", "p1 L13"), _mention("m2", "cam", "v2", "video 00:03-00:04"),
             _mention("m3", "pic", "o1", "image: centre"), _mention("m4", "w1", "o1", "p1 L20")]
    refs = {"w1": [_ref("petrol pump camera footage", "cctv"),
                   _ref("no camera at the shop", "cctv", status="does_not_exist"),
                   _ref("misquoted camera", "cctv", check="failed"),
                   _ref("the fabric exhibit", "physical")],
            "w2": [_ref("shop opposite camera footage", "cctv", loc="p1 L19"),
                   _ref("the helpline call", "audio", loc="p1 L23")]}
    return corr.build_input(FILES, evs, ents, ments, refs, {})


def ids(inp):
    """Reverse maps so tests can name things."""
    ev = {e.id: k for k, e in inp.events.items()}
    it = {e.id: k for k, (e, _) in inp.items.items()}
    rf = {r.description: k for k, r in inp.refs.items()}
    fl = {f.id: k for k, f in inp.files.items()}
    return ev, it, rf, fl


def out(**kw):
    base = dict(contradictions=[], reference_checks=[], gaps=[], possible_links=[])
    return CorrelationOutput(**{**base, **kw})


def test_only_existing_uploadable_checked_references_are_offered():
    inp = build()
    assert sorted(r.description for r in inp.refs.values()) == [
        "petrol pump camera footage", "shop opposite camera footage", "the helpline call"]
    reasons = {x["description"]: x["reason"] for x in inp.excluded_refs}
    assert reasons["no camera at the shop"] == "status does_not_exist"
    assert "failed" in reasons["misquoted camera"]
    assert "physical" in reasons["the fabric exhibit"]
    prompt = corr.build_prompt(inp)
    assert "no camera at the shop" not in prompt and "petrol pump camera footage" in prompt


def test_contradiction_citations_are_copied_from_events_and_bad_ids_dropped():
    inp = build()
    ev, *_ = ids(inp)
    o = out(contradictions=[
        Contradiction(event_ids=[ev["e1"], ev["e2"], "E99"], aspect="presence", description="conflict",
                      certainty="direct"),
        Contradiction(event_ids=[ev["e1"], "E42"], aspect="time", description="only one valid", certainty="direct"),
    ])
    fs, rep = corr.to_findings("c1", inp, o)
    cs = [f for f in fs if f.finding_type == "contradiction"]
    assert len(cs) == 1 and len(rep["dropped"]) == 1
    c = cs[0]
    assert [(x.file_id, x.location, x.quoted_snippet) for x in c.citations] == [
        ("w1", "p1 L14", "rode it away"), ("w2", "p1 L11", "मोटरसाइकिल खड़ी थी")]
    assert c.confidence == 0.75  # min of certainty (0.95) and source confidences
    assert "unknown ids ignored: E99" in c.extra["checks"]
    assert any("worked out" in n for n in c.extra["checks"])  # रात -> AM/PM inferred, date = incident date


def test_time_contradiction_inside_tolerance_is_downgraded_to_inferred():
    inp = build()
    ev, *_ = ids(inp)
    fs, _ = corr.to_findings("c1", inp, out(contradictions=[
        Contradiction(event_ids=[ev["e1"], ev["e3"]], aspect="time", description="9:10 vs 9:15",
                      certainty="direct")]))
    assert fs[0].kind == "inference" and fs[0].extra["certainty"] == "inferred"
    assert "the times overlap within their stated tolerance" in fs[0].extra["checks"]


def test_gaps_only_for_references_without_a_compatible_uploaded_file():
    inp = build()
    _, _, rf, fl = ids(inp)
    o = out(reference_checks=[
        ReferenceCheck(reference_id=rf["shop opposite camera footage"], uploaded_file_id=fl["cam"], reason="label"),
        # a cctv reference cannot be a document -> rejected, stays a gap
        ReferenceCheck(reference_id=rf["petrol pump camera footage"], uploaded_file_id=fl["w2"], reason="wrong"),
        # the helpline call reference is not answered at all
    ], gaps=[Gap(reference_ids=[rf["petrol pump camera footage"], "R77"], description="Petrol pump footage missing")])
    fs, rep = corr.to_findings("c1", inp, o)
    gaps = [f for f in fs if f.finding_type == "gap"]
    assert sorted(g.text for g in gaps) == ["Not uploaded: the helpline call (the model gave no answer for this "
                                            "reference)", "Petrol pump footage missing"]
    assert all(g.kind == "observation" for g in gaps)
    pp = [g for g in gaps if g.text.startswith("Petrol")][0]
    assert [(c.file_id, c.location) for c in pp.citations] == [("w1", "p1 L9")]
    assert [x["uploaded_file"] for x in rep["covered_references"]] == ["camera.mp4"]
    assert any("cannot be witness_2.txt" in d["reason"] for d in rep["dropped"])


def test_links_are_inference_never_merges_and_need_two_files():
    inp = build()
    _, it, _, _ = ids(inp)
    ent_ids_before = {k: e.id for k, (e, _) in inp.items.items()}
    o = out(possible_links=[
        PossibleLink(link_type="same_vehicle", item_ids=[it["v1"], it["v2"]],
                     description="The black motorcycle is the dark motorcycle seen by the suspect camera.",
                     consistent_points=["dark"], inconsistent_points=["white panel in the video"]),
        PossibleLink(link_type="same_object", item_ids=[it["o1"], "X99"], description="Possibly x",
                     consistent_points=[], inconsistent_points=[]),  # one valid id only -> dropped
    ])
    fs, rep = corr.to_findings("c1", inp, o)
    links = [f for f in fs if f.finding_type == "link"]
    assert len(links) == 1 and len(rep["dropped"]) == 1
    ln = links[0]
    assert ln.kind == "inference" and ln.confidence == corr.LINK_CONFIDENCE_WITH_MISMATCH
    assert ln.text.startswith("Possibly: ") and "suspect" not in ln.text and ln.extra["wording_changed"]
    assert ln.extra["inconsistent_points"] == ["white panel in the video"]
    assert {c.file_id for c in ln.citations} == {"w1", "cam"}
    assert {k: e.id for k, (e, _) in inp.items.items()} == ent_ids_before  # nothing merged


def test_link_within_one_file_is_dropped():
    inp = build()
    ev, *_ = ids(inp)
    fs, rep = corr.to_findings("c1", inp, out(possible_links=[
        PossibleLink(link_type="other", item_ids=[ev["e2"], ev["e3"]], description="Possibly same",
                     consistent_points=[], inconsistent_points=[])]))
    assert not [f for f in fs if f.finding_type == "link"] and rep["dropped"][0]["type"] == "link"


# ---------------- verification ----------------
class FakeClient:
    def __init__(self, checks):
        self.checks, self.calls = checks, []
        self.cfg = SimpleNamespace(gemini_video_fps=5.0, gemini_video_resolution="high")

    def generate_structured(self, **kw):
        self.calls.append(kw)
        return MediaVerification(checks=self.checks)


def _derived(fid, ftype, cits, claims=None):
    f = Finding(id=fid, case_id="c1", finding_type=ftype, text=f"{ftype} {fid}", kind="inference", confidence=0.5,
                verification_status="pending", officer_decision="pending", extra={"claims": claims or []})
    f.citations = [FindingCitation(file_id=a, location=b, quoted_snippet=c) for a, b, c in cits]
    return f


def test_worst_status():
    assert verification.worst(["verified", "unverified"]) == "unverified"
    assert verification.worst(["verified", "failed", "unverified"]) == "failed"
    assert verification.worst(["verified"]) == "verified"


def test_verify_text_and_media_claims(tmp_path):
    src = tmp_path / "w.txt"
    src.write_text("Line one.\nAt around 9:10 PM I saw a man near the black motorcycle.\n", encoding="utf-8")
    files = {"w1": _file("w1", "w.txt", "document", str(src)), "cam": _file("cam", "camera.mp4", "video")}
    contra = _derived("c", "contradiction", [("w1", "p1 L2", "I saw a man near the black motorcycle"),
                                             ("cam", "video 00:03-00:04", "")], ["man near bike", "bike passes"])
    gap = _derived("g", "gap", [("cam", "video 00:05-00:07", "")], ["bike leaves"])
    bad = _derived("b", "contradiction", [("w1", "p1 L1", "words that are not there at all")])
    link = _derived("l", "link", [("cam", "video 00:00-00:02", "")])
    client = FakeClient([ClaimCheck(claim_id="Q1", verdict="supported", observed="a dark motorcycle passes"),
                         ClaimCheck(claim_id="Q2", verdict="not_supported", observed="empty lane")])
    stats = verification.verify([contra, gap, bad, link], files, client, tmp_path)
    assert len(client.calls) == 1 and client.calls[0]["tier"] == "heavy"  # one request per media file
    assert "bike passes" in client.calls[0]["prompt"] and "position 00:03-00:04" in client.calls[0]["prompt"]
    assert "00:00-00:02" not in client.calls[0]["prompt"]  # links are not re-queried
    assert contra.citations[0].verification_status == "verified"
    assert contra.citations[1].verification_status == "verified" and contra.verification_status == "verified"
    assert gap.verification_status == "failed" and "empty lane" in gap.citations[0].verification_note
    assert bad.verification_status == "failed"
    assert link.verification_status == "unverified"
    assert all(c.verified_at for f in (contra, gap, bad, link) for c in f.citations)
    assert stats["media_requests"] == 1 and stats["media_claims"] == 2


def test_missing_verdict_and_failed_request_leave_unverified(tmp_path):
    files = {"cam": _file("cam", "camera.mp4", "video")}
    gap = _derived("g", "gap", [("cam", "video 00:05-00:07", "")])
    verification.verify([gap], files, FakeClient([]), tmp_path)
    assert gap.verification_status == "unverified" and "no verdict" in gap.citations[0].verification_note

    class Broken(FakeClient):
        def generate_structured(self, **kw):
            raise RuntimeError("HTTP 503 UNAVAILABLE")

    gap2 = _derived("g2", "gap", [("cam", "video 00:05-00:07", "")])
    stats = verification.verify([gap2], files, Broken([]), tmp_path)
    assert gap2.verification_status == "unverified" and "503" in stats["errors"][0]


def test_correlation_prompt_does_not_depend_on_database_ids():
    """Identical cases (e.g. a loaded snapshot) must give the same prompt, so re-runs hit the Gemini cache."""
    from agents import correlation
    from models import Entity, EvidenceFile, Finding, FindingCitation

    def build(ids):
        files = [EvidenceFile(id=ids[0], filename="w1.txt", type="document"),
                 EvidenceFile(id=ids[1], filename="w2.txt", type="document")]
        ents, ments = [], []
        for n, (name, fi, loc) in enumerate((("black motorcycle", 0, "p1 L12"), ("Black motorcycle", 1, "p1 L11"),
                                             ("black motorcycle", 1, "p1 L2"))):
            e = Entity(id=ids[2 + n], entity_type="vehicle", name=name)
            m = Finding(id=ids[5 + n], finding_type="entity", text=f"Vehicle: {name}", extra={"entity_id": e.id})
            m.citations = [FindingCitation(file_id=files[fi].id, location=loc, quoted_snippet="")]
            ents.append(e)
            ments.append(m)
        inp = correlation.build_input(files, [], ents, ments, {}, {})
        return [(e.name, ms[0].citations[0].location) for e, ms in inp.items.values()]

    a = build([f"{i:032x}" for i in range(1, 9)])
    b = build([f"{i:032x}" for i in range(8, 0, -1)])  # same content, ids in the opposite order
    assert a == b
