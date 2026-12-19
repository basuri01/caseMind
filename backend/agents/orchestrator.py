"""Orchestrator: runs the pipeline for a case and tracks status per file and per stage.

Stages: extract (one per file: document, image, audio or video agent) -> entities.
Files are processed with at most GEMINI_CONCURRENCY at a time. One file failing never stops the others;
every failure is stored on the file and the stage with a readable message.
Re-runs reuse the Gemini disk cache unless force=True. Officer decisions on findings that come back
unchanged (same type, text and location) are carried over.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from agents import audio, document, entity, image, video
from audit import log_event
from config import settings
from db import SessionLocal, utcnow
from gemini_client import GeminiClient, GeminiError, get_client
from models import Entity, EntityLink, EvidenceFile, Finding, FindingCitation, PipelineStage, new_id
from storage import processed_path

log = logging.getLogger("casemind.orchestrator")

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
        db.add(PipelineStage(case_id=case_id, run_id=run_id, stage="entities", status="pending"))
        log_event(db, "pipeline_run", case_id=case_id, target_type="case", target_id=case_id,
                  details={"run_id": run_id, "force": force, "files": len(files)}, commit=False)
        db.commit()
        return RunRequest(case_id=case_id, run_id=run_id, force=force)
    except Exception:
        with _running_lock:
            _running.discard(case_id)
        raise


def execute(req: RunRequest, client: GeminiClient | None = None) -> None:
    """Run all stages. Never raises: errors are recorded on stages/files."""
    client = client or get_client()
    try:
        with SessionLocal() as db:
            file_ids = [s.file_id for s in db.scalars(select(PipelineStage).where(
                PipelineStage.run_id == req.run_id, PipelineStage.stage == "extract"))]
        workers = max(1, settings.gemini_concurrency)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="extract") as pool:
            list(pool.map(lambda fid: _process_file(req, fid, client), file_ids))
        _run_entities(req, client)
    except Exception as e:  # pragma: no cover - last-resort guard
        log.exception("Pipeline run %s crashed", req.run_id)
        with SessionLocal() as db:
            for st in db.scalars(select(PipelineStage).where(PipelineStage.run_id == req.run_id,
                                                             PipelineStage.status.in_(("pending", "running")))):
                st.status, st.error, st.finished_at = "failed", f"Pipeline crashed: {type(e).__name__}: {e}", utcnow()
            db.commit()
    finally:
        with SessionLocal() as db:
            stages = db.scalars(select(PipelineStage).where(PipelineStage.run_id == req.run_id)).all()
            summary = {s: sum(1 for x in stages if x.status == s) for s in ("done", "failed", "skipped")}
            log_event(db, "pipeline_complete", case_id=req.case_id, target_type="case", target_id=req.case_id,
                      details={"run_id": req.run_id, **summary}, actor="system")
        with _running_lock:
            _running.discard(req.case_id)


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
        decisions = {_decision_key(o): o.officer_decision for o in old if o.officer_decision != "pending"}
        for o in old:
            db.delete(o)
        db.flush()
        carried = 0
        for nf in new_findings:
            d = decisions.get(_decision_key(nf))
            if d:
                nf.officer_decision = d
                carried += 1
            db.add(nf)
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
