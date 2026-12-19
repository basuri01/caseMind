from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from audit import log_event
from db import get_db
from errors import api_error
from models import AuditLog, Case, EvidenceFile, Finding
from schemas import AuditOut, CaseCreate, CaseOut, CaseUpdate

router = APIRouter(prefix="/cases", tags=["cases"])


def get_case_or_404(db: Session, case_id: str) -> Case:
    case = db.get(Case, case_id)
    if case is None:
        raise api_error(404, "not_found", f"Case {case_id} not found")
    return case


def _case_out(db: Session, case: Case) -> CaseOut:
    out = CaseOut.model_validate(case)
    out.file_count = db.scalar(select(func.count()).select_from(EvidenceFile).where(EvidenceFile.case_id == case.id))
    out.finding_count = db.scalar(select(func.count()).select_from(Finding).where(Finding.case_id == case.id))
    from agents.orchestrator import is_running
    from views import case_pipeline_status

    out.pipeline_status = case_pipeline_status(db, case.id, is_running(case.id))
    return out


@router.get("", response_model=list[CaseOut])
def list_cases(db: Session = Depends(get_db)):
    cases = db.scalars(select(Case).order_by(Case.created_at.desc())).all()
    return [_case_out(db, c) for c in cases]


@router.post("", response_model=CaseOut, status_code=201)
def create_case(body: CaseCreate, db: Session = Depends(get_db)):
    case = Case(title=body.title.strip(), incident_date=body.incident_date, timezone=body.timezone)
    db.add(case)
    db.flush()
    log_event(db, "case_create", case_id=case.id, target_type="case", target_id=case.id,
              details={"title": case.title}, commit=False)
    db.commit()
    return _case_out(db, case)


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: str, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    log_event(db, "view", case_id=case.id, target_type="case", target_id=case.id)
    return _case_out(db, case)


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(case_id: str, body: CaseUpdate, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if k == "title" and v is None:
            continue
        if k == "timezone" and v is None:
            continue
        setattr(case, k, v)
    log_event(db, "case_update", case_id=case.id, target_type="case", target_id=case.id,
              details={k: str(v) for k, v in changes.items()}, commit=False)
    if {"incident_date", "timezone"} & changes.keys():
        from agents.orchestrator import refresh_timeline

        db.flush()
        refresh_timeline(db, case.id)  # date-less times anchor to the incident date
    db.commit()
    return _case_out(db, case)


@router.get("/{case_id}/audit", response_model=list[AuditOut])
def case_audit(case_id: str, limit: int = 500, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    rows = db.scalars(
        select(AuditLog).where(AuditLog.case_id == case_id).order_by(AuditLog.id.desc()).limit(min(limit, 5000))
    ).all()
    return rows
