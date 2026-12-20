"""Demo snapshots: export a case to snapshots/<name>/ and import it as a new case with no Gemini call.

Layout of a snapshot folder:
    manifest.json   format, name, source case, counts, SHA-256 of every original, processed file and data.json
    data.json       every row of the case: case, files, findings, citations, entities, links, pipeline stages,
                    reports, Ask history, audit log
    originals/      the original evidence files, byte for byte (read-only)
    processed/      agent outputs (numbered text, transcripts, correlation report...)

Import checks every hash against the manifest and the file rows before anything is written, gives every id a
new value (so the same snapshot can be loaded many times), copies the files into evidence storage, re-checks
the copies and records a snapshot_import audit event. Nothing calls Gemini.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import Date, delete, select
from sqlalchemy.orm import Session

from audit import log_event
from config import settings
from db import UTCDateTime, utcnow
from models import (AskEntry, AuditLog, Case, Entity, EntityLink, EvidenceFile, Finding, FindingCitation,
                    PipelineStage, Report)
from storage import check_integrity, make_read_only, make_writable, sha256_file

log = logging.getLogger("casemind.snapshot")

FORMAT = "casemind-snapshot"
FORMAT_VERSION = 1
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")

# Insert order respects foreign keys.
TABLES: list[tuple[str, type]] = [
    ("evidence_files", EvidenceFile), ("findings", Finding), ("finding_citations", FindingCitation),
    ("entities", Entity), ("entity_links", EntityLink), ("pipeline_stages", PipelineStage), ("reports", Report),
    ("ask_entries", AskEntry), ("audit_log", AuditLog),
]


class SnapshotError(Exception):
    def __init__(self, message: str, *, status: int = 409, code: str = "snapshot_invalid", details=None):
        super().__init__(message)
        self.message, self.status, self.code, self.details = message, status, code, details


# ---------------- rows <-> JSON ----------------
def _ser(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def row_dict(obj) -> dict:
    return {c.key: _ser(getattr(obj, c.key)) for c in obj.__table__.columns}


def row_from_dict(model: type, d: dict):
    vals = {}
    for c in model.__table__.columns:
        if c.key not in d:
            continue
        v = d[c.key]
        if v is not None and isinstance(c.type, UTCDateTime):
            v = datetime.fromisoformat(v)
        elif v is not None and isinstance(c.type, Date):
            v = date.fromisoformat(v)
        vals[c.key] = v
    return model(**vals)


def validate_name(name: str) -> str:
    if not NAME_RE.match(name or ""):
        raise SnapshotError(f"Invalid snapshot name '{name}': use lowercase letters, digits, '-' or '_' "
                            "(at most 64 characters).", status=422, code="validation_error")
    return name


def _rmtree(path: Path) -> None:
    def onexc(func, p, _exc):
        make_writable(Path(p))
        func(p)

    if path.exists():
        shutil.rmtree(path, onexc=onexc)


# ---------------- export ----------------
def case_rows(db: Session, case_id: str) -> dict[str, list]:
    files = list(db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)
                            .order_by(EvidenceFile.uploaded_at)))
    findings = list(db.scalars(select(Finding).where(Finding.case_id == case_id).order_by(Finding.created_at)))
    fids = [f.id for f in findings]
    cits = list(db.scalars(select(FindingCitation).where(FindingCitation.finding_id.in_(fids)))) if fids else []
    by_case = {m: list(db.scalars(select(m).where(m.case_id == case_id)))
               for m in (Entity, EntityLink, PipelineStage, Report, AskEntry)}
    audit = list(db.scalars(select(AuditLog).where(AuditLog.case_id == case_id).order_by(AuditLog.id)))
    return {"evidence_files": files, "findings": findings, "finding_citations": cits,
            "entities": by_case[Entity], "entity_links": by_case[EntityLink],
            "pipeline_stages": by_case[PipelineStage], "reports": by_case[Report],
            "ask_entries": by_case[AskEntry], "audit_log": audit}


def export_case(db: Session, case_id: str, name: str, *, overwrite: bool = False, root: Path | None = None) -> dict:
    """Write snapshots/<name>/ from a case. Refuses a running case or one whose originals fail integrity."""
    from agents.orchestrator import is_running
    from views import case_pipeline_status

    validate_name(name)
    root = root or settings.snapshots_dir
    case = db.get(Case, case_id)
    if case is None:
        raise SnapshotError(f"Case {case_id} not found", status=404, code="not_found")
    if is_running(case_id):
        raise SnapshotError("The analysis is running; export when it has finished.", code="pipeline_running")
    dest = root / name
    if dest.exists() and not overwrite:
        raise SnapshotError(f"Snapshot '{name}' already exists (use overwrite).", code="conflict")
    rows = case_rows(db, case_id)
    problems = []
    for f in rows["evidence_files"]:
        r = check_integrity(f.id, f.filename, f.storage_path, f.sha256_hash)
        if r.status != "ok":
            problems.append({"filename": f.filename, "status": r.status})
    if problems:
        raise SnapshotError("Cannot export: some originals fail the integrity check.", details=problems)

    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{name}.tmp-{uuid.uuid4().hex[:8]}"
    try:
        (tmp / "originals").mkdir(parents=True)
        files_meta = []
        for f in rows["evidence_files"]:
            rel = f"originals/{Path(f.storage_path).name}"
            shutil.copyfile(f.storage_path, tmp / rel)
            files_meta.append({"id": f.id, "filename": f.filename, "type": f.type, "size_bytes": f.size_bytes,
                               "sha256": f.sha256_hash, "path": rel})
        processed_meta = []
        src_proc = settings.processed_dir / case_id
        if src_proc.exists():
            for p in sorted(src_proc.rglob("*")):
                if p.is_file():
                    rel = "processed/" + p.relative_to(src_proc).as_posix()
                    (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, tmp / rel)
                    processed_meta.append({"path": rel, "sha256": sha256_file(tmp / rel)})
        data = {"case": row_dict(case), **{k: [row_dict(r) for r in v] for k, v in rows.items()}}
        (tmp / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        manifest = {
            "format": FORMAT, "format_version": FORMAT_VERSION, "name": name,
            "created_at": utcnow().isoformat(), "source_case_id": case.id,
            "case": {"title": case.title, "incident_date": _ser(case.incident_date), "timezone": case.timezone},
            "pipeline_status": case_pipeline_status(db, case.id, False),
            "counts": {k: len(v) for k, v in rows.items()},
            "files": files_meta, "processed": processed_meta,
            "data_sha256": sha256_file(tmp / "data.json"),
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        for m in files_meta:
            make_read_only(tmp / m["path"])
        _rmtree(dest)
        tmp.rename(dest)
    except Exception:
        _rmtree(tmp)
        raise
    log_event(db, "snapshot_export", case_id=case_id, target_type="case", target_id=case_id,
              details={"snapshot": name, "files": len(files_meta), "findings": len(rows["findings"])})
    log.info("Exported case %s to snapshot %s", case_id, dest)
    return manifest


# ---------------- reading / checking ----------------
def snapshot_dir(name: str, root: Path | None = None) -> Path:
    validate_name(name)
    d = (root or settings.snapshots_dir) / name
    if not (d / "manifest.json").is_file():
        raise SnapshotError(f"Snapshot '{name}' not found in {root or settings.snapshots_dir}", status=404,
                            code="not_found")
    return d


def read_snapshot(name: str, root: Path | None = None) -> tuple[Path, dict, dict]:
    d = snapshot_dir(name, root)
    try:
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        data = json.loads((d / "data.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SnapshotError(f"Snapshot '{name}' is unreadable: {type(e).__name__}: {e}") from e
    if manifest.get("format") != FORMAT or manifest.get("format_version") != FORMAT_VERSION:
        raise SnapshotError(f"Snapshot '{name}' has an unknown format "
                            f"({manifest.get('format')} v{manifest.get('format_version')}).")
    return d, manifest, data


def verify_snapshot(d: Path, manifest: dict, data: dict) -> list[dict]:
    """Every problem found (empty = intact): data.json, each original and each processed file."""
    problems = []
    if sha256_file(d / "data.json") != manifest.get("data_sha256"):
        problems.append({"path": "data.json", "status": "modified"})
    rows = {f["id"]: f for f in data.get("evidence_files", [])}
    for m in manifest.get("files", []):
        p = d / m["path"]
        row = rows.get(m["id"])
        if not p.is_file():
            problems.append({"path": m["path"], "filename": m["filename"], "status": "missing"})
        elif sha256_file(p) != m["sha256"]:
            problems.append({"path": m["path"], "filename": m["filename"], "status": "modified"})
        elif row is None or row.get("sha256_hash") != m["sha256"]:
            problems.append({"path": m["path"], "filename": m["filename"], "status": "hash differs from the case data"})
    if len(rows) != len(manifest.get("files", [])):
        problems.append({"path": "manifest.json", "status": "file list does not match the case data"})
    for m in manifest.get("processed", []):
        p = d / m["path"]
        if not p.is_file():
            problems.append({"path": m["path"], "status": "missing"})
        elif sha256_file(p) != m["sha256"]:
            problems.append({"path": m["path"], "status": "modified"})
    return problems


def list_snapshots(db: Session | None = None, root: Path | None = None) -> list[dict]:
    root = root or settings.snapshots_dir
    copies = imported_copies(db) if db is not None else {}
    out = []
    if not root.exists():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        item = {"name": d.name, "ok": True, "error": None, "is_default": d.name == settings.demo_snapshot,
                "loaded_case_ids": copies.get(d.name, [])}
        try:
            m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            counts = m.get("counts", {})
            item.update({
                "title": m["case"]["title"], "incident_date": m["case"].get("incident_date"),
                "timezone": m["case"].get("timezone"), "created_at": m["created_at"],
                "source_case_id": m.get("source_case_id"), "pipeline_status": m.get("pipeline_status"),
                "file_count": len(m.get("files", [])), "finding_count": counts.get("findings", 0),
                "has_report": counts.get("reports", 0) > 0, "ask_count": counts.get("ask_entries", 0),
                "size_bytes": sum(p.stat().st_size for p in d.rglob("*") if p.is_file()),
            })
        except Exception as e:  # a broken folder is listed with its error, never hidden
            item.update({"ok": False, "error": f"Unreadable snapshot: {type(e).__name__}: {e}"})
        out.append(item)
    return out


# ---------------- import ----------------
def imported_copies(db: Session) -> dict[str, list[str]]:
    """snapshot name -> ids of existing cases imported from it (from snapshot_import audit events)."""
    out: dict[str, list[str]] = {}
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "snapshot_import").order_by(AuditLog.id))
    existing = set(db.scalars(select(Case.id)))
    for r in rows:
        name = (r.details or {}).get("snapshot")
        if name and r.case_id in existing and r.case_id not in out.get(name, []):
            out.setdefault(name, []).append(r.case_id)
    return out


def delete_case(db: Session, case_id: str, reason: str) -> None:
    """Delete a case's rows and stored files (used only for demo copies). The audit log is kept."""
    fids = list(db.scalars(select(Finding.id).where(Finding.case_id == case_id)))
    for m in (AskEntry, Report, PipelineStage, EntityLink, Entity):
        db.execute(delete(m).where(m.case_id == case_id))
    if fids:
        db.execute(delete(FindingCitation).where(FindingCitation.finding_id.in_(fids)))
    db.execute(delete(Finding).where(Finding.case_id == case_id))
    db.execute(delete(EvidenceFile).where(EvidenceFile.case_id == case_id))
    db.execute(delete(Case).where(Case.id == case_id))
    log_event(db, "case_delete", case_id=case_id, target_type="case", target_id=case_id,
              details={"reason": reason}, actor="system", commit=False)
    db.commit()
    _rmtree(settings.originals_dir / case_id)
    _rmtree(settings.processed_dir / case_id)


