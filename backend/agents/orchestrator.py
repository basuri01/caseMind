"""Orchestrator: runs the pipeline for a case and tracks status per file and per stage.

Stages: extract (one per file: document, image, audio or video agent) -> entities -> timeline (code) ->
correlation (contradictions, gaps, possible links) -> verification (re-checks their citations).
Files are processed with at most GEMINI_CONCURRENCY at a time. One file failing never stops the others;
every failure is stored on the file and the stage with a readable message.
Re-runs reuse the Gemini disk cache unless force=True. Officer decisions on findings that come back
unchanged (same type, text and location) are carried over.

Two interchangeable ways to sequence the stages (ORCHESTRATOR in .env): "python" (default; a thread pool for the
files, then plain calls) and "adk" (agents/adk_orchestrator.py: the same stage functions as custom agents in a
Google ADK Workflow graph). Everything else (stage rows, status callbacks, the run's Gemini breaker, the crash
guard, the final audit entry) is shared here, so both produce the same results.
"""
from __future__ import annotations

import importlib
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from agents import audio, correlation, document, entity, image, timeline, verification, video
from audit import log_event
from config import settings
from db import SessionLocal, utcnow
from gemini_client import GeminiClient, GeminiError, get_client
from models import Case, Entity, EntityLink, EvidenceFile, Finding, FindingCitation, PipelineStage, new_id
from storage import check_integrity, processed_path
from textsource import UnreadableFile

log = logging.getLogger("casemind.orchestrator")

POST_STAGES = ("entities", "timeline", "correlation", "verification")
DERIVED_TYPES = ("contradiction", "gap", "link")
EXTRACTION_AGENTS = {"document": "document", "image": "image", "audio": "audio", "video": "video"}

_running: set[str] = set()
_running_lock = threading.Lock()


class PipelineBusy(Exception):
    pass


@dataclass
class RunRequest:
    case_id: str
    run_id: str
    force: bool


def is_running(case_id: str) -> bool:
    with _running_lock:
        return case_id in _running


def start_run(db: Session, case_id: str, *, force: bool = False) -> RunRequest:
    """Create stage rows and mark files queued. Call execute() (e.g. in a background task) afterwards."""
    with _running_lock:
        if case_id in _running:
            raise PipelineBusy(f"A pipeline run is already in progress for case {case_id}")
        _running.add(case_id)
    try:
        run_id = new_id()
        files = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)
                           .order_by(EvidenceFile.uploaded_at)).all()
        for f in files:
            db.add(PipelineStage(case_id=case_id, run_id=run_id, stage="extract", file_id=f.id, status="pending"))
            f.processing_status = "queued"
            f.status_message = None
            f.error_message = None
        for stage in POST_STAGES:
            db.add(PipelineStage(case_id=case_id, run_id=run_id, stage=stage, status="pending"))
        log_event(db, "pipeline_run", case_id=case_id, target_type="case", target_id=case_id,
                  details={"run_id": run_id, "force": force, "files": len(files)}, commit=False)
        db.commit()
        return RunRequest(case_id=case_id, run_id=run_id, force=force)
    except Exception:
        with _running_lock:
            _running.discard(case_id)
        raise


ORCHESTRATORS = ("python", "adk")


def orchestrator_mode() -> tuple[str, str]:
    """(active orchestrator, one-line description). ADK is imported only when ORCHESTRATOR=adk; if it cannot be
    imported (or the value is unknown) the plain Python orchestrator runs and the description says why."""
    wanted = settings.orchestrator
    if wanted == "adk":
        try:
            adk_orchestrator = importlib.import_module("agents.adk_orchestrator")
        except ImportError as e:
            return "python", (f"ORCHESTRATOR=adk, but google-adk could not be imported ({e}); "
                              "using the plain Python orchestrator")
        return "adk", adk_orchestrator.describe()
    if wanted != "python":
        return "python", f"Unknown ORCHESTRATOR={wanted!r} (use python or adk); using the plain Python orchestrator"
    return "python", "Plain Python: a thread pool extracts the files, then the stages run in order"


