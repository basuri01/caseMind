from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents import orchestrator
from db import get_db
from errors import api_error
from models import Entity, EntityLink, EvidenceFile, PipelineStage
from routers.cases import get_case_or_404
from routers.evidence import get_file_or_404
from schemas import CasePipelineStatus, EvidenceFileOut, NumberedTextOut, ORM, TranscriptOut

router = APIRouter(tags=["pipeline"])


class StageOut(ORM):
    id: str
    run_id: str
    stage: Literal["extract", "entities", "timeline", "correlation", "verification"] = Field(
        description="extract has one row per file (file_id set); the others are case-wide")
    file_id: str | None
    status: Literal["pending", "running", "rate_limited", "done", "failed", "skipped"]
    message: str | None = Field(description="Progress text, e.g. 'rate limited, retrying in 12 s'")
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


class PipelineStatus(BaseModel):
    case_id: str
    running: bool = Field(description="Keep polling while true")
    status: CasePipelineStatus = Field(description="Overall: not_run | running | done | done_with_errors | failed")
    run_id: str | None
    stages: list[StageOut]
    files: list[EvidenceFileOut]


class RunStarted(BaseModel):
    case_id: str
    run_id: str
    force: bool


@router.post("/cases/{case_id}/pipeline/run", response_model=RunStarted, status_code=202)
def run_pipeline(case_id: str, background: BackgroundTasks, force: bool = False, db: Session = Depends(get_db)):
    """Start processing every file in the case. force=true bypasses the Gemini response cache."""
    get_case_or_404(db, case_id)
    try:
        req = orchestrator.start_run(db, case_id, force=force)
    except orchestrator.PipelineBusy as e:
        raise api_error(409, "pipeline_running", str(e)) from e
    background.add_task(orchestrator.execute, req)
    return RunStarted(case_id=case_id, run_id=req.run_id, force=force)


@router.get("/cases/{case_id}/pipeline/status", response_model=PipelineStatus)
def pipeline_status(case_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    latest = db.scalars(select(PipelineStage).where(PipelineStage.case_id == case_id)
                        .order_by(PipelineStage.updated_at.desc()).limit(1)).first()
    run_id = latest.run_id if latest else None
    stages = db.scalars(select(PipelineStage).where(PipelineStage.run_id == run_id)).all() if run_id else []
    order = {"extract": 0, "entities": 1, "timeline": 2, "correlation": 3, "verification": 4}
    stages = sorted(stages, key=lambda s: (order.get(s.stage, 9), s.started_at or s.updated_at))
    files = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)
                       .order_by(EvidenceFile.uploaded_at)).all()
    from views import case_pipeline_status

    running = orchestrator.is_running(case_id)
    return PipelineStatus(case_id=case_id, running=running, run_id=run_id,
                          status=case_pipeline_status(db, case_id, running),
                          stages=[StageOut.model_validate(s) for s in stages],
                          files=[EvidenceFileOut.model_validate(f) for f in files])


class EntityOut(ORM):
    id: str
    entity_type: str
    name: str
    description: str | None
    aliases: list
    attributes: dict
    finding_id: str | None


class EntityLinkOut(ORM):
    id: str
    entity_id: str
    target_file_id: str | None
    target_entity_id: str | None
    relation: str
    finding_id: str | None


class EntityGraph(BaseModel):
    entities: list[EntityOut]
    links: list[EntityLinkOut]


@router.get("/cases/{case_id}/entities", response_model=EntityGraph)
def list_entities(case_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    ents = db.scalars(select(Entity).where(Entity.case_id == case_id).order_by(Entity.entity_type, Entity.name)).all()
    links = db.scalars(select(EntityLink).where(EntityLink.case_id == case_id)).all()
    return EntityGraph(entities=[EntityOut.model_validate(e) for e in ents],
                       links=[EntityLinkOut.model_validate(l) for l in links])


@router.get("/cases/{case_id}/files/{file_id}/text", response_model=NumberedTextOut)
def processed_text(case_id: str, file_id: str, db: Session = Depends(get_db)):
    """The numbered text the document agent saw (what page/line citations refer to)."""
    from config import settings
    from agents.document import load_source

    ef = get_file_or_404(db, case_id, file_id)
    if ef.type != "document":
        raise api_error(400, "wrong_file_type", "Numbered text is only available for documents")
    src = load_source(ef, settings.processed_dir)
    return {"file_id": ef.id, "filename": ef.filename, "method": src.method, "has_text_layer": src.has_text_layer,
            "pages": src.pages}


@router.get("/cases/{case_id}/files/{file_id}/transcript", response_model=TranscriptOut)
def transcript(case_id: str, file_id: str, db: Session = Depends(get_db)):
    """The timestamped transcript the audio agent produced (what audio citations refer to)."""
    import json

    from config import settings
    from storage import processed_path

    ef = get_file_or_404(db, case_id, file_id)
    if ef.type != "audio":
        raise api_error(400, "wrong_file_type", "Transcripts are only available for audio files")
    path = processed_path(settings.processed_dir, case_id, ef.id, "audio.json")
    if not path.exists():
        raise api_error(404, "not_available", "No transcript yet: run the pipeline for this case")
    data = json.loads(path.read_text(encoding="utf-8"))
    from agents.common import parse_media_time

    segs = [{**seg, "start_seconds": parse_media_time(seg.get("start")),
             "end_seconds": parse_media_time(seg.get("end"))} for seg in data.get("transcript", [])]
    return {"file_id": ef.id, "filename": ef.filename, "language": data.get("language"), "transcript": segs}
