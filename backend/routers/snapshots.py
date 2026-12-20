"""Demo snapshots: list the saved ones and load one as a new case (no Gemini call)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import snapshot
from db import get_db, utcnow
from errors import api_error
from routers.cases import _case_out
from schemas import IntegrityItem, IntegrityReport, SnapshotLoadIn, SnapshotLoadOut, SnapshotOut

router = APIRouter(prefix="/snapshots", tags=["snapshots"])


@router.get("", response_model=list[SnapshotOut])
def list_snapshots(db: Session = Depends(get_db)):
    """Saved snapshots (alphabetical). Unreadable ones are listed with ok=false."""
    return snapshot.list_snapshots(db)


@router.post("/load", response_model=SnapshotLoadOut, status_code=201)
def load_snapshot(body: SnapshotLoadIn | None = None, db: Session = Depends(get_db)):
    """Import a snapshot as a new case, instantly and with no Gemini call. Every original is checked against
    the snapshot's hashes before import and re-hashed after copying. reset=true deletes earlier copies of the
    same snapshot first (only cases loaded from it)."""
    body = body or SnapshotLoadIn()
    try:
        res = snapshot.load_snapshot(db, body.name, reset=body.reset)
    except snapshot.SnapshotError as e:
        raise api_error(e.status, e.code, e.message, e.details) from e
    case = db.get(snapshot.Case, res["case_id"])
    items = [IntegrityItem(file_id=r.file_id, filename=r.filename, expected_sha256=r.expected,
                           actual_sha256=r.actual, status=r.status) for r in res["integrity"]]
    return SnapshotLoadOut(
        case=_case_out(db, case), snapshot=res["snapshot"], source_case_id=res["source_case_id"],
        removed_case_ids=res["removed_case_ids"],
        integrity=IntegrityReport(case_id=case.id, checked_at=utcnow(), all_ok=all(i.status == "ok" for i in items),
                                  files=items))
