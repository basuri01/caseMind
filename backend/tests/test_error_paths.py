"""Phase 7 error-handling review: every failure path ends in a clear error on the API and in the pipeline status,
never a silent failure or a run that stays 'running'."""
import io
import os
import stat
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors
from sqlalchemy import select

from agents import orchestrator
from config import Settings
from db import SessionLocal
from gemini_client import GeminiClient, GeminiError, _is_network_error
from models import EvidenceFile, PipelineStage

SAMPLE = Path(__file__).resolve().parents[2] / "sample_case"
DOCS = ["fir.pdf", "witness_1_statement_en.txt", "witness_2_shopkeeper_hi.txt", "inspection_report.txt"]


@pytest.fixture(autouse=True, params=["python", "adk"])
def orchestrator_mode(request, monkeypatch):
    """Phase 8: every error path here runs under both orchestrators; each pipeline run must be the chosen one."""
    from config import settings
    from models import AuditLog

    monkeypatch.setattr(settings, "orchestrator", request.param)
    with SessionLocal() as db:
        last = db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1)) or 0
    yield request.param
    with SessionLocal() as db:
        runs = db.scalars(select(AuditLog).where(AuditLog.id > last, AuditLog.action == "pipeline_complete")).all()
    assert all(a.details.get("orchestrator") == request.param for a in runs)


def _case(client, names=DOCS, extra=()):
    cid = client.post("/cases", json={"title": "Errors", "incident_date": "2026-12-10"}).json()["id"]
    files = [("files", (n, (SAMPLE / n).read_bytes(), "application/octet-stream")) for n in names]
    files += [("files", (n, data, "application/octet-stream")) for n, data in extra]
    r = client.post(f"/cases/{cid}/files", files=files)
    assert r.status_code == 201, r.text
    return cid


def _status(client, cid):
    return client.get(f"/cases/{cid}/pipeline/status").json()


def _by_name(st):
    return {f["filename"]: f for f in st["files"]}


class FailingModels:
    """SDK stand-in whose generate_content always raises the given error."""

    def __init__(self, exc):
        self.exc, self.calls = exc, 0

    def generate_content(self, **_kw):
        self.calls += 1
        raise self.exc


def _real_client(exc, **cfg):
    opts = dict(mock_gemini=False, gemini_api_key="k", gemini_model="m", gemini_model_heavy_raw="",
                gemini_max_retries=2, gemini_cache=False, gemini_interactive_max_retries=1)
    opts.update(cfg)
    models = FailingModels(exc)
    return GeminiClient(replace(Settings(), **opts), sdk_client=SimpleNamespace(models=models),
                        sleep=lambda s: None, usage_recorder=lambda m, o: None), models


def _run_with(client, cid, gclient):
    with SessionLocal() as db:
        req = orchestrator.start_run(db, cid)
    orchestrator.execute(req, gclient)
    return _status(client, cid)


# ---------------- Gemini down / 503, network loss, rate limit ----------------
@pytest.mark.parametrize("exc, words", [
    (errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}}),
     "temporary API error persisted"),
    (httpx.ConnectError("[Errno 11001] getaddrinfo failed"), "network error persisted"),
    (errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota"}}),
     "rate limit persisted"),
])
def test_gemini_unreachable_fails_fast_and_clearly(client, exc, words):
    cid = _case(client)
    gc, models = _real_client(exc)
    st = _run_with(client, cid, gc)
    assert st["running"] is False and st["status"] == "failed"
    files = _by_name(st)
    errs = [f["error_message"] for f in files.values()]
    assert all(f["processing_status"] == "failed" for f in files.values())
    assert sum(words in e and "not attempted" not in e for e in errs) == 1  # first file: retried, then the cause
    assert sum("not attempted" in e and "Check the internet connection" in e for e in errs) == len(DOCS) - 1
    assert models.calls == 3  # 1 + 2 retries, then the breaker: no further API attempts in this run
    stages = {s["stage"]: s for s in st["stages"] if s["stage"] != "extract"}
    assert all(s["status"] in ("done", "failed", "skipped") for s in stages.values())  # nothing left open


