"""End-to-end pipeline in MOCK mode on the sample case."""
from pathlib import Path

import pytest
from sqlalchemy import select

from agents import orchestrator
from gemini_client import GeminiError, get_client
from models import Entity, EntityLink, Finding

SAMPLE = Path(__file__).resolve().parents[2] / "sample_case"
DOCS = ["fir.pdf", "inspection_report.txt", "owner_photo_motorcycle.jpg", "witness_1_statement_en.txt",
        "witness_2_shopkeeper_hi.txt"]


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


def test_media_files_skipped_or_imaged_and_default_entity_mock(client):
    cid = _case_with_sample(client, extra=[("cctv_market_road.mp4", b"\x00fake video"),
                                           ("scene.jpg", b"\xff\xd8\xff fake jpeg")])
    st = _run(client, cid)
    by_name = {f["filename"]: f for f in st["files"]}
    assert by_name["cctv_market_road.mp4"]["processing_status"] == "skipped"
    assert "Phase 3" in by_name["cctv_market_road.mp4"]["status_message"]
    assert by_name["scene.jpg"]["processing_status"] == "done"
    img = [f for f in client.get(f"/cases/{cid}/findings").json() if f["produced_by"] == "image"]
    assert img and all(f["citations"][0]["location"].startswith("image") for f in img)
    # Different file set -> no canned model merges; deterministic merges (same store name) still happen.
    names = [e["name"] for e in client.get(f"/cases/{cid}/entities").json()["entities"]]
    assert names.count("Sharma General Store, Market Road") == 1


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
    assert len(events) == 5 + 6 + 5 + 3 + 3  # fir, inspection, owner photo observations, witness 1, witness 2
    hindi = [f for f in events if f["citations"][0]["filename"] == "witness_2_shopkeeper_hi.txt"]
    assert any(f["raw_time"] == "रात 9:30 बजे" and "9:30" in f["citations"][0]["quoted_snippet"] for f in hindi)
    assert all(f["citations"][0]["location"].startswith("p1 L") for f in hindi)

    g = client.get(f"/cases/{cid}/entities").json()
    names = {e["name"]: e for e in g["entities"]}
    store = names["Sharma General Store, Market Road, Sector 18"]
    assert store["attributes"]["mention_count"] == 4
    bike = names["Black Hero Splendor Plus UP16 AB 4521"]
    store_files = {l["target_file_id"] for l in g["links"] if l["entity_id"] == store["id"] and l["target_file_id"]}
    assert len(store_files) == 4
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
    # 3 objects (motorcycle, key, cloth), which only ever merge by plate -> 19.
    assert len(db.scalars(select(Entity).where(Entity.case_id == cid)).all()) == 19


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
