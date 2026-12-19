import hashlib
from pathlib import Path

from sqlalchemy import select

from models import AuditLog, EvidenceFile, Finding, FindingCitation
from storage import make_writable


def _new_case(client, **kw):
    body = {"title": "Bike theft, Market Road", "incident_date": "2026-12-10", **kw}
    r = client.post("/cases", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _actions(db, case_id):
    return [a.action for a in db.scalars(select(AuditLog).where(AuditLog.case_id == case_id)).all()]


def test_create_and_list_case(client):
    c = _new_case(client)
    assert c["timezone"] == "Asia/Kolkata"
    assert c["incident_date"] == "2026-12-10"
    ids = [x["id"] for x in client.get("/cases").json()]
    assert c["id"] in ids


def test_invalid_timezone_rejected(client):
    r = client.post("/cases", json={"title": "x", "timezone": "Mars/Olympus"})
    assert r.status_code == 422


def test_upload_hash_view_and_audit(client, db):
    c = _new_case(client)
    data = "Witness statement. पेट्रोल पंप का कैमरा".encode("utf-8")
    r = client.post(f"/cases/{c['id']}/files", files=[("files", ("witness_2.txt", data, "text/plain"))])
    assert r.status_code == 201, r.text
    f = r.json()[0]
    assert f["sha256_hash"] == hashlib.sha256(data).hexdigest()
    assert f["type"] == "document" and f["processing_status"] == "uploaded"

    # Original stored untouched
    ef = db.get(EvidenceFile, f["id"])
    assert Path(ef.storage_path).read_bytes() == data

    r = client.get(f"/cases/{c['id']}/files/{f['id']}/content")
    assert r.status_code == 200 and r.content == data

    acts = _actions(db, c["id"])
    assert "upload" in acts and "view" in acts and "case_create" in acts


def test_duplicate_and_unsupported_upload(client):
    c = _new_case(client)
    data = b"same bytes"
    assert client.post(f"/cases/{c['id']}/files", files=[("files", ("a.txt", data, "text/plain"))]).status_code == 201
    r = client.post(f"/cases/{c['id']}/files", files=[("files", ("b.txt", data, "text/plain"))])
    err = r.json()["error"]
    assert r.status_code == 409 and err["code"] == "duplicate_file" and "a.txt" in err["message"]
    assert err["details"]["existing_filename"] == "a.txt"
    r = client.post(f"/cases/{c['id']}/files", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_file_type"


def test_verify_integrity_detects_tampering(client, db):
    c = _new_case(client)
    r = client.post(f"/cases/{c['id']}/files", files=[
        ("files", ("fir.txt", b"FIR original", "text/plain")),
        ("files", ("w1.txt", b"Witness one", "text/plain")),
    ])
    assert r.status_code == 201
    rep = client.post(f"/cases/{c['id']}/verify-integrity").json()
    assert rep["all_ok"] is True and len(rep["files"]) == 2

    target = db.get(EvidenceFile, r.json()[0]["id"])
    p = Path(target.storage_path)
    make_writable(p)
    p.write_bytes(b"FIR edited")
    rep = client.post(f"/cases/{c['id']}/verify-integrity").json()
    assert rep["all_ok"] is False
    bad = [x for x in rep["files"] if x["status"] != "ok"]
    assert len(bad) == 1 and bad[0]["filename"] == "fir.txt" and bad[0]["status"] == "modified"
    assert "verify_integrity" in _actions(db, c["id"])


def test_clock_offset_update_is_audited(client, db):
    c = _new_case(client)
    f = client.post(f"/cases/{c['id']}/files", files=[("files", ("cctv.mp4", b"\x00\x01fakevideo", "video/mp4"))]).json()[0]
    r = client.patch(f"/cases/{c['id']}/files/{f['id']}/clock-offset", json={"clock_offset_seconds": -120})
    assert r.status_code == 200 and r.json()["clock_offset_seconds"] == -120
    assert "clock_offset" in _actions(db, c["id"])


def test_officer_decision_is_audited(client, db):
    c = _new_case(client)
    f = client.post(f"/cases/{c['id']}/files", files=[("files", ("w.txt", b"saw a man at 9:10 PM", "text/plain"))]).json()[0]
    finding = Finding(case_id=c["id"], finding_type="event", text="Man seen riding away", kind="observation",
                      confidence=0.8)
    finding.citations.append(FindingCitation(file_id=f["id"], location="p1 L1", quoted_snippet="saw a man at 9:10 PM"))
    db.add(finding)
    db.commit()

    r = client.post(f"/cases/{c['id']}/findings/{finding.id}/decision", json={"decision": "approved"})
    assert r.status_code == 200
    body = r.json()
    assert body["officer_decision"] == "approved"
    assert body["citations"][0]["filename"] == "w.txt"
    entry = db.scalars(select(AuditLog).where(AuditLog.case_id == c["id"], AuditLog.action == "decision")).one()
    assert entry.details["new"] == "approved" and entry.target_id == finding.id


def test_system_status_and_mock_gemini_check(client):
    s = client.get("/system/status").json()
    assert s["mock_gemini"] is True
    r = client.post("/system/gemini-check")
    assert r.status_code == 200 and r.json()["response"]["ok"] is True