def post_stage_steps(req: RunRequest, client: GeminiClient) -> list[tuple[str, Callable[[], None]]]:
    """The stages after extraction, in order, as (name, step). Both orchestrators run exactly these."""
    steps = [("entities", lambda: _run_entities(req, client)),
             ("timeline", lambda: _run_timeline(req)),
             ("correlation", lambda: _run_correlation(req, client)),
             ("verification", lambda: _run_verification(req, client))]
    assert tuple(n for n, _ in steps) == POST_STAGES
    return steps


def _run_stages_python(req: RunRequest, client: GeminiClient, file_ids: list[str]) -> None:
    workers = max(1, settings.gemini_concurrency)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="extract") as pool:
        list(pool.map(lambda fid: _process_file(req, fid, client), file_ids))
    for _, step in post_stage_steps(req, client):
        step()


def execute(req: RunRequest, client: GeminiClient | None = None) -> None:
    """Run all stages. Never raises: errors are recorded on stages/files."""
    client = client or get_client()
    if hasattr(client, "for_run"):  # stop calling Gemini for the rest of the run once it is unreachable
        client = client.for_run()
    mode, detail = orchestrator_mode()
    if mode != settings.orchestrator:
        log.warning(detail)
    try:
        with SessionLocal() as db:
            file_ids = [s.file_id for s in db.scalars(select(PipelineStage).where(
                PipelineStage.run_id == req.run_id, PipelineStage.stage == "extract"))]
        if mode == "adk":
            importlib.import_module("agents.adk_orchestrator").run_stages(req, client, file_ids)
        else:
            _run_stages_python(req, client, file_ids)
    except Exception as e:  # pragma: no cover - last-resort guard
        log.exception("Pipeline run %s crashed", req.run_id)
        with SessionLocal() as db:
            _fail_open_rows(db, req.case_id, req.run_id, f"Pipeline crashed: {type(e).__name__}: {e}")
            db.commit()
    finally:
        with SessionLocal() as db:
            stages = db.scalars(select(PipelineStage).where(PipelineStage.run_id == req.run_id)).all()
            summary = {s: sum(1 for x in stages if x.status == s) for s in ("done", "failed", "skipped")}
            log_event(db, "pipeline_complete", case_id=req.case_id, target_type="case", target_id=req.case_id,
                      details={"run_id": req.run_id, "orchestrator": mode, **summary}, actor="system")
        with _running_lock:
            _running.discard(req.case_id)


OPEN_STAGE = ("pending", "running", "rate_limited")
OPEN_FILE = ("queued", "processing", "rate_limited")
INTERRUPTED = "Interrupted: the server stopped during this run. Run the analysis again."


def _fail_open_rows(db: Session, case_id: str, run_id: str | None, message: str) -> int:
    """Mark a run's unfinished stages, and the case's files still waiting in it, as failed. Caller commits."""
    q = select(PipelineStage).where(PipelineStage.case_id == case_id, PipelineStage.status.in_(OPEN_STAGE))
    if run_id:
        q = q.where(PipelineStage.run_id == run_id)
    n = 0
    for st in db.scalars(q):
        st.status, st.error, st.finished_at = "failed", message, utcnow()
        n += 1
    for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id,
                                                   EvidenceFile.processing_status.in_(OPEN_FILE))):
        f.processing_status, f.error_message, f.status_message = "failed", message, None
    return n


