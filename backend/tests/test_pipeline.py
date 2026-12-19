"""End-to-end pipeline in MOCK mode on the sample case."""
from pathlib import Path

import pytest
from sqlalchemy import select

from agents import orchestrator
from gemini_client import GeminiError, get_client
from models import Entity, EntityLink, Finding

SAMPLE = Path(__file__).resolve().parents[2] / "sample_case"
DOCS = ["fir.pdf", "inspection_report.txt", "owner_photo_motorcycle.jpg", "witness_1_statement_en.txt",
        "witness_2_shopkeeper_hi.txt", "call_recording.mp3", "cctv_market_road.mp4"]


def _case_with_sample(client, extra=()):
    c = client.post("/cases", json={"title": "Sample", "incident_date": "2026-12-10"}).json()
    files = [("files", (n, (SAMPLE / n).read_bytes(), "application/octet-stream")) for n in DOCS]
    files += [("files", (n, data, "application/octet-stream")) for n, data in extra]
    r = client.post(f"/cases/{c['id']}/files", files=files)
    assert r.status_code == 201, r.text
    return c["id"]


def _run(client, case_id, force=False):
    r = client.post(f"/cases/{case_id}/pipeline/run", params={"force": force})
    assert r.status_code == 202, r.text
    # TestClient runs background tasks before returning, so the run is complete here.
    return client.get(f"/cases/{case_id}/pipeline/status").json()


def test_unknown_media_use_default_mocks_and_default_entity_mock(client):
    cid = _case_with_sample(client, extra=[("clip.mp4", b"\x00fake video"), ("note.mp3", b"ID3 fake audio"),
                                           ("scene.jpg", b"\xff\xd8\xff fake jpeg")])
    st = _run(client, cid)
    by_name = {f["filename"]: f for f in st["files"]}
    for n in ("clip.mp4", "note.mp3", "scene.jpg"):
        assert by_name[n]["processing_status"] == "done", by_name[n]
    img = [f for f in client.get(f"/cases/{cid}/findings").json() if f["produced_by"] == "image"]
    assert img and all(f["citations"][0]["location"].startswith("image") for f in img)
    assert all(f["verification_status"] == "unverified" for f in img)
    # Different file set -> no canned model merges; deterministic merges (same store name) still happen.
    ents = client.get(f"/cases/{cid}/entities").json()["entities"]
    store = [e for e in ents if e["entity_type"] == "place" and "sharma general store" in
             " ".join([e["name"], *e["aliases"]]).casefold()]
    assert len(store) == 1


def test_mock_pipeline_on_sample_case(client, db):
    cid = _case_with_sample(client)
    st = _run(client, cid)
    assert st["running"] is False
    by_name = {f["filename"]: f for f in st["files"]}
    for n in DOCS:
        assert by_name[n]["processing_status"] == "done", by_name[n]
    ent_stage = [s for s in st["stages"] if s["stage"] == "entities"][0]
    assert ent_stage["status"] == "done", ent_stage

    findings = client.get(f"/cases/{cid}/findings").json()
    events = [f for f in findings if f["finding_type"] == "event"]
    # fir, inspection, owner photo observations, witness 1, witness 2, call recording, cctv
    assert len(events) == 5 + 6 + 5 + 3 + 3 + 6 + 4
    hindi = [f for f in events if f["citations"][0]["filename"] == "witness_2_shopkeeper_hi.txt"]
    assert any(f["raw_time"] == "रात 9:30 बजे" and "9:30" in f["citations"][0]["quoted_snippet"] for f in hindi)
    assert all(f["citations"][0]["location"].startswith("p1 L") for f in hindi)

    g = client.get(f"/cases/{cid}/entities").json()
    names = {e["name"]: e for e in g["entities"]}
    store = names["Sharma General Store, Market Road, Sector 18"]
    assert store["attributes"]["mention_count"] == 5  # 4 documents + the call recording
    bike = names["Black Hero Splendor Plus UP16 AB 4521"]
    store_files = {l["target_file_id"] for l in g["links"] if l["entity_id"] == store["id"] and l["target_file_id"]}
    assert len(store_files) == 5
    assert bike["attributes"]["identifiers"] == ["UP16 AB 4521"]
    # The photo's red handlebar cloth is never merged with the inspection report's red fabric (Exhibit B).
    cloth = names["red cloth tied to the handlebar"]
    fabric = names["Red synthetic fabric piece (Exhibit B)"]
    assert cloth["id"] != fabric["id"]
    red = names["Man in dark jacket and black helmet"]
    assert red["attributes"]["appearance_only"] is True
    rels = [l for l in g["links"] if l["target_entity_id"]]
    assert any(l["relation"] == "owner_of" and l["target_entity_id"] == bike["id"] for l in rels)
    acts = [a["action"] for a in client.get(f"/cases/{cid}/audit").json()]
    assert "pipeline_run" in acts and "pipeline_complete" in acts


