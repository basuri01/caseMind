"""Regenerate docs/api/examples/*.json: real API responses for the sample case in mock mode.

Run from backend/: python scripts/make_examples.py
Uses a throwaway database and storage folder (your backend/casemind.db is not touched), MOCK_GEMINI=true and
deterministic ids (so regenerating gives small diffs; timestamps still change). index.json lists every
example with its method, path template, status code and the OpenAPI response it must match
(tests/test_api_contract.py validates them).
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
OUT = BACKEND.parent / "docs" / "api" / "examples"

# Must happen before any app module is imported (settings are read at import time).
_TMP = Path(tempfile.mkdtemp(prefix="casemind_examples_"))
os.environ.update({"DATABASE_URL": f"sqlite:///{(_TMP / 'examples.db').as_posix()}",
                   "STORAGE_DIR": str(_TMP / "storage"), "SNAPSHOTS_DIR": str(_TMP / "snapshots"),
                   "DEMO_SNAPSHOT": "market-road-demo", "MOCK_GEMINI": "true", "GEMINI_CONCURRENCY": "1",
                   "CORS_ORIGINS": "http://localhost:3000"})
_counter = itertools.count(1)
uuid.uuid4 = lambda: uuid.UUID(int=next(_counter))  # deterministic ids: 00000000000000000000000000000001, ...

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    from fastapi.testclient import TestClient

    from agents import orchestrator
    from config import settings
    from main import app
    from scripts.seed import SAMPLE_DIR, seed_sample

    index: list[dict] = []
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    def save(name, r, method, path, description, *, expect):
        assert r.status_code == expect, f"{name}: HTTP {r.status_code} {r.text[:300]}"
        (OUT / f"{name}.json").write_text(json.dumps(r.json(), ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
        index.append({"file": f"{name}.json", "method": method, "path": path,
                      "url": str(r.request.url).replace("http://testserver", ""), "status": r.status_code,
                      "description": description})

    with TestClient(app) as c:
        # --- the seeded sample case ---
        seeded = seed_sample(c, new=True)
        cid = seeded["case"]["id"]
        files = {f["filename"]: f["id"] for f in c.get(f"/cases/{cid}/files").json()}
        findings = c.get(f"/cases/{cid}/findings").json()
        contra = next(f for f in findings if f["finding_type"] == "contradiction")
        r = c.post(f"/cases/{cid}/findings/{contra['id']}/decision",
                   json={"decision": "approved", "note": "Both statements checked against the originals."})
        save("decision", r, "post", "/cases/{case_id}/findings/{finding_id}/decision",
             "Officer approves a finding (audited); returns the updated finding", expect=200)

        g = lambda name, path, url, desc, **kw: save(name, c.get(url, **kw), "get", path, desc, expect=200)
        g("health", "/health", "/health", "Liveness check")
        g("system_status", "/system/status", "/system/status", "Mock mode, models, cache and today's API usage")
        g("cases_list", "/cases", "/cases", "All cases, newest first")
        g("case_get", "/cases/{case_id}", f"/cases/{cid}", "One case with counts and pipeline_status")
        g("case_audit", "/cases/{case_id}/audit", f"/cases/{cid}/audit?limit=15", "Audit log, newest first")
        g("files_list", "/cases/{case_id}/files", f"/cases/{cid}/files", "Evidence files with SHA-256 and status")
        g("file_get", "/cases/{case_id}/files/{file_id}", f"/cases/{cid}/files/{files['cctv_market_road.mp4']}",
          "One file: per-file processing status")
        g("file_text", "/cases/{case_id}/files/{file_id}/text",
          f"/cases/{cid}/files/{files['witness_2_shopkeeper_hi.txt']}/text",
          "Numbered text of a document (what 'p1 L11' citations refer to); Hindi example")
        g("file_transcript", "/cases/{case_id}/files/{file_id}/transcript",
          f"/cases/{cid}/files/{files['call_recording.mp3']}/transcript", "Timestamped transcript of an audio file")
        g("pipeline_status", "/cases/{case_id}/pipeline/status", f"/cases/{cid}/pipeline/status",
          "Pipeline status after a finished run")
        g("findings_list", "/cases/{case_id}/findings", f"/cases/{cid}/findings", "Every finding with citations")
        g("findings_contradictions", "/cases/{case_id}/findings", f"/cases/{cid}/findings?finding_type=contradiction",
          "Findings filtered by type")
        g("finding_get", "/cases/{case_id}/findings/{finding_id}", f"/cases/{cid}/findings/{contra['id']}",
          "One finding (a contradiction with two citations and an officer decision)")
        g("timeline", "/cases/{case_id}/timeline", f"/cases/{cid}/timeline", "Timeline, procedural events hidden")
        g("timeline_with_procedural", "/cases/{case_id}/timeline",
          f"/cases/{cid}/timeline?include_procedural=true", "Timeline including procedural events")
        g("correlation", "/cases/{case_id}/correlation", f"/cases/{cid}/correlation",
          "Contradictions, gaps and possible links")
        g("graph", "/cases/{case_id}/graph", f"/cases/{cid}/graph", "Graph nodes and edges")
        g("entities", "/cases/{case_id}/entities", f"/cases/{cid}/entities", "Merged entities and their links")

        # --- report and ask ---
        save("error_404_no_report", c.get(f"/cases/{cid}/report"), "get", "/cases/{case_id}/report",
             "Error: no report generated yet", expect=404)
        save("report_generate", c.post(f"/cases/{cid}/report"), "post", "/cases/{case_id}/report",
             "Generate a cited report (one uncited draft claim dropped)", expect=201)
        g("report", "/cases/{case_id}/report", f"/cases/{cid}/report", "Latest report with citations")
        md = c.get(f"/cases/{cid}/report/markdown")
        assert md.status_code == 200
        (OUT / "report_markdown.md").write_text(md.text, encoding="utf-8", newline="\n")
        for name, q in (("ask_answer_en", "When was the motorcycle last seen parked?"),
                        ("ask_answer_hi", "मोटरसाइकिल का नंबर क्या है?"),
                        ("ask_not_answerable", "What colour was the thief's shoes?")):
            save(name, c.post(f"/cases/{cid}/ask", json={"question": q}), "post", "/cases/{case_id}/ask",
                 f"Ask: {q}", expect=200)
        g("ask_history", "/cases/{case_id}/ask", f"/cases/{cid}/ask", "Questions and answers, oldest first")

        # --- demo snapshot: save the analysed case, list snapshots, load it as a new case ---
        import snapshot
        from db import SessionLocal

        with SessionLocal() as db:
            snapshot.export_case(db, cid, "market-road-demo")
        g("snapshots_list", "/snapshots", "/snapshots", "Saved snapshots, shaped like rows of the cases list")
        save("snapshot_load", c.post("/snapshots/load", json={"name": "market-road-demo", "reset": False}), "post",
             "/snapshots/load", "Load a snapshot as a new case (no Gemini call); integrity re-checked", expect=201)
        save("error_404_snapshot", c.post("/snapshots/load", json={"name": "no-such-snapshot"}), "post",
             "/snapshots/load", "Error: unknown snapshot", expect=404)

        save("verify_integrity", c.post(f"/cases/{cid}/verify-integrity"), "post", "/cases/{case_id}/verify-integrity",
             "Re-hash every original", expect=200)
        link = next(f for f in findings if f["finding_type"] == "link")
        save("finding_verify", c.post(f"/cases/{cid}/findings/{link['id']}/verify", params={"media": "false"}),
             "post", "/cases/{case_id}/findings/{finding_id}/verify", "Re-check one finding's citations (no API)",
             expect=200)

        # --- a second case: create, upload, clock offset, a run in progress (rate limited) ---
        r = c.post("/cases", json={"title": "Example case", "incident_date": "2026-12-10"})
        save("case_create", r, "post", "/cases", "Create a case", expect=201)
        cid2 = r.json()["id"]
        up = [("files", (n, (SAMPLE_DIR / n).read_bytes(), "application/octet-stream"))
              for n in ("witness_1_statement_en.txt", "call_recording.mp3")]
        r = c.post(f"/cases/{cid2}/files", files=up)
        save("files_upload", r, "post", "/cases/{case_id}/files", "Upload files (multipart, field 'files')",
             expect=201)
        f2 = {f["filename"]: f["id"] for f in r.json()}
        save("clock_offset", c.patch(f"/cases/{cid2}/files/{f2['call_recording.mp3']}/clock-offset",
                                     json={"clock_offset_seconds": -90}),
             "patch", "/cases/{case_id}/files/{file_id}/clock-offset", "Set a file's clock offset", expect=200)
        # A run that is in progress: stage rows created, one file rate limited (same code path as a real 429).
        with SessionLocal() as db:
            req = orchestrator.start_run(db, cid2)
        cb = orchestrator._status_callback(req.run_id, "extract", f2["call_recording.mp3"])
        cb("rate_limited", "rate limited, retrying in 12 s (attempt 2 of 6, HTTP 429 RESOURCE_EXHAUSTED)")
        g("pipeline_status_running", "/cases/{case_id}/pipeline/status", f"/cases/{cid2}/pipeline/status",
          "Pipeline status while running, with a rate-limited file")
        save("error_409_pipeline_running", c.post(f"/cases/{cid2}/pipeline/run"), "post",
             "/cases/{case_id}/pipeline/run", "Error: a run is already in progress", expect=409)
        orchestrator._running.discard(cid2)
        save("error_409_not_ready", c.post(f"/cases/{cid2}/ask", json={"question": "What happened?"}), "post",
             "/cases/{case_id}/ask", "Error: the case has not been analysed yet", expect=409)
        save("pipeline_run", c.post(f"/cases/{cid2}/pipeline/run", params={"force": "false"}), "post",
             "/cases/{case_id}/pipeline/run", "Start a run (202; then poll status)", expect=202)

        # --- errors ---
        save("error_404", c.get("/cases/doesnotexist"), "get", "/cases/{case_id}", "Error: unknown case",
             expect=404)
        save("error_409_duplicate", c.post(f"/cases/{cid2}/files", files=[up[0]]), "post", "/cases/{case_id}/files",
             "Error: same content already uploaded", expect=409)
        save("error_415", c.post(f"/cases/{cid2}/files", files=[("files", ("tool.exe", b"MZ", "x/y"))]), "post",
             "/cases/{case_id}/files", "Error: unsupported file type", expect=415)
        old = settings.max_upload_mb
        settings.max_upload_mb = 0
        try:
            save("error_413", c.post(f"/cases/{cid2}/files", files=[("files", ("big.txt", b"x" * 10, "text/plain"))]),
                 "post", "/cases/{case_id}/files", "Error: file too large (MAX_UPLOAD_MB)", expect=413)
        finally:
            settings.max_upload_mb = old
        save("error_422", c.post("/cases", json={"title": ""}), "post", "/cases", "Error: invalid request body",
             expect=422)
        save("error_400_empty_file", c.post(f"/cases/{cid2}/files", files=[("files", ("empty.txt", b"", "text/plain"))]),
             "post", "/cases/{case_id}/files", "Error: an empty (0-byte) file", expect=400)
        from storage import make_writable

        with SessionLocal() as db:
            from models import EvidenceFile

            gone = db.get(EvidenceFile, f2["witness_1_statement_en.txt"]).storage_path
        make_writable(Path(gone))
        Path(gone).unlink()
        save("error_410_file_missing", c.get(f"/cases/{cid2}/files/{f2['witness_1_statement_en.txt']}/content"),
             "get", "/cases/{case_id}/files/{file_id}/content", "Error: the stored original is missing", expect=410)
        save("error_400_wrong_file_type", c.get(f"/cases/{cid}/files/{files['cctv_market_road.mp4']}/transcript"),
             "get", "/cases/{case_id}/files/{file_id}/transcript", "Error: transcript of a non-audio file",
             expect=400)

    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                    newline="\n")
    print(f"Wrote {len(index)} examples to {OUT}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        import stat

        from db import engine

        engine.dispose()  # release the SQLite file

        def _retry(fn, path, _e):  # originals are stored read-only
            try:
                os.chmod(path, stat.S_IWRITE)
                fn(path)
            except OSError:
                pass

        shutil.rmtree(_TMP, onexc=_retry)