def recover_interrupted_runs() -> int:
    """At startup: no run can be in progress, so stage rows still open belong to a run the server never finished
    (stopped or crashed). Mark them failed with a clear message so no case shows 'running' forever."""
    with SessionLocal() as db:
        case_ids = set(db.scalars(select(PipelineStage.case_id).where(PipelineStage.status.in_(OPEN_STAGE))))
        case_ids |= set(db.scalars(select(EvidenceFile.case_id).where(EvidenceFile.processing_status.in_(OPEN_FILE))))
        n = 0
        for cid in case_ids:
            if is_running(cid):
                continue
            n += _fail_open_rows(db, cid, None, INTERRUPTED)
            log_event(db, "pipeline_interrupted", case_id=cid, target_type="case", target_id=cid,
                      details={"message": INTERRUPTED}, actor="system", commit=False)
        db.commit()
    if case_ids:
        log.warning("Marked interrupted pipeline runs as failed for %d case(s)", len(case_ids))
    return len(case_ids)


# ---------------- stage helpers ----------------
def _stage(db: Session, run_id: str, stage: str, file_id: str | None = None) -> PipelineStage:
    q = select(PipelineStage).where(PipelineStage.run_id == run_id, PipelineStage.stage == stage)
    q = q.where(PipelineStage.file_id == file_id) if file_id else q.where(PipelineStage.file_id.is_(None))
    return db.scalars(q).one()


def _status_callback(run_id: str, stage: str, file_id: str | None):
    """Gemini wrapper status -> DB, so the UI can show 'rate limited, retrying'."""

    def cb(status: str, message: str) -> None:
        try:
            with SessionLocal() as db:
                st = _stage(db, run_id, stage, file_id)
                st.status = "rate_limited" if status == "rate_limited" else "running"
                st.message = message
                if file_id:
                    f = db.get(EvidenceFile, file_id)
                    f.processing_status = "rate_limited" if status == "rate_limited" else "processing"
                    f.status_message = message
                db.commit()
        except Exception:  # status updates must not break the call itself
            log.exception("Could not record status update")

    return cb


def _decision_key(f: Finding) -> tuple:
    loc = f.citations[0].location if f.citations else ""
    return f.finding_type, re.sub(r"\s+", " ", f.text.strip().casefold()), loc


def _decisions_of(old: list[Finding]) -> dict[tuple, tuple[str, str]]:
    """key -> (decision, id of the finding it was made on) for findings the officer decided."""
    return {_decision_key(o): (o.officer_decision, (o.extra or {}).get("decision_from") or o.id)
            for o in old if o.officer_decision != "pending"}


def _carry_decision(nf: Finding, decisions: dict[tuple, tuple[str, str]]) -> bool:
    d = decisions.get(_decision_key(nf))
    if not d:
        return False
    nf.officer_decision = d[0]
    nf.extra = {**(nf.extra or {}), "decision_from": d[1]}  # audit entries are on the original id
    return True