def test_rerun_replaces_findings_and_keeps_decisions(client, db):
    cid = _case_with_sample(client)
    _run(client, cid)
    first = client.get(f"/cases/{cid}/findings").json()
    target = next(f for f in first if f["raw_time"] == "around 9:10 PM")
    client.post(f"/cases/{cid}/findings/{target['id']}/decision", json={"decision": "approved"})
    st = _run(client, cid, force=True)
    assert all(f["processing_status"] == "done" for f in st["files"])
    second = client.get(f"/cases/{cid}/findings").json()
    assert len(second) == len(first)  # replaced, not duplicated
    same = [f for f in second if f["text"] == target["text"] and
            f["citations"][0]["location"] == target["citations"][0]["location"]]
    assert len(same) == 1 and same[0]["officer_decision"] == "approved"
    # 14 canned groups, but the two witnesses' unidentified "black motorcycle" mentions are not merged into
    # UP16 AB 4521 even though the canned model output groups them -> 16 entities, plus the owner photo's
    # 3 objects (motorcycle, key, cloth), which only ever merge by plate -> 19; plus the call's new mentions
    # (Market Road, its petrol pump camera, the police station) and the CCTV's motorcycle, rider and scooter,
    # none of which the canned model output merges -> 25.
    assert len(db.scalars(select(Entity).where(Entity.case_id == cid)).all()) == 25


def test_one_failing_file_does_not_stop_others(client, db, monkeypatch):
    cid = _case_with_sample(client)
    real = get_client().generate_structured

    def flaky(**kw):
        if kw.get("mock_key") == "inspection_report":
            raise GeminiError("document: rate limit persisted after 6 retries.", kind="rate_limit")
        return real(**kw)

    monkeypatch.setattr(get_client(), "generate_structured", flaky)
    st = _run(client, cid)
    by_name = {f["filename"]: f for f in st["files"]}
    assert by_name["inspection_report.txt"]["processing_status"] == "failed"
    assert "rate limit persisted" in by_name["inspection_report.txt"]["error_message"]
    assert by_name["fir.pdf"]["processing_status"] == "done"
    stage = [s for s in st["stages"] if s["file_id"] == by_name["inspection_report.txt"]["id"]][0]
    assert stage["status"] == "failed" and stage["error"]
    assert [s for s in st["stages"] if s["stage"] == "entities"][0]["status"] == "done"


def test_concurrent_run_is_rejected(client, db):
    cid = _case_with_sample(client)
    req = orchestrator.start_run(db, cid)
    try:
        r = client.post(f"/cases/{cid}/pipeline/run")
        assert r.status_code == 409
    finally:
        orchestrator.execute(req)
    assert not orchestrator.is_running(cid)


def test_status_callback_marks_rate_limited(client, db):
    cid = _case_with_sample(client)
    req = orchestrator.start_run(db, cid)
    fid = client.get(f"/cases/{cid}/files").json()[0]["id"]
    cb = orchestrator._status_callback(req.run_id, "extract", fid)
    cb("rate_limited", "rate limited, retrying in 7s (attempt 1/6)")
    f = client.get(f"/cases/{cid}/files/{fid}").json()
    assert f["processing_status"] == "rate_limited" and "rate limited, retrying" in f["status_message"]
    orchestrator.execute(req)


def test_processed_text_endpoint(client):
    cid = _case_with_sample(client)
    fid = next(f["id"] for f in client.get(f"/cases/{cid}/files").json() if f["filename"] == "witness_2_shopkeeper_hi.txt")
    t = client.get(f"/cases/{cid}/files/{fid}/text").json()
    assert t["pages"][0][10].startswith("मैंने अपनी दुकान रात 9:30 बजे")


def test_v2_fields_on_sample_case(client):
    cid = _case_with_sample(client)
    _run(client, cid)
    findings = client.get(f"/cases/{cid}/findings").json()
    neg = [f["text"] for f in findings if f["extra"].get("polarity") == "negative"]
    assert "No usable fingerprints found on the lock fragments" in neg
    assert "Shopkeeper did not see anyone take the motorcycle" in neg
    # Every mock citation is verbatim in the real sample files, so all verify in code at extraction time.
    assert all(f["verification_status"] == "verified" for f in findings if f["produced_by"] == "document")
    assert {f["confidence"] for f in findings if f["produced_by"] == "document"} <= {0.95, 0.75, 0.5}
    g = client.get(f"/cases/{cid}/entities").json()
    names = {e["id"]: e for e in g["entities"]}
    phone_rels = [(names[l["entity_id"]]["entity_type"], l["relation"], names[l["target_entity_id"]]["entity_type"])
                  for l in g["links"] if l["target_entity_id"] and l["relation"] == "phone_of"]
    assert phone_rels and all(r == ("phone", "phone_of", "person") for r in phone_rels)


