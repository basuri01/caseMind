"""Phase 8: the Google ADK orchestrator (ORCHESTRATOR=adk) must give exactly the results of the plain Python one.

Parity is checked on the full 7-file sample case: findings, citations, verification statuses, entities, relations,
stage and file statuses/messages, Gemini calls made, cache use, force re-runs, officer decisions carried over,
rate-limit status messages and the crash guard. The error-path suite (test_error_paths.py) also runs under both.
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from agents import orchestrator
from config import Settings, settings
from db import SessionLocal
from gemini_client import GeminiClient
from models import AuditLog, Entity, EntityLink, EvidenceFile, Finding, PipelineStage
from scripts.seed import SAMPLE_DIR, SAMPLE_FILES, SAMPLE_INCIDENT_DATE

MODES = ("python", "adk")
HEX = re.compile(r"\b[0-9a-f]{32}\b")


# ---------------- helpers ----------------
def _new_case(client) -> str:
    cid = client.post("/cases", json={"title": "ADK parity", "incident_date": SAMPLE_INCIDENT_DATE,
                                      "timezone": "Asia/Kolkata"}).json()["id"]
    files = [("files", (n, (SAMPLE_DIR / n).read_bytes(), "application/octet-stream")) for n in SAMPLE_FILES]
    assert client.post(f"/cases/{cid}/files", files=files).status_code == 201
    return cid


def _run(monkeypatch, cid: str, mode: str, gclient=None, *, force: bool = False) -> str:
    monkeypatch.setattr(settings, "orchestrator", mode)
    with SessionLocal() as db:
        req = orchestrator.start_run(db, cid, force=force)
    orchestrator.execute(req, gclient)
    assert not orchestrator.is_running(cid)
    return req.run_id


def _norm(value) -> str:
    """JSON text with every 32-hex id replaced, so two cases can be compared."""
    return HEX.sub("<id>", json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


def _results(cid: str, run_id: str) -> dict:
    with SessionLocal() as db:
        names = {f.id: f.filename for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == cid))}
        findings = db.scalars(select(Finding).where(Finding.case_id == cid)
                              .options(selectinload(Finding.citations))).all()
        ents = {e.id: e for e in db.scalars(select(Entity).where(Entity.case_id == cid))}
        out_findings = sorted(
            _norm({"type": f.finding_type, "by": f.produced_by, "text": f.text, "kind": f.kind,
                   "confidence": f.confidence, "verification": f.verification_status,
                   "decision": f.officer_decision, "event_time": f.event_time,
                   "approx": f.time_approximate, "media_offset": f.media_offset_seconds,
                   "entity": ents[f.extra["entity_id"]].name if (f.extra or {}).get("entity_id") else None,
                   "extra": {k: v for k, v in (f.extra or {}).items() if k not in ("entity_id", "decision_from")},
                   "citations": [{"file": names[c.file_id], "location": c.location, "snippet": c.quoted_snippet,
                                  "verification": c.verification_status, "note": c.verification_note}
                                 for c in f.citations]})
            for f in findings)
        out_entities = sorted(_norm({"name": e.name, "type": e.entity_type}) for e in ents.values())
        out_links = sorted(_norm({"from": ents[l.entity_id].name,
                                  "to": ents[l.target_entity_id].name if l.target_entity_id else None,
                                  "file": names.get(l.target_file_id), "relation": l.relation})
                           for l in db.scalars(select(EntityLink).where(EntityLink.case_id == cid)))
        stages = sorted(_norm({"stage": s.stage, "file": names.get(s.file_id), "status": s.status,
                               "message": s.message, "error": s.error})
                        for s in db.scalars(select(PipelineStage).where(PipelineStage.run_id == run_id)))
        files = sorted(_norm({"file": f.filename, "status": f.processing_status, "message": f.status_message,
                              "error": f.error_message})
                       for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == cid)))
        complete = db.scalars(select(AuditLog).where(AuditLog.case_id == cid, AuditLog.action == "pipeline_complete")
                              .order_by(AuditLog.id.desc())).first()
    return {"findings": out_findings, "entities": out_entities, "links": out_links, "stages": stages,
            "files": files, "orchestrator": complete.details.get("orchestrator")}


def _without_orchestrator(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "orchestrator"}


@pytest.fixture()
def mock_calls(monkeypatch):
    """Every Gemini call the agents make in mock mode, as (agent, mock_key)."""
    calls: list[tuple[str, str | None]] = []
    original = GeminiClient._mock_response

    def spy(self, agent, schema, mock_key):
        calls.append((agent, mock_key))
        return original(self, agent, schema, mock_key)

    monkeypatch.setattr(GeminiClient, "_mock_response", spy)
    return calls


@pytest.fixture()
def no_network(monkeypatch):
    """Fail loudly if anything (ADK included) opens a socket or calls the Gemini SDK."""
    import google.genai.models as gm

    def refuse(*_a, **_k):
        raise AssertionError("network or Gemini SDK call during an offline run")

    real_connect = socket.socket.connect

    def local_only(sock, address):  # asyncio's event loop on Windows connects a loopback socket pair
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            refuse()
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setattr(gm.Models, "generate_content", refuse)
    monkeypatch.setattr(gm.AsyncModels, "generate_content", refuse)


# ---------------- parity ----------------
def test_both_orchestrators_give_identical_results(client, monkeypatch, mock_calls, no_network):
    results, calls = {}, {}
    for mode in MODES:
        mock_calls.clear()
        cid = _new_case(client)
        results[mode] = _results(cid, _run(monkeypatch, cid, mode))
        calls[mode] = sorted(mock_calls, key=str)
    py, adk = results["python"], results["adk"]
    assert py["orchestrator"] == "python" and adk["orchestrator"] == "adk"
    assert len(py["findings"]) > 50 and len(py["entities"]) > 10
    assert any('"type": "contradiction"' in f for f in py["findings"])
    assert all('"status": "done"' in s for s in py["stages"])
    assert _without_orchestrator(adk) == _without_orchestrator(py)
    assert calls["adk"] == calls["python"]  # orchestration adds no model calls
    assert len(calls["python"]) == len(SAMPLE_FILES) + 3  # one per file + entities, correlation, verification(video)


def test_adk_runs_the_stages_as_a_graph_in_order(client, monkeypatch):
    from agents import adk_orchestrator

    seen = {}
    original = adk_orchestrator.run_stages

    def spy(req, gclient, file_ids):
        seen["workflow"] = adk_orchestrator.build_workflow(req, gclient, file_ids)
        seen["finished"] = original(req, gclient, file_ids)
        return seen["finished"]

    monkeypatch.setattr(adk_orchestrator, "run_stages", spy)
    cid = _new_case(client)
    _run(monkeypatch, cid, "adk")
    finished = seen["finished"]
    n = len(SAMPLE_FILES)
    assert len(finished) == n + 4
    assert all(x.startswith("extract_") for x in finished[:n])
    assert finished[n:] == list(orchestrator.POST_STAGES)
    wf = seen["workflow"]
    assert type(wf).__name__ == "Workflow" and wf.max_concurrency == settings.gemini_concurrency
    from google.adk.agents import LlmAgent

    assert not any(isinstance(node, LlmAgent) for node in wf.graph.nodes)  # no model-driven agents anywhere


@pytest.mark.parametrize("workers", [1, 2])
def test_adk_respects_gemini_concurrency(client, monkeypatch, workers):
    active, peak, lock = [0], [0], threading.Lock()
    original = orchestrator._process_file

    def slow(req, fid, gclient):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        try:
            original(req, fid, gclient)
        finally:
            with lock:
                active[0] -= 1

    monkeypatch.setattr(orchestrator, "_process_file", slow)
    monkeypatch.setattr(settings, "gemini_concurrency", workers)
    cid = _new_case(client)
    run_id = _run(monkeypatch, cid, "adk")
    assert peak[0] == workers
    assert all('"status": "done"' in s for s in _results(cid, run_id)["stages"])


def test_case_without_files_runs_the_post_stages(client, monkeypatch):
    out = {}
    for mode in MODES:
        cid = client.post("/cases", json={"title": "Empty"}).json()["id"]
        out[mode] = _without_orchestrator(_results(cid, _run(monkeypatch, cid, mode)))
    assert out["adk"] == out["python"]
    assert len(out["python"]["stages"]) == len(orchestrator.POST_STAGES)


# ---------------- cache, force, officer decisions ----------------
class CachedMockClient(GeminiClient):
    """A 'real mode' client (so the disk cache, force and breaker code all run) whose API call is replaced by the
    canned mock response: no network. `calls` lists the agents that reached the API."""

    def __init__(self, cache_root: Path):
        cfg = replace(Settings(), mock_gemini=False, gemini_api_key="test", gemini_model="m",
                      gemini_model_heavy_raw="", gemini_cache=True, storage_dir=cache_root)
        super().__init__(cfg, usage_recorder=lambda m, o: None)
        self.calls: list[str] = []
        self._key = threading.local()

    def generate_structured(self, **kw):
        self._key.value = kw.get("mock_key")
        return super().generate_structured(**kw)

    def _generate_uncached(self, *, agent, schema, **_kw):
        self.calls.append(agent)
        return self._mock_response(agent, schema, self._key.value)


def test_cache_and_force_behave_the_same_under_adk(client, monkeypatch, tmp_path, no_network):
    gc = CachedMockClient(tmp_path)
    cid_py = _new_case(client)
    py = _results(cid_py, _run(monkeypatch, cid_py, "python", gc))
    first = len(gc.calls)
    assert first == len(SAMPLE_FILES) + 3

    gc.calls.clear()  # same evidence in a new case under ADK: everything from the cache
    cid_adk = _new_case(client)
    adk = _results(cid_adk, _run(monkeypatch, cid_adk, "adk", gc))
    assert gc.calls == []
    assert _without_orchestrator(adk) == _without_orchestrator(py)

    gc.calls.clear()  # force=True bypasses the cache read in both modes
    _run(monkeypatch, cid_adk, "adk", gc, force=True)
    assert len(gc.calls) == first
    gc.calls.clear()
    _run(monkeypatch, cid_py, "python", gc, force=True)
    assert len(gc.calls) == first


def test_officer_decisions_are_carried_over_the_same_way(client, monkeypatch):
    out = {}
    for mode in MODES:
        cid = _new_case(client)
        _run(monkeypatch, cid, mode)
        fs = client.get(f"/cases/{cid}/findings").json()
        event = next(f for f in fs if f["finding_type"] == "event")
        contradiction = next(f for f in fs if f["finding_type"] == "contradiction")
        for f, d in ((event, "approved"), (contradiction, "rejected")):
            r = client.post(f"/cases/{cid}/findings/{f['id']}/decision", json={"decision": d})
            assert r.status_code == 200
        run_id = _run(monkeypatch, cid, mode)  # re-run: findings replaced, decisions carried over
        res = _results(cid, run_id)
        assert sum('"decision": "approved"' in f for f in res["findings"]) == 1
        assert sum('"decision": "rejected"' in f for f in res["findings"]) == 1
        assert sum("officer decisions carried over" in s for s in res["stages"]) == 2  # one file + correlation
        out[mode] = _without_orchestrator(res)
    assert out["adk"] == out["python"]


# ---------------- rate-limit status, crash guard ----------------
class RateLimitedFirst(GeminiClient):
    """Mock client that reports 'rate limited, retrying' once per call and records what the DB shows right then."""

    def __init__(self):
        super().__init__(replace(Settings(), mock_gemini=True))
        self.seen: list[str] = []

    def generate_structured(self, **kw):
        cb = kw.get("on_status")
        if cb:
            cb("rate_limited", "Rate limited (HTTP 429 RESOURCE_EXHAUSTED); retrying in 4 s")
            with SessionLocal() as db:
                for s in db.scalars(select(PipelineStage).where(PipelineStage.status == "rate_limited")):
                    f = db.get(EvidenceFile, s.file_id) if s.file_id else None
                    self.seen.append(_norm([s.stage, s.status, f.filename if f else None, s.message,
                                            f.processing_status if f else None]))
        return super().generate_structured(**kw)


def test_rate_limit_status_is_recorded_the_same_way(client, monkeypatch):
    seen = {}
    for mode in MODES:
        gc = RateLimitedFirst()
        cid = _new_case(client)
        res = _results(cid, _run(monkeypatch, cid, mode, gc))
        assert all('"status": "done"' in s for s in res["stages"])  # status moves on after the retry
        seen[mode] = sorted(gc.seen)
    assert len(seen["python"]) == len(SAMPLE_FILES) + 3
    assert all("retrying in 4 s" in s and "rate_limited" in s for s in seen["python"])
    assert seen["adk"] == seen["python"]


@pytest.mark.parametrize("broken", ["_run_correlation", "_process_file"])
def test_a_crashing_stage_is_caught_the_same_way(client, monkeypatch, broken):
    out = {}
    original = getattr(orchestrator, broken)
    for mode in MODES:
        if broken == "_process_file":  # one file's stage function blows up outside its own error handling
            def crash(req, fid, gclient, _orig=original):
                with SessionLocal() as db:
                    if db.get(EvidenceFile, fid).filename == "inspection_report.txt":
                        raise RuntimeError("boom")
                return _orig(req, fid, gclient)
        else:
            def crash(*_a, **_k):
                raise RuntimeError("boom")
        monkeypatch.setattr(orchestrator, broken, crash)
        monkeypatch.setattr(settings, "gemini_concurrency", 1)
        cid = _new_case(client)
        run_id = _run(monkeypatch, cid, mode)
        st = client.get(f"/cases/{cid}/pipeline/status").json()
        assert st["running"] is False and st["status"] in ("failed", "done_with_errors")
        assert all(s["status"] in ("done", "failed", "skipped") for s in st["stages"])  # nothing left open
        assert any("Pipeline crashed: RuntimeError: boom" in (s["error"] or "") for s in st["stages"])
        out[mode] = _results(cid, run_id)
        monkeypatch.setattr(orchestrator, broken, original)
    assert out["adk"]["orchestrator"] == "adk"
    if broken == "_run_correlation":
        assert _without_orchestrator(out["adk"]) == _without_orchestrator(out["python"])
    else:
        # A crash escaping _process_file (its own catch-all failing) ends the run in both modes. Timing differs:
        # the thread pool still finishes a file a worker had already picked up, the ADK workflow stops at once.
        # Either way nothing is left open and every unfinished row says why.
        for mode in MODES:
            assert any('"file": "inspection_report.txt"' in s and "Pipeline crashed" in s
                       for s in out[mode]["stages"])


# ---------------- switching, fallback, lazy import ----------------
def test_status_shows_the_active_orchestrator(client, monkeypatch):
    monkeypatch.setattr(settings, "orchestrator", "python")
    st = client.get("/system/status").json()
    assert st["orchestrator"] == "python" and "Plain Python" in st["orchestrator_detail"]
    monkeypatch.setattr(settings, "orchestrator", "adk")
    st = client.get("/system/status").json()
    assert st["orchestrator"] == "adk" and st["orchestrator_detail"].startswith("Google ADK 2.")


def test_adk_unavailable_falls_back_to_python(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "agents.adk_orchestrator", None)  # import now raises ImportError
    monkeypatch.setattr(settings, "orchestrator", "adk")
    st = client.get("/system/status").json()
    assert st["orchestrator"] == "python" and "google-adk could not be imported" in st["orchestrator_detail"]
    cid = _new_case(client)
    res = _results(cid, _run(monkeypatch, cid, "adk"))
    assert res["orchestrator"] == "python" and all('"status": "done"' in s for s in res["stages"])
    monkeypatch.setattr(settings, "orchestrator", "sideways")
    assert client.get("/system/status").json()["orchestrator"] == "python"


def test_adk_is_not_imported_in_python_mode(tmp_path):
    code = (
        "import sys\n"
        "from fastapi.testclient import TestClient\n"
        "from main import app\n"
        "from scripts.seed import seed_sample\n"
        "with TestClient(app) as c:\n"
        "    assert c.get('/system/status').json()['orchestrator'] == 'python'\n"
        "    assert seed_sample(c, new=True)['status']['status'] == 'done'\n"
        "print('google.adk' in sys.modules)\n"
    )
    env = {**os.environ, "ORCHESTRATOR": "python", "MOCK_GEMINI": "true",
           "DATABASE_URL": f"sqlite:///{(tmp_path / 'lazy.db').as_posix()}", "STORAGE_DIR": str(tmp_path / "s")}
    backend = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-c", code], cwd=backend, env=env, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    assert r.stdout.strip().splitlines()[-1] == "False"