def test_http_timeout_is_set_and_timeouts_count_as_network_errors(monkeypatch):
    seen = {}

    class FakeGenai:
        def __init__(self, **kw):
            seen.update(kw)

    import google.genai

    monkeypatch.setattr(google.genai, "Client", FakeGenai)
    gc = GeminiClient(replace(Settings(), gemini_api_key="k", gemini_http_timeout=123))
    gc._client()
    assert seen["http_options"].timeout == 123_000  # milliseconds
    assert _is_network_error(httpx.ReadTimeout("read timed out"))
    assert _is_network_error(httpx.ConnectError("refused"))
    assert _is_network_error(TimeoutError())
    assert not _is_network_error(ValueError("x"))


def test_upload_network_error_is_retried_then_clear(tmp_path):
    from gemini_client import FileInput

    class Files:
        calls = 0

        def upload(self, **_kw):
            Files.calls += 1
            raise httpx.ConnectError("connection reset")

    gc = GeminiClient(replace(Settings(), mock_gemini=False, gemini_api_key="k", gemini_model="m",
                              gemini_max_retries=2), sdk_client=SimpleNamespace(files=Files()), sleep=lambda s: None,
                      usage_recorder=lambda m, o: None)
    p = tmp_path / "a.mp3"
    p.write_bytes(b"x")
    with pytest.raises(GeminiError) as ei:
        gc.upload_file(FileInput(path=p, mime_type="audio/mpeg"))
    assert Files.calls == 3 and ei.value.kind == "unavailable" and "Upload of a.mp3" in ei.value.message


def test_report_and_ask_fail_fast_with_502(client, monkeypatch):
    from scripts.seed import seed_sample
    import gemini_client

    cid = seed_sample(client, new=True)["case"]["id"]
    gc, models = _real_client(errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE",
                                                                 "message": "down"}}))
    monkeypatch.setattr(gemini_client, "get_client", lambda: gc)
    r = client.post(f"/cases/{cid}/report")
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_error"
    assert "persisted after 1 retries" in r.json()["error"]["message"]
    assert models.calls == 2  # GEMINI_INTERACTIVE_MAX_RETRIES=1 here: 1 attempt + 1 retry
    r = client.post(f"/cases/{cid}/ask", json={"question": "Where?"})
    assert r.status_code == 502 and models.calls == 4


def test_verify_media_failure_is_a_502_not_a_silent_200(client, monkeypatch):
    from scripts.seed import seed_sample
    import gemini_client

    cid = seed_sample(client)["case"]["id"]
    links = client.get(f"/cases/{cid}/correlation").json()["links"]
    media_link = next(l for l in links if any(c["file_type"] in ("video", "image") for c in l["citations"]))
    gc, _ = _real_client(errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}))
    monkeypatch.setattr(gemini_client, "get_client", lambda: gc)
    before = client.get(f"/cases/{cid}/findings/{media_link['id']}").json()
    r = client.post(f"/cases/{cid}/findings/{media_link['id']}/verify?media=true")
    assert r.status_code == 502 and "nothing was changed" in r.json()["error"]["message"]
    after = client.get(f"/cases/{cid}/findings/{media_link['id']}").json()
    assert [c["verification_status"] for c in after["citations"]] == \
           [c["verification_status"] for c in before["citations"]]


# ---------------- files: missing, modified, corrupt, empty, unsupported ----------------
def _stored(cid, name):
    with SessionLocal() as db:
        f = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == cid, EvidenceFile.filename == name)).one()
        return f.id, Path(f.storage_path)


def test_missing_and_modified_originals_are_not_analysed(client):
    cid = _case(client)
    fid, path = _stored(cid, "inspection_report.txt")
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    path.unlink()
    _, path2 = _stored(cid, "witness_1_statement_en.txt")
    os.chmod(path2, stat.S_IWRITE | stat.S_IREAD)
    path2.write_bytes(path2.read_bytes() + b"\ntampered")
    client.post(f"/cases/{cid}/pipeline/run")
    st = _status(client, cid)
    files = _by_name(st)
    assert st["status"] == "done_with_errors"
    assert "missing from evidence storage" in files["inspection_report.txt"]["error_message"]
    assert "no longer matches its SHA-256" in files["witness_1_statement_en.txt"]["error_message"]
    assert files["fir.pdf"]["processing_status"] == "done"
    r = client.get(f"/cases/{cid}/files/{fid}/content")
    assert r.status_code == 410 and r.json()["error"]["code"] == "file_missing"