def test_procedural_filter_on_findings_api(client, db):
    cid = _case_with_sample(client)
    _run(client, cid)
    one = db.scalars(select(Finding).where(Finding.case_id == cid, Finding.finding_type == "event")).first()
    one.extra = {**one.extra, "procedural": True}
    db.commit()
    all_ev = client.get(f"/cases/{cid}/findings", params={"finding_type": "event"}).json()
    shown = client.get(f"/cases/{cid}/findings", params={"finding_type": "event", "include_procedural": False}).json()
    assert len(shown) == len(all_ev) - 1 and one.id not in {f["id"] for f in shown}


def test_phase3_audio_and_video_on_sample_case(client):
    cid = _case_with_sample(client)
    st = _run(client, cid)
    by_name = {f["filename"]: f for f in st["files"]}
    assert by_name["call_recording.mp3"]["processing_status"] == "done"
    assert by_name["cctv_market_road.mp4"]["processing_status"] == "done"
    findings = client.get(f"/cases/{cid}/findings").json()

    aud = [f for f in findings if f["produced_by"] == "audio"]
    assert aud and all(f["citations"][0]["location"].startswith("audio ") for f in aud)
    # quotes match the agent's own transcript; the audio itself is not re-checked -> unverified, not failed
    assert all(f["verification_status"] == "unverified" for f in aud)
    returned = [f for f in aud if f["raw_time"] == "सवा दस बजे"]
    assert returned and returned[0]["media_offset_seconds"] == 20.0
    phone = [f for f in aud if f["finding_type"] == "entity" and f["extra"]["entity_type"] == "phone"]
    assert phone[0]["extra"]["identifiers"] == ["9875643210"]  # normalised (audio-v2)
    assert phone[0]["extra"]["identifiers_spoken"] == ["98756 43210"]
    fid = by_name["call_recording.mp3"]["id"]
    tr = client.get(f"/cases/{cid}/files/{fid}/transcript").json()["transcript"]
    assert len(tr) == 12 and tr[9]["text"].startswith("98756 43210")

    vid = [f for f in findings if f["produced_by"] == "video"]
    ev = [f for f in vid if f["finding_type"] == "event"]
    mid = [f for f in ev if f["raw_time"] == "10-12-2026 21:42:05"][0]
    assert mid["time_basis"] == "on_screen_clock" and mid["media_offset_seconds"] == 3.0
    assert mid["extra"]["clock_check"]["consistent"] is True
    assert all(f["verification_status"] == "unverified" for f in vid)
    people = [f for f in vid if f["finding_type"] == "entity" and f["extra"]["entity_type"] == "person"]
    assert people and all(f["extra"]["appearance_only"] for f in people)

    g = client.get(f"/cases/{cid}/entities").json()
    ents = {e["id"]: e for e in g["entities"]}
    names = {e["name"]: e for e in g["entities"]}
    # CCTV rider is never merged with witness 1's man: "possibly the same" is for the officer (Phase 4).
    assert names["rider in dark jacket and black helmet"]["id"] != names["Man in dark jacket and black helmet"]["id"]
    # Police station merged across Hindi/English and organization/place by code rule.
    ps = [e for e in g["entities"] if "Sector 20" in e["name"] and e["entity_type"] in ("organization", "place")]
    assert len(ps) == 1
    rels = {(ents[l["entity_id"]]["name"], l["relation"], ents[l["target_entity_id"]]["name"])
            for l in g["links"] if l["target_entity_id"]}
    assert ("Rahul Verma", "owner_of", "Black Hero Splendor Plus UP16 AB 4521") in rels


def test_evidence_reference_line_ranges_are_checked_and_corrected(client):
    cid = _case_with_sample(client)
    _run(client, cid)
    import json
    from config import settings
    from storage import processed_path
    f = [x for x in client.get(f"/cases/{cid}/files").json() if x["filename"] == "witness_1_statement_en.txt"][0]
    data = json.loads(processed_path(settings.processed_dir, cid, f["id"], "document.json").read_text(encoding="utf-8"))
    ref = data["evidence_references"][0]
    assert ref["citation_check"]["status"] == "verified"


