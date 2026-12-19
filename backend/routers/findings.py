from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from audit import log_event
from db import get_db
from models import EvidenceFile, Finding, FindingCitation
from routers.cases import get_case_or_404
from schemas import CitationOut, DecisionIn, FindingOut

router = APIRouter(tags=["findings"])


def finding_out(f: Finding) -> FindingOut:
    out = FindingOut.model_validate(f)
    out.citations = [
        CitationOut(
            id=c.id, file_id=c.file_id, filename=c.file.filename if c.file else None,
            file_type=c.file.type if c.file else None, location=c.location, quoted_snippet=c.quoted_snippet,
            verification_status=c.verification_status, verification_note=c.verification_note,
        )
        for c in f.citations
    ]
    return out


@router.get("/cases/{case_id}/findings", response_model=list[FindingOut])
def list_findings(case_id: str, finding_type: str | None = None, include_procedural: bool = True,
                  db: Session = Depends(get_db)):
    """include_procedural=false hides record-keeping events (reading/signing a statement); the timeline
    uses that by default, with a toggle to show them."""
    get_case_or_404(db, case_id)
    q = (
        select(Finding)
        .where(Finding.case_id == case_id)
        .options(selectinload(Finding.citations).selectinload(FindingCitation.file))
        .order_by(Finding.created_at)
    )
    if finding_type:
        q = q.where(Finding.finding_type == finding_type)
    rows = db.scalars(q).all()
    if not include_procedural:
        rows = [f for f in rows if not (f.extra or {}).get("procedural")]
    return [finding_out(f) for f in rows]


@router.get("/cases/{case_id}/findings/{finding_id}", response_model=FindingOut)
def get_finding(case_id: str, finding_id: str, db: Session = Depends(get_db)):
    f = db.get(Finding, finding_id)
    if f is None or f.case_id != case_id:
        raise HTTPException(status_code=404, detail=f"Finding {finding_id} not found")
    log_event(db, "view", case_id=case_id, target_type="finding", target_id=finding_id)
    return finding_out(f)


@router.post("/cases/{case_id}/findings/{finding_id}/decision", response_model=FindingOut)
def decide(case_id: str, finding_id: str, body: DecisionIn, db: Session = Depends(get_db)):
    """Officer approves/rejects a finding. Always audited."""
    f = db.get(Finding, finding_id)
    if f is None or f.case_id != case_id:
        raise HTTPException(status_code=404, detail=f"Finding {finding_id} not found")
    old = f.officer_decision
    f.officer_decision = body.decision
    log_event(db, "decision", case_id=case_id, target_type="finding", target_id=finding_id,
              details={"old": old, "new": body.decision, "note": body.note, "finding_type": f.finding_type},
              commit=False)
    db.commit()
    return finding_out(f)


@router.get("/cases/{case_id}/timeline")
def get_timeline(case_id: str, include_procedural: bool = False, db: Session = Depends(get_db)):
    """One sorted timeline across all files (clock offsets applied) + untimed events.
    Procedural events (reading/signing a statement) are hidden unless include_procedural=true."""
    from agents import timeline
    from agents.orchestrator import refresh_timeline

    case = get_case_or_404(db, case_id)
    events = db.scalars(select(Finding).where(Finding.case_id == case_id, Finding.finding_type == "event")
                        .options(selectinload(Finding.citations))).all()
    if any("time" not in (e.extra or {}) for e in events):  # never resolved (e.g. before Phase 4): do it now
        refresh_timeline(db, case_id)
        db.commit()
    files = {f.id: f for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id))}
    return timeline.build_view(case, files, list(events), include_procedural=include_procedural)


@router.post("/cases/{case_id}/findings/{finding_id}/verify", response_model=FindingOut)
def verify_finding(case_id: str, finding_id: str, media: bool = True, db: Session = Depends(get_db)):
    """Officer asks to (re)verify one finding's citations. Text: snippet checker. Audio: transcript check.
    media=true also re-queries the model with each cited audio/video/image file (1 request per file)."""
    from agents import verification
    from config import settings
    from gemini_client import GeminiError, get_client

    f = db.get(Finding, finding_id)
    if f is None or f.case_id != case_id:
        raise HTTPException(status_code=404, detail=f"Finding {finding_id} not found")
    files = {x.id: x for x in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id))}
    try:
        stats = verification.verify([f], files, get_client(), settings.processed_dir,
                                    media_types=(f.finding_type,) if media else ())
    except GeminiError as e:
        db.rollback()
        raise HTTPException(status_code=502, detail=e.message) from e
    log_event(db, "verify", case_id=case_id, target_type="finding", target_id=finding_id,
              details={"status": f.verification_status, "media": media, "media_requests": stats["media_requests"],
                       "errors": stats["errors"]}, commit=False)
    db.commit()
    return finding_out(f)