def test_corrupt_pdf_fails_with_a_readable_message(client):
    cid = _case(client, names=["witness_1_statement_en.txt"], extra=[("broken.pdf", b"%PDF-1.4 not really a pdf")])
    client.post(f"/cases/{cid}/pipeline/run")
    files = _by_name(_status(client, cid))
    assert files["broken.pdf"]["processing_status"] == "failed"
    assert "could not be read as a PDF" in files["broken.pdf"]["error_message"]
    assert files["witness_1_statement_en.txt"]["processing_status"] == "done"


def test_empty_and_unsupported_uploads_are_rejected(client):
    cid = client.post("/cases", json={"title": "Uploads"}).json()["id"]
    r = client.post(f"/cases/{cid}/files", files=[("files", ("empty.txt", io.BytesIO(b""), "text/plain"))])
    assert r.status_code == 400 and r.json()["error"]["code"] == "empty_file"
    r = client.post(f"/cases/{cid}/files", files=[("files", ("x.exe", io.BytesIO(b"MZ"), "application/x"))])
    assert r.status_code == 415
    assert client.get(f"/cases/{cid}/files").json() == []


# ---------------- runs: twice, interrupted ----------------
def test_second_run_report_and_ask_during_a_run_get_409(client):
    cid = _case(client)
    with SessionLocal() as db:
        req = orchestrator.start_run(db, cid)
    try:
        r = client.post(f"/cases/{cid}/pipeline/run")
        assert r.status_code == 409 and r.json()["error"]["code"] == "pipeline_running"
        assert client.post(f"/cases/{cid}/report").json()["error"]["code"] == "pipeline_running"
        assert client.post(f"/cases/{cid}/ask", json={"question": "q"}).json()["error"]["code"] == "pipeline_running"
        assert _status(client, cid)["running"] is True
    finally:
        orchestrator.execute(req)
    assert _status(client, cid)["running"] is False


def test_interrupted_run_is_marked_failed_on_startup(client):
    cid = _case(client)
    with SessionLocal() as db:
        orchestrator.start_run(db, cid)
    with orchestrator._running_lock:  # simulate the server process stopping mid-run
        orchestrator._running.discard(cid)
    assert orchestrator.recover_interrupted_runs() >= 1
    st = _status(client, cid)
    assert st["running"] is False and st["status"] == "failed"
    assert all(s["status"] == "failed" and "server stopped" in s["error"] for s in st["stages"])
    assert all(f["processing_status"] == "failed" for f in st["files"])
    assert any(a["action"] == "pipeline_interrupted" for a in client.get(f"/cases/{cid}/audit").json())
    with SessionLocal() as db:  # nothing open remains anywhere
        assert not db.scalars(select(PipelineStage).where(PipelineStage.status.in_(orchestrator.OPEN_STAGE))).all()


def test_a_stalled_call_hits_the_hard_deadline_and_is_retried(monkeypatch):
    import threading

    import gemini_client as gcm
    from pydantic import BaseModel

    class Ping(BaseModel):
        ok: bool

    release = threading.Event()

    class Stalls:
        calls = 0

        def generate_content(self, **_kw):
            Stalls.calls += 1
            if Stalls.calls == 1:
                release.wait(10)  # a connection that never answers
                raise RuntimeError("late")
            return SimpleNamespace(text='{"ok": true}', candidates=[])

    monkeypatch.setattr(gcm, "DEADLINE_MARGIN", 0.0)
    statuses = []
    gc = GeminiClient(replace(Settings(), mock_gemini=False, gemini_api_key="k", gemini_model="m", gemini_cache=False,
                              gemini_http_timeout=1, gemini_max_retries=2),
                      sdk_client=SimpleNamespace(models=Stalls()), sleep=lambda s: None, usage_recorder=lambda m, o: None)
    try:
        r = gc.generate_structured(agent="healthcheck", schema=Ping, prompt="p",
                                   on_status=lambda s, m: statuses.append(m))
    finally:
        release.set()
    assert r.ok and Stalls.calls == 2
    assert "TimeoutError" in statuses[0] and "retrying" in statuses[0]