def test_phase4_timeline_correlation_verification_on_sample_case(client):
    cid = _case_with_sample(client)
    st = _run(client, cid)
    post = {s["stage"]: s for s in st["stages"] if not s["file_id"]}
    assert [s["stage"] for s in st["stages"] if not s["file_id"]] == ["entities", "timeline", "correlation",
                                                                      "verification"]
    assert all(s["status"] == "done" for s in post.values()), post

    tl = client.get(f"/cases/{cid}/timeline").json()
    times = [e["local_time"] for e in tl["events"]]
    assert times == sorted(times) and tl["untimed"] and tl["hidden_procedural"] == 0
    shop = [e for e in tl["events"] if e["raw_time"] == "रात 9:30 बजे"][0]
    assert shop["local_time"] == "2026-12-10 21:30:00" and shop["meridiem_inferred"]
    call = [e for e in tl["events"] if e["raw_time"] and "सवा दस" in e["raw_time"]][0]
    assert call["local_time"] == "2026-12-10 22:15:00" and call["time_basis"] == "surrounding_events"
    w1 = [e for e in tl["events"] if e["filename"] == "witness_1_statement_en.txt"][0]
    assert w1["approximate"] and w1["tolerance_minutes"] == 15

    fs = client.get(f"/cases/{cid}/findings").json()
    con = [f for f in fs if f["finding_type"] == "contradiction"]
    assert len(con) == 1
    assert {c["filename"] for c in con[0]["citations"]} == {"witness_1_statement_en.txt", "witness_2_shopkeeper_hi.txt"}
    assert con[0]["verification_status"] == "verified"
    gaps = [f for f in fs if f["finding_type"] == "gap"]
    gap_files = sorted({c["filename"] for g in gaps for c in g["citations"]})
    assert gap_files == ["call_recording.mp3", "inspection_report.txt", "witness_1_statement_en.txt"]
    assert not any("Gupta" in g["text"] for g in gaps)  # the uploaded CCTV is not a gap
    pump = [g for g in gaps if "petrol pump" in g["text"]][0]
    assert pump["verification_status"] == "verified"  # text checked + audio re-check (mock: supported)
    links = [f for f in fs if f["finding_type"] == "link"]
    assert len(links) == 4 and all(l["kind"] == "inference" and l["confidence"] <= 0.5 for l in links)
    cctv = [l for l in links if l["extra"]["link_type"] == "same_vehicle" and
            any(c["file_type"] == "video" for c in l["citations"])][0]
    assert any("white panel" in p for p in cctv["extra"]["inconsistent_points"])
    assert cctv["verification_status"] == "unverified"  # links are not re-queried with media
    # no merge: the visual motorcycle stays its own entity
    ents = client.get(f"/cases/{cid}/entities").json()["entities"]
    assert any(e["name"] == "dark motorcycle with a white and red front panel" for e in ents)

    # officer verify endpoint (mock media re-check) and decisions survive a re-run
    r = client.post(f"/cases/{cid}/findings/{cctv['id']}/verify", params={"media": False})
    assert r.status_code == 200 and r.json()["verification_status"] == "unverified"
    client.post(f"/cases/{cid}/findings/{con[0]['id']}/decision", json={"decision": "approved"})
    _run(client, cid)
    con2 = [f for f in client.get(f"/cases/{cid}/findings").json() if f["finding_type"] == "contradiction"]
    assert con2[0]["officer_decision"] == "approved"


def test_clock_offset_and_incident_date_refresh_timeline(client):
    cid = _case_with_sample(client)
    _run(client, cid)
    cam = [f for f in client.get(f"/cases/{cid}/files").json() if f["filename"] == "cctv_market_road.mp4"][0]
    r = client.patch(f"/cases/{cid}/files/{cam["id"]}/clock-offset", json={"clock_offset_seconds": -60})
    assert r.status_code == 200, r.text
    tl = client.get(f"/cases/{cid}/timeline").json()
    cctv = [e for e in tl["events"] if e["filename"] == "cctv_market_road.mp4"]
    assert cctv[0]["local_time"] == "2026-12-10 21:41:02"
    # The call's word times have no date: they move to the new incident date, where no other event is timed,
    # so AM/PM can no longer be decided and they go to the untimed list with both candidates.
    client.patch(f"/cases/{cid}", json={"incident_date": "2026-12-09"})
    tl = client.get(f"/cases/{cid}/timeline").json()
    assert not [e for e in tl["events"] if e["filename"] == "call_recording.mp3"]
    sawa = [e for e in tl["untimed"] if e["raw_time"] and "सवा दस" in e["raw_time"]][0]
    assert sawa["candidates"] == ["10:15", "22:15"]
    client.patch(f"/cases/{cid}", json={"incident_date": "2026-12-10"})
    tl = client.get(f"/cases/{cid}/timeline").json()
    assert [e["local_time"] for e in tl["events"] if e["raw_time"] and "सवा दस" in e["raw_time"]] == [
        "2026-12-10 22:15:00"]
