"""Demo snapshots: export -> import as a new case with no Gemini call, integrity checks, reset, CLI."""
import json
import re
import os
import shutil
import stat

import pytest

import gemini_client
import snapshot
from config import settings
from db import SessionLocal


@pytest.fixture(scope="module")
def source(client):
    """A fully analysed sample case with a report, two questions and one officer decision."""
    from scripts.seed import seed_sample

    cid = seed_sample(client, new=True)["case"]["id"]
    assert client.post(f"/cases/{cid}/report").status_code == 201
    client.post(f"/cases/{cid}/ask", json={"question": "When was the motorcycle last seen parked?"})
    client.post(f"/cases/{cid}/ask", json={"question": "मोटरसाइकिल का नंबर क्या है?"})
    first = client.get(f"/cases/{cid}/correlation").json()["contradictions"][0]
    client.post(f"/cases/{cid}/findings/{first['id']}/decision", json={"decision": "approved", "note": "checked"})
    with SessionLocal() as db:
        snapshot.export_case(db, cid, "test-demo", overwrite=True)
    return cid


@pytest.fixture()
def no_gemini(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("Gemini must not be called while loading a snapshot")

    monkeypatch.setattr(gemini_client, "get_client", boom)
    monkeypatch.setattr(gemini_client.GeminiClient, "generate_structured", boom)


def _strip_ids(obj):
    """Compare two cases' data with ids and timestamps removed (ids inside strings too; list order ignored,
    because ties in some orderings fall back to ids)."""
    if isinstance(obj, dict):
        return {k: _strip_ids(v) for k, v in obj.items()
                if not (k == "id" or k.endswith("_id") or k.endswith("_ids") or k.endswith("_at") or k == "run_id")}
    if isinstance(obj, list):
        return sorted((_strip_ids(v) for v in obj), key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False))
    if isinstance(obj, str):
        return re.sub(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", "<id>", obj)
    return obj


def test_export_writes_manifest_hashes_and_files(source):
    d = settings.snapshots_dir / "test-demo"
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert m["format"] == "casemind-snapshot" and m["source_case_id"] == source
    assert len(m["files"]) == 7 and m["counts"]["reports"] == 1 and m["counts"]["ask_entries"] == 2
    assert all((d / f["path"]).is_file() for f in m["files"])
    assert any(p["path"].endswith("correlation.json") for p in m["processed"])
    with SessionLocal() as db:
        assert snapshot.verify_snapshot(*snapshot.read_snapshot("test-demo")[0:3]) == []


def test_load_is_a_faithful_copy_with_new_ids_and_no_gemini(client, source, no_gemini):
    r = client.post("/snapshots/load", json={"name": "test-demo"})
    assert r.status_code == 201, r.text
    body = r.json()
    new = body["case"]["id"]
    assert new != source and body["integrity"]["all_ok"] and len(body["integrity"]["files"]) == 7
    assert body["case"]["pipeline_status"] == "done" and body["case"]["file_count"] == 7
    for path in ("", "/files", "/timeline", "/correlation", "/graph", "/report", "/ask", "/entities"):
        a = client.get(f"/cases/{source}{path}").json()
        b = client.get(f"/cases/{new}{path}").json()
        assert _strip_ids(a) == _strip_ids(b), path
    # every id is new, and the links between them still hold
    src_ids = {f["id"] for f in client.get(f"/cases/{source}/findings").json()}
    new_findings = client.get(f"/cases/{new}/findings").json()
    assert not src_ids & {f["id"] for f in new_findings}
    rep = client.get(f"/cases/{new}/report").json()
    new_ids = {f["id"] for f in new_findings}
    assert rep["case_id"] == new
    assert all(fid in new_ids for s in rep["sections"] for c in s["claims"] for fid in c["finding_ids"])
    # the officer decision and who/when survive
    approved = [f for f in new_findings if f["officer_decision"] == "approved"]
    assert len(approved) == 1 and approved[0]["decision"]["note"] == "checked"
    # originals byte for byte; processed text and transcripts readable
    fa = {f["filename"]: f for f in client.get(f"/cases/{source}/files").json()}
    fb = {f["filename"]: f for f in client.get(f"/cases/{new}/files").json()}
    assert client.get(f"/cases/{new}/files/{fb['fir.pdf']['id']}/content").content == \
           client.get(f"/cases/{source}/files/{fa['fir.pdf']['id']}/content").content
    assert client.get(f"/cases/{new}/files/{fb['call_recording.mp3']['id']}/transcript").status_code == 200
    assert client.post(f"/cases/{new}/verify-integrity").json()["all_ok"]
    audit = client.get(f"/cases/{new}/audit").json()
    imp = [a for a in audit if a["action"] == "snapshot_import"]
    assert len(imp) == 1 and imp[0]["details"]["snapshot"] == "test-demo" and imp[0]["details"]["integrity_ok"]
    assert any(a["action"] == "upload" for a in audit)  # history came along
    assert client.get(f"/cases/{new}/report/markdown").status_code == 200


def test_reset_replaces_earlier_copies_only(client, source, no_gemini):
    a = client.post("/snapshots/load", json={"name": "test-demo"}).json()["case"]["id"]
    b = client.post("/snapshots/load", json={"name": "test-demo"}).json()["case"]["id"]
    listed = {s["name"]: s for s in client.get("/snapshots").json()}["test-demo"]
    assert {a, b} <= set(listed["loaded_case_ids"]) and source not in listed["loaded_case_ids"]
    r = client.post("/snapshots/load", json={"name": "test-demo", "reset": True}).json()
    assert {a, b} <= set(r["removed_case_ids"])
    ids = {c["id"] for c in client.get("/cases").json()}
    assert a not in ids and b not in ids and source in ids and r["case"]["id"] in ids
    assert not (settings.originals_dir / a).exists() and not (settings.processed_dir / a).exists()
    assert client.get(f"/cases/{a}").status_code == 404


def test_tampered_snapshot_is_refused_and_nothing_imported(client, source, tmp_path):
    shutil.copytree(settings.snapshots_dir / "test-demo", settings.snapshots_dir / "tampered")
    d = settings.snapshots_dir / "tampered"
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    victim = d / m["files"][1]["path"]
    os.chmod(victim, stat.S_IWRITE | stat.S_IREAD)
    victim.write_bytes(victim.read_bytes() + b"x")
    before = len(client.get("/cases").json())
    r = client.post("/snapshots/load", json={"name": "tampered"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "snapshot_invalid"
    assert r.json()["error"]["details"][0]["status"] == "modified"
    assert len(client.get("/cases").json()) == before
    snapshot._rmtree(d)


def test_unknown_invalid_and_broken_snapshots(client):
    assert client.post("/snapshots/load", json={"name": "nope"}).json()["error"]["code"] == "not_found"
    r = client.post("/snapshots/load", json={"name": "../etc"})
    assert r.status_code == 422
    broken = settings.snapshots_dir / "broken"
    broken.mkdir(parents=True, exist_ok=True)
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")
    item = {s["name"]: s for s in client.get("/snapshots").json()}["broken"]
    assert item["ok"] is False and "Unreadable" in item["error"]
    assert client.post("/snapshots/load", json={"name": "broken"}).json()["error"]["code"] == "snapshot_invalid"
    snapshot._rmtree(broken)


def test_export_refuses_existing_name_and_running_case(source):
    from agents import orchestrator

    with SessionLocal() as db:
        with pytest.raises(snapshot.SnapshotError, match="already exists"):
            snapshot.export_case(db, source, "test-demo")
        with orchestrator._running_lock:
            orchestrator._running.add(source)
        try:
            with pytest.raises(snapshot.SnapshotError, match="running"):
                snapshot.export_case(db, source, "other")
        finally:
            with orchestrator._running_lock:
                orchestrator._running.discard(source)


def test_cli_scripts(source, capsys, no_gemini):
    from scripts import demo_reset, snapshot as cli

    assert cli.main(["export", source, "cli-demo"]) == 0
    assert cli.main(["verify", "cli-demo"]) == 0
    assert cli.main(["list"]) == 0
    assert "cli-demo" in capsys.readouterr().out
    assert cli.main(["import", "cli-demo"]) == 0
    assert demo_reset.main(["cli-demo"]) == 0
    out = capsys.readouterr().out
    assert "Demo ready" in out and "Removed 1 earlier demo copies" in out
    assert cli.main(["import", "missing-one"]) == 2