def _process_file(req: RunRequest, file_id: str, client: GeminiClient) -> None:
    with SessionLocal() as db:
        f = db.get(EvidenceFile, file_id)
        st = _stage(db, req.run_id, "extract", file_id)
        agent_name = EXTRACTION_AGENTS.get(f.type)
        if agent_name is None:
            st.status, st.message, st.finished_at = "skipped", f"No agent for {f.type} files", utcnow()
            f.processing_status, f.status_message = "skipped", st.message
            db.commit()
            return
        st.status, st.started_at, st.message = "running", utcnow(), f"{agent_name} agent reading {f.filename}"
        f.processing_status, f.status_message = "processing", st.message
        db.commit()

        # Never analyse evidence that is gone or no longer matches the hash taken at upload.
        integrity = check_integrity(f.id, f.filename, f.storage_path, f.sha256_hash)
        if integrity.status != "ok":
            _fail(db, f, req.run_id, file_id,
                  "The original file is missing from evidence storage, so it was not analysed. Restore it or upload it again."
                  if integrity.status == "missing" else
                  f"Original file no longer matches its SHA-256 from upload (expected {f.sha256_hash[:12]}..., now "
                  f"{(integrity.actual or '')[:12]}...); it was not analysed. Check the evidence store.")
            return

        cb = _status_callback(req.run_id, "extract", file_id)
        try:
            if agent_name == "document":
                ex = document.run(f, client, settings.processed_dir, force=req.force, on_status=cb)
                src = document.load_source(f, settings.processed_dir)
                new_findings = document.to_findings(req.case_id, f, ex, src)
                dump = document.checked_dump(ex, src)
            elif agent_name == "audio":
                ex = audio.run(f, client, force=req.force, on_status=cb)
                new_findings, dump = audio.to_findings(req.case_id, f, ex), audio.checked_dump(ex)
            elif agent_name == "video":
                ex = video.run(f, client, force=req.force, on_status=cb)
                new_findings, dump = video.to_findings(req.case_id, f, ex), video.checked_dump(ex)
            else:
                ex = image.run(f, client, force=req.force, on_status=cb)
                new_findings, dump = image.to_findings(req.case_id, f, ex), ex.model_dump(mode="json")
            out = processed_path(settings.processed_dir, req.case_id, f.id, f"{agent_name}.json")
            out.write_text(json.dumps(dump, ensure_ascii=False, indent=2), encoding="utf-8")
            f.processed_path = str(out)
        except GeminiError as e:
            _fail(db, f, req.run_id, file_id, e.message)
            return
        except UnreadableFile as e:
            _fail(db, f, req.run_id, file_id, str(e))
            return
        except Exception as e:
            log.exception("Extraction failed for %s", f.filename)
            _fail(db, f, req.run_id, file_id, f"{agent_name} agent error: {type(e).__name__}: {e}")
            return

        # Replace this file's previous findings from this agent, carrying over officer decisions.
        old = db.scalars(
            select(Finding).join(FindingCitation).where(
                Finding.case_id == req.case_id, Finding.produced_by == agent_name, FindingCitation.file_id == f.id
            ).options(selectinload(Finding.citations))
        ).unique().all()
        decisions = _decisions_of(old)
        for o in old:
            db.delete(o)
        db.flush()
        carried = sum(_carry_decision(nf, decisions) for nf in new_findings)
        db.add_all(new_findings)
        st = _stage(db, req.run_id, "extract", file_id)
        st.status, st.finished_at = "done", utcnow()
        st.message = (f"{len(new_findings)} findings" + (f", {carried} officer decisions carried over" if carried else ""))
        f.processing_status, f.status_message, f.error_message = "done", st.message, None
        db.commit()


def _fail(db: Session, f: EvidenceFile, run_id: str, file_id: str, message: str) -> None:
    db.rollback()
    st = _stage(db, run_id, "extract", file_id)
    st.status, st.error, st.finished_at = "failed", message, utcnow()
    f = db.get(EvidenceFile, file_id)
    f.processing_status, f.error_message, f.status_message = "failed", message, None
    db.commit()
    log.error("File %s failed: %s", f.filename, message)


def _run_entities(req: RunRequest, client: GeminiClient) -> None:
    with SessionLocal() as db:
        st = _stage(db, req.run_id, "entities")
        st.status, st.started_at, st.message = "running", utcnow(), "Merging entities across files"
        db.commit()
        try:
            findings = db.scalars(
                select(Finding).where(Finding.case_id == req.case_id, Finding.finding_type == "entity")
                .options(selectinload(Finding.citations))
            ).all()
            files = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == req.case_id)).all()
            filenames = {f.id: f.filename for f in files}
            ents, links, f2e = entity.run(req.case_id, list(findings), filenames, client, force=req.force,
                                          on_status=_status_callback(req.run_id, "entities", None),
                                          texts=_source_texts(req.case_id, files))
            db.execute(delete(EntityLink).where(EntityLink.case_id == req.case_id))
            db.execute(delete(Entity).where(Entity.case_id == req.case_id))
            db.add_all(ents)
            db.flush()
            db.add_all(links)
            for fnd in findings:
                if fnd.id in f2e:
                    fnd.extra = {**(fnd.extra or {}), "entity_id": f2e[fnd.id]}
            st = _stage(db, req.run_id, "entities")
            st.status, st.finished_at = "done", utcnow()
            st.message = f"{len(findings)} mentions -> {len(ents)} entities, " \
                         f"{sum(1 for l in links if l.target_entity_id)} relations"
            db.commit()
        except GeminiError as e:
            _stage_fail(db, req.run_id, "entities", e.message)
        except Exception as e:
            log.exception("Entity stage failed")
            _stage_fail(db, req.run_id, "entities", f"entity agent error: {type(e).__name__}: {e}")


