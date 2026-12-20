from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from audit import log_event
from config import settings
from db import get_db, utcnow
from errors import ErrorResponse, api_error
from models import EvidenceFile, new_id
from routers.cases import get_case_or_404
from schemas import ClockOffsetUpdate, EvidenceFileOut, IntegrityItem, IntegrityReport
from storage import UnsupportedFileType, check_integrity, classify, store_original

router = APIRouter(tags=["evidence"])


def get_file_or_404(db: Session, case_id: str, file_id: str) -> EvidenceFile:
    ef = db.get(EvidenceFile, file_id)
    if ef is None or ef.case_id != case_id:
        raise api_error(404, "not_found", f"Evidence file {file_id} not found in case {case_id}")
    return ef


@router.get("/cases/{case_id}/files", response_model=list[EvidenceFileOut])
def list_files(case_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    return db.scalars(
        select(EvidenceFile).where(EvidenceFile.case_id == case_id).order_by(EvidenceFile.uploaded_at)
    ).all()


@router.post("/cases/{case_id}/files", response_model=list[EvidenceFileOut], status_code=201)
def upload_files(case_id: str, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Upload one or more evidence files. Each is hashed (SHA-256) while streaming to write-once storage."""
    get_case_or_404(db, case_id)
    if not files:
        raise api_error(400, "bad_request", "No files were sent")
    # Validate every file type first so a bad file doesn't leave a half-finished batch.
    classified = []
    for up in files:
        name = up.filename or "unnamed"
        try:
            classified.append((up, name, *classify(name)))
        except UnsupportedFileType as e:
            raise api_error(415, "unsupported_file_type", f"{name}: {e}", {"filename": name}) from e

    created: list[EvidenceFile] = []
    for up, name, etype, mime in classified:
        file_id = new_id()
        try:
            stored = store_original(
                up.file, settings.originals_dir / case_id, file_id, name, settings.max_upload_mb * 1024 * 1024
            )
        except ValueError as e:
            raise api_error(413, "file_too_large", f"{name}: {e}",
                            {"filename": name, "max_upload_mb": settings.max_upload_mb}) from e
        if stored.size == 0:
            from storage import make_writable

            make_writable(stored.path)
            stored.path.unlink(missing_ok=True)
            raise api_error(400, "empty_file", f"{name} is empty (0 bytes); nothing was stored.", {"filename": name})

        dup = db.scalar(
            select(EvidenceFile).where(EvidenceFile.case_id == case_id, EvidenceFile.sha256_hash == stored.sha256)
        )
        if dup is not None:
            # Identical content already in this case: keep the record single, discard the new copy.
            from storage import make_writable

            make_writable(stored.path)
            stored.path.unlink(missing_ok=True)
            db.rollback()
            raise api_error(409, "duplicate_file",
                            f"{name} is identical (same SHA-256) to already-uploaded file '{dup.filename}'",
                            {"filename": name, "existing_file_id": dup.id, "existing_filename": dup.filename,
                             "sha256": stored.sha256})

        ef = EvidenceFile(
            id=file_id, case_id=case_id, filename=name, type=etype, mime_type=mime, size_bytes=stored.size,
            sha256_hash=stored.sha256, storage_path=str(stored.path), processing_status="uploaded",
        )
        db.add(ef)
        log_event(db, "upload", case_id=case_id, target_type="file", target_id=file_id,
                  details={"filename": name, "sha256": stored.sha256, "size_bytes": stored.size, "type": etype},
                  commit=False)
        db.commit()
        created.append(ef)
    return created


@router.get("/cases/{case_id}/files/{file_id}", response_model=EvidenceFileOut)
def get_file(case_id: str, file_id: str, db: Session = Depends(get_db)):
    return get_file_or_404(db, case_id, file_id)


@router.get("/cases/{case_id}/files/{file_id}/content", response_class=FileResponse,
            responses={200: {"description": "The original file bytes", "content": {"application/octet-stream": {}}},
                       206: {"description": "Partial content (HTTP Range request)"},
                       410: {"description": "The original is missing from evidence storage (code file_missing)",
                             "model": ErrorResponse}})
def view_file_content(case_id: str, file_id: str, request: Request, download: bool = False,
                      db: Session = Depends(get_db)):
    """Stream the original evidence file, unchanged. Supports HTTP Range (206 Partial Content), so audio/video
    players can seek. download=true sends Content-Disposition: attachment. A view is audited once per opening
    (requests without Range or starting at byte 0), not for every seek."""
    ef = get_file_or_404(db, case_id, file_id)
    from pathlib import Path

    if not Path(ef.storage_path).is_file():
        log_event(db, "file_missing", case_id=case_id, target_type="file", target_id=file_id,
                  details={"filename": ef.filename}, actor="system")
        raise api_error(410, "file_missing", f"The original of {ef.filename} is missing from evidence storage.",
                        {"filename": ef.filename, "sha256": ef.sha256_hash})
    rng = request.headers.get("range", "")
    if not rng or rng.replace(" ", "").startswith("bytes=0-"):
        log_event(db, "view", case_id=case_id, target_type="file", target_id=file_id,
                  details={"filename": ef.filename, "download": download})
    return FileResponse(ef.storage_path, media_type=ef.mime_type, filename=ef.filename,
                        content_disposition_type="attachment" if download else "inline")


@router.patch("/cases/{case_id}/files/{file_id}/clock-offset", response_model=EvidenceFileOut)
def set_clock_offset(case_id: str, file_id: str, body: ClockOffsetUpdate, db: Session = Depends(get_db)):
    ef = get_file_or_404(db, case_id, file_id)
    old = ef.clock_offset_seconds
    ef.clock_offset_seconds = body.clock_offset_seconds
    log_event(db, "clock_offset", case_id=case_id, target_type="file", target_id=file_id,
              details={"old": old, "new": body.clock_offset_seconds}, commit=False)
    from agents.orchestrator import refresh_timeline

    refresh_timeline(db, case_id)  # event times recomputed without re-calling Gemini
    db.commit()
    return ef


@router.post("/cases/{case_id}/verify-integrity", response_model=IntegrityReport)
def verify_integrity(case_id: str, db: Session = Depends(get_db)):
    """Re-hash every stored original and compare with the hash saved at upload."""
    get_case_or_404(db, case_id)
    files = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)).all()
    items = []
    for ef in files:
        r = check_integrity(ef.id, ef.filename, ef.storage_path, ef.sha256_hash)
        items.append(IntegrityItem(file_id=r.file_id, filename=r.filename, expected_sha256=r.expected,
                                   actual_sha256=r.actual, status=r.status))
    report = IntegrityReport(case_id=case_id, checked_at=utcnow(), all_ok=all(i.status == "ok" for i in items),
                             files=items)
    log_event(db, "verify_integrity", case_id=case_id, target_type="case", target_id=case_id,
              details={"all_ok": report.all_ok,
                       "problems": [i.model_dump() for i in items if i.status != "ok"]})
    return report