def load_snapshot(db: Session, name: str | None = None, *, reset: bool = False, root: Path | None = None) -> dict:
    """Import a snapshot as a new case. reset=True first deletes earlier copies loaded from the same snapshot.
    Returns {case_id, snapshot, source_case_id, removed_case_ids, integrity: [check results]}."""
    from agents.orchestrator import is_running

    name = name or settings.demo_snapshot
    d, manifest, data = read_snapshot(name, root)
    problems = verify_snapshot(d, manifest, data)
    if problems:
        raise SnapshotError(f"Snapshot '{name}' failed its integrity check; nothing was imported.", details=problems)

    removed = []
    if reset:
        for cid in imported_copies(db).get(name, []):
            if not is_running(cid):
                delete_case(db, cid, f"demo reset: reloading snapshot {name}")
                removed.append(cid)

    # New ids for every id in the data (and in the processed outputs): the snapshot can be loaded many times.
    raw = json.dumps(data, ensure_ascii=False)
    idmap: dict[str, str] = {}

    def remap(text: str) -> str:
        return _ID.sub(lambda m: idmap.setdefault(m.group(0), uuid.uuid4().hex), text)

    data = json.loads(remap(raw))
    case_d = data["case"]
    new_case_id = case_d["id"]
    case_d["created_at"] = utcnow().isoformat()  # shows at the top of the cases list

    orig_dir = settings.originals_dir / new_case_id
    proc_dir = settings.processed_dir / new_case_id
    copied: list[Path] = []
    try:
        db.add(row_from_dict(Case, case_d))
        db.flush()
        old_paths = {idmap[m["id"]]: m["path"] for m in manifest["files"]}
        orig_dir.mkdir(parents=True, exist_ok=True)
        for fd in data["evidence_files"]:
            src = d / old_paths[fd["id"]]
            dst = orig_dir / remap(Path(old_paths[fd["id"]]).name)
            shutil.copyfile(src, dst)
            make_read_only(dst)
            copied.append(dst)
            fd["storage_path"] = str(dst)
            if fd.get("processed_path"):
                fd["processed_path"] = str(proc_dir / Path(fd["processed_path"]).name)
        for m in manifest.get("processed", []):
            rel = m["path"].removeprefix("processed/")
            dst = proc_dir / remap(rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            src = d / m["path"]
            if src.suffix == ".json":
                dst.write_text(remap(src.read_text(encoding="utf-8")), encoding="utf-8")
            else:
                shutil.copyfile(src, dst)
        for key, model in TABLES:
            for rd in data.get(key, []):
                if model is AuditLog:
                    rd.pop("id", None)
                db.add(row_from_dict(model, rd))
            db.flush()
        integrity = [check_integrity(f["id"], f["filename"], f["storage_path"], f["sha256_hash"])
                     for f in data["evidence_files"]]
        bad = [{"filename": r.filename, "status": r.status} for r in integrity if r.status != "ok"]
        if bad:
            raise SnapshotError("The imported copies failed the integrity check; nothing was imported.", details=bad)
        log_event(db, "snapshot_import", case_id=new_case_id, target_type="case", target_id=new_case_id,
                  details={"snapshot": name, "source_case_id": manifest.get("source_case_id"),
                           "snapshot_created_at": manifest.get("created_at"), "files": len(integrity),
                           "integrity_ok": True, "removed_case_ids": removed}, commit=False)
        db.commit()
    except Exception:
        db.rollback()
        _rmtree(orig_dir)
        _rmtree(proc_dir)
        raise
    log.info("Imported snapshot %s as case %s (%d files, no Gemini calls)", name, new_case_id, len(integrity))
    return {"case_id": new_case_id, "snapshot": name, "source_case_id": manifest.get("source_case_id"),
            "removed_case_ids": removed, "integrity": integrity}