def _stage_fail(db: Session, run_id: str, stage: str, message: str) -> None:
    db.rollback()
    st = _stage(db, run_id, stage)
    st.status, st.error, st.finished_at = "failed", message, utcnow()
    db.commit()
    log.error("Stage %s failed: %s", stage, message)


def _source_texts(case_id: str, files: list[EvidenceFile]) -> dict[str, str]:
    """file_id -> the text the agents read (document text, audio transcript), for code rules over sources."""
    from textsource import SourceText

    out: dict[str, str] = {}
    for f in files:
        try:
            doc = processed_path(settings.processed_dir, case_id, f.id, "text.json")
            aud = processed_path(settings.processed_dir, case_id, f.id, "audio.json")
            if doc.exists():
                out[f.id] = SourceText.from_json(doc.read_text(encoding="utf-8")).full_text()
            elif aud.exists():
                data = json.loads(aud.read_text(encoding="utf-8"))
                out[f.id] = "\n".join(seg.get("text", "") for seg in data.get("transcript", []))
        except Exception:  # a missing or old processed file only disables the rule for that file
            log.exception("Could not read processed text of %s", f.filename)
    return out


# ---------------- timeline, correlation, verification ----------------
def _case_events(db: Session, case_id: str) -> list[Finding]:
    return list(db.scalars(select(Finding).where(Finding.case_id == case_id, Finding.finding_type == "event")
                           .options(selectinload(Finding.citations))).all())


def refresh_timeline(db: Session, case_id: str) -> dict:
    """Recompute every event's time (no API): after extraction, a clock-offset or an incident-date change.
    Returns the timeline view (procedural events included, so callers can filter). Caller commits."""
    case = db.get(Case, case_id)
    files = {f.id: f for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id))}
    events = _case_events(db, case_id)
    timeline.apply(case, files, events)
    return timeline.build_view(case, files, events, include_procedural=True)


def _run_timeline(req: RunRequest) -> None:
    with SessionLocal() as db:
        st = _stage(db, req.run_id, "timeline")
        st.status, st.started_at = "running", utcnow()
        db.commit()
        try:
            view = refresh_timeline(db, req.case_id)
            st = _stage(db, req.run_id, "timeline")
            st.status, st.finished_at = "done", utcnow()
            st.message = f"{len(view['events'])} timed events, {len(view['untimed'])} untimed"
            db.commit()
        except Exception as e:
            log.exception("Timeline stage failed")
            _stage_fail(db, req.run_id, "timeline", f"timeline error: {type(e).__name__}: {e}")


def correlation_input(db: Session, case_id: str) -> correlation.CorrelationInput:
    case = db.get(Case, case_id)
    files = list(db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)))
    fmap = {f.id: f for f in files}
    events = _case_events(db, case_id)
    view = timeline.build_view(case, fmap, events, include_procedural=False)
    by_id = {e.id: e for e in events}
    ordered = [by_id[x["finding_id"]] for x in (*view["events"], *view["untimed"])]
    mentions = list(db.scalars(select(Finding).where(Finding.case_id == case_id, Finding.finding_type == "entity")
                               .options(selectinload(Finding.citations))))
    entities = list(db.scalars(select(Entity).where(Entity.case_id == case_id)))
    refs = {f.id: correlation.load_references(f, settings.processed_dir) for f in files}
    summaries = {f.id: correlation.file_summary(f, settings.processed_dir) for f in files}
    return correlation.build_input(files, ordered, entities, mentions, refs, summaries)


