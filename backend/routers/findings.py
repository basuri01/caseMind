from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from audit import log_event
from config import settings
from db import get_db
from errors import api_error
from models import EvidenceFile, Finding, FindingCitation
from routers.cases import get_case_or_404
from schemas import (CorrelationOut, CoveredReference, DecisionIn, ExcludedReference, FindingOut, FindingType,
                     TimelineEvent, TimelineOut)
from views import (contradiction_out, decision_map, event_entities, finding_out, gap_out, link_out, parse_locator)

router = APIRouter(tags=["findings"])


def _get_finding(db: Session, case_id: str, finding_id: str) -> Finding:
    f = db.get(Finding, finding_id)
    if f is None or f.case_id != case_id:
        raise api_error(404, "not_found", f"Finding {finding_id} not found in case {case_id}")
    return f


def _findings(db: Session, case_id: str, types: tuple[str, ...] | None = None) -> list[Finding]:
    q = (select(Finding).where(Finding.case_id == case_id)
         .options(selectinload(Finding.citations).selectinload(FindingCitation.file))
         .order_by(Finding.created_at))
    if types:
        q = q.where(Finding.finding_type.in_(types))
    return list(db.scalars(q).all())


@router.get("/cases/{case_id}/findings", response_model=list[FindingOut])
def list_findings(case_id: str, finding_type: FindingType | None = None, include_procedural: bool = True,
                  db: Session = Depends(get_db)):
    """All findings with all their citations. include_procedural=false hides record-keeping events
    (reading/signing a statement)."""
    get_case_or_404(db, case_id)
    rows = _findings(db, case_id, (finding_type,) if finding_type else None)
    if not include_procedural:
        rows = [f for f in rows if not (f.extra or {}).get("procedural")]
    decisions = decision_map(db, case_id)
    return [finding_out(f, decisions) for f in rows]


@router.get("/cases/{case_id}/findings/{finding_id}", response_model=FindingOut)
def get_finding(case_id: str, finding_id: str, db: Session = Depends(get_db)):
    f = _get_finding(db, case_id, finding_id)
    log_event(db, "view", case_id=case_id, target_type="finding", target_id=finding_id)
    return finding_out(f, decision_map(db, case_id))


@router.post("/cases/{case_id}/findings/{finding_id}/decision", response_model=FindingOut)
def decide(case_id: str, finding_id: str, body: DecisionIn, db: Session = Depends(get_db)):
    """Officer approves/rejects a finding (or resets it to pending). Always audited."""
    f = _get_finding(db, case_id, finding_id)
    old = f.officer_decision
    f.officer_decision = body.decision
    log_event(db, "decision", case_id=case_id, target_type="finding", target_id=finding_id,
              details={"old": old, "new": body.decision, "note": body.note, "finding_type": f.finding_type},
              commit=False)
    db.commit()
    return finding_out(f, decision_map(db, case_id))


@router.get("/cases/{case_id}/timeline", response_model=TimelineOut)
def get_timeline(case_id: str, include_procedural: bool = False, db: Session = Depends(get_db)):
    """One sorted timeline across all files (clock offsets applied) + untimed events.
    Procedural events (reading/signing a statement) are hidden unless include_procedural=true."""
    from agents import timeline
    from agents.orchestrator import refresh_timeline

    case = get_case_or_404(db, case_id)
    events = _findings(db, case_id, ("event",))
    if any("time" not in (e.extra or {}) for e in events):  # never resolved (e.g. before Phase 4): do it now
        refresh_timeline(db, case_id)
        db.commit()
    files = {f.id: f for f in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id))}
    view = timeline.build_view(case, files, events, include_procedural=include_procedural)
    ents = event_entities(events, _findings(db, case_id, ("entity",)))
    by_id = {e.id: e for e in events}

    def item(x: dict) -> TimelineEvent:
        ex = by_id[x["finding_id"]].extra or {}
        certainty = ex.get("certainty") if ex.get("certainty") in ("direct", "paraphrase", "inferred") else None
        return TimelineEvent(**x, locator=parse_locator(x["location"]) if x["location"] else None,
                             certainty=certainty, entity_ids=ents.get(x["finding_id"], []))

    return TimelineOut(case_id=case.id, timezone=case.timezone, incident_date=case.incident_date,
                       events=[item(x) for x in view["events"]], untimed=[item(x) for x in view["untimed"]],
                       hidden_procedural=view["hidden_procedural"])


@router.get("/cases/{case_id}/correlation", response_model=CorrelationOut)
def get_correlation(case_id: str, db: Session = Depends(get_db)):
    """Contradictions, gaps and possible links (each with all citations), plus which mentioned evidence was
    matched to an uploaded file and which references can never be gaps."""
    get_case_or_404(db, case_id)
    rows = _findings(db, case_id, ("contradiction", "gap", "link"))
    decisions = decision_map(db, case_id)
    report = settings.processed_dir / case_id / "correlation.json"
    checks = json.loads(report.read_text(encoding="utf-8")).get("checks", {}) if report.exists() else {}
    return CorrelationOut(
        case_id=case_id,
        contradictions=[contradiction_out(f, decisions) for f in rows if f.finding_type == "contradiction"],
        gaps=[gap_out(f, decisions) for f in rows if f.finding_type == "gap"],
        links=[link_out(f, decisions) for f in rows if f.finding_type == "link"],
        covered_references=[CoveredReference(**c) for c in checks.get("covered_references", [])],
        excluded_references=[ExcludedReference(**c) for c in checks.get("excluded_references", [])],
    )


@router.post("/cases/{case_id}/findings/{finding_id}/verify", response_model=FindingOut)
def verify_finding(case_id: str, finding_id: str, media: bool = True, db: Session = Depends(get_db)):
    """Officer asks to (re)verify one finding's citations. Text: snippet checker. Audio: transcript check.
    media=true also re-queries the model with each cited audio/video/image file (1 request per file)."""
    from agents import verification
    from gemini_client import GeminiError, get_client

    f = _get_finding(db, case_id, finding_id)
    files = {x.id: x for x in db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id))}
    try:
        client = get_client()
        stats = verification.verify([f], files, client, settings.processed_dir,
                                    media_types=(f.finding_type,) if media else (),
                                    max_retries=client.cfg.gemini_interactive_max_retries)
    except GeminiError as e:
        db.rollback()
        raise api_error(502, "upstream_error", e.message, {"kind": e.kind}) from e
    if stats["errors"]:  # a media re-check failed: report it instead of returning the finding as if checked
        db.rollback()
        log_event(db, "verify", case_id=case_id, target_type="finding", target_id=finding_id,
                  details={"media": media, "errors": stats["errors"], "changed": False})
        raise api_error(502, "upstream_error",
                        "The media re-check failed, so nothing was changed: " + "; ".join(stats["errors"]),
                        {"errors": stats["errors"]})
    log_event(db, "verify", case_id=case_id, target_type="finding", target_id=finding_id,
              details={"status": f.verification_status, "media": media, "media_requests": stats["media_requests"],
                       "errors": stats["errors"]}, commit=False)
    db.commit()
    return finding_out(f, decision_map(db, case_id))