def _replace_derived(db: Session, case_id: str, new: list[Finding]) -> int:
    """Replace the case's previous correlation findings, carrying over officer decisions. Returns carried count."""
    old = db.scalars(select(Finding).where(Finding.case_id == case_id, Finding.produced_by == correlation.AGENT)
                     .options(selectinload(Finding.citations))).all()
    decisions = _decisions_of(old)
    for o in old:
        db.delete(o)
    db.flush()
    carried = sum(_carry_decision(nf, decisions) for nf in new)
    db.add_all(new)
    return carried


def _run_correlation(req: RunRequest, client: GeminiClient) -> None:
    with SessionLocal() as db:
        st = _stage(db, req.run_id, "correlation")
        st.status, st.started_at, st.message = "running", utcnow(), "Comparing evidence across files"
        db.commit()
        try:
            inp = correlation_input(db, req.case_id)
            if len(inp.files) < 2 or not inp.events:
                st = _stage(db, req.run_id, "correlation")
                st.status, st.finished_at = "skipped", utcnow()
                st.message = "Needs events from at least two files"
                db.commit()
                return
            out = correlation.run(inp, client, force=req.force,
                                  on_status=_status_callback(req.run_id, "correlation", None))
            new, report = correlation.to_findings(req.case_id, inp, out)
            carried = _replace_derived(db, req.case_id, new)
            case_dir = settings.processed_dir / req.case_id
            case_dir.mkdir(parents=True, exist_ok=True)
            (case_dir / "correlation.json").write_text(json.dumps(
                {"model_output": out.model_dump(mode="json"), "checks": report,
                 "ids": {"files": {k: f.filename for k, f in inp.files.items()},
                         "events": {k: e.id for k, e in inp.events.items()},
                         "items": {k: e.name for k, (e, _) in inp.items.items()},
                         "references": {k: f"{r.file.filename} {r.location}: {r.description}"
                                        for k, r in inp.refs.items()}}},
                ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            counts = {t: sum(1 for f in new if f.finding_type == t) for t in DERIVED_TYPES}
            st = _stage(db, req.run_id, "correlation")
            st.status, st.finished_at = "done", utcnow()
            st.message = (f"{counts['contradiction']} contradictions, {counts['gap']} gaps, {counts['link']} possible "
                          f"links; {len(report['dropped'])} model items rejected by checks"
                          + (f"; {carried} officer decisions carried over" if carried else ""))
            db.commit()
        except GeminiError as e:
            _stage_fail(db, req.run_id, "correlation", e.message)
        except Exception as e:
            log.exception("Correlation stage failed")
            _stage_fail(db, req.run_id, "correlation", f"correlation agent error: {type(e).__name__}: {e}")


def _run_verification(req: RunRequest, client: GeminiClient) -> None:
    with SessionLocal() as db:
        st = _stage(db, req.run_id, "verification")
        st.status, st.started_at, st.message = "running", utcnow(), "Re-checking citations"
        db.commit()
        try:
            findings = list(db.scalars(select(Finding).where(
                Finding.case_id == req.case_id, Finding.finding_type.in_(DERIVED_TYPES))
                .options(selectinload(Finding.citations))))
            files = {f.id: f for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == req.case_id))}
            stats = verification.verify(findings, files, client, settings.processed_dir, force=req.force,
                                        on_status=_status_callback(req.run_id, "verification", None))
            st = _stage(db, req.run_id, "verification")
            st.status, st.finished_at = "done", utcnow()
            st.message = (f"{len(findings)} findings: " + ", ".join(f"{v} {k}" for k, v in sorted(stats["by_status"].items()))
                          + f"; {stats['text_checked']} text and {stats['transcript_checked']} transcript citations "
                          f"checked, {stats['media_requests']} media re-checks ({stats['media_claims']} claims)")
            if stats["errors"]:
                st.error = "; ".join(stats["errors"])
            db.commit()
        except Exception as e:
            log.exception("Verification stage failed")
            _stage_fail(db, req.run_id, "verification", f"verification error: {type(e).__name__}: {e}")
