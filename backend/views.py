"""Shapes the API returns, built from the ORM rows (shared by the routers, the seed and example scripts)."""
from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.common import parse_media_time
from models import AuditLog, Entity, EntityLink, EvidenceFile, Finding, PipelineStage
from schemas import (CitationOut, ContradictionOut, DecisionInfo, FindingOut, GapOut, GraphEdge, GraphNode,
                     LinkOut, Locator)

_TEXT_LOC = re.compile(r"^p(\d+)(?:\s*L(\d+)(?:\s*-\s*(\d+))?)?$")
_MEDIA_LOC = re.compile(r"^(?:audio|video)\s+(\d+:\d{2}(?::\d{2})?)(?:\s*-\s*(\d+:\d{2}(?::\d{2})?))?$")


# ---------------- locations ----------------
def parse_locator(location: str | None) -> Locator:
    """'p1 L12-13' -> text; 'audio 00:17-00:19' / 'video 00:03' -> media seconds; 'image: centre' -> region."""
    loc = (location or "").strip()
    m = _TEXT_LOC.match(loc)
    if m:
        a = int(m.group(2)) if m.group(2) else None
        return Locator(kind="text", page=int(m.group(1)), line_start=a,
                       line_end=int(m.group(3)) if m.group(3) else a)
    m = _MEDIA_LOC.match(loc)
    if m:
        a = parse_media_time(m.group(1))
        b = parse_media_time(m.group(2)) if m.group(2) else a
        return Locator(kind="media", start_seconds=a, end_seconds=b)
    if loc.startswith("image"):
        region = loc[len("image"):].lstrip(": ").strip() or None
        return Locator(kind="image", region=region)
    return Locator(kind="unknown")


def _overlaps(a: Locator, b: Locator) -> bool:
    if a.kind != b.kind:
        return False
    if a.kind == "text":
        if a.page != b.page or a.line_start is None or b.line_start is None:
            return False
        return a.line_start <= (b.line_end or b.line_start) and b.line_start <= (a.line_end or a.line_start)
    if a.kind == "media":
        if a.start_seconds is None or b.start_seconds is None:
            return False
        return a.start_seconds <= (b.end_seconds or b.start_seconds) and b.start_seconds <= (a.end_seconds or
                                                                                              a.start_seconds)
    if a.kind == "image":
        return a.region == b.region
    return False


# ---------------- findings ----------------
def decision_map(db: Session, case_id: str) -> dict[str, DecisionInfo]:
    """finding id -> latest officer decision (who/when/note), from the audit log."""
    out: dict[str, DecisionInfo] = {}
    rows = db.scalars(select(AuditLog).where(AuditLog.case_id == case_id, AuditLog.action == "decision")
                      .order_by(AuditLog.id)).all()
    for r in rows:
        if r.target_id:
            out[r.target_id] = DecisionInfo(decided_by=r.actor, decided_at=r.timestamp,
                                            note=(r.details or {}).get("note"))
    return out


def _decision(f: Finding, decisions: dict[str, DecisionInfo] | None) -> DecisionInfo | None:
    if not decisions or f.officer_decision == "pending":
        return None
    # Re-runs replace findings; the decision is carried over and remembers the id it was made on.
    return decisions.get(f.id) or decisions.get((f.extra or {}).get("decision_from") or "")


def finding_out(f: Finding, decisions: dict[str, DecisionInfo] | None = None, cls=FindingOut, **extra_fields):
    ex = f.extra or {}
    claims = ex.get("claims") or []
    cits = [
        CitationOut(id=c.id, file_id=c.file_id, filename=c.file.filename if c.file else None,
                    file_type=c.file.type if c.file else None, location=c.location, locator=parse_locator(c.location),
                    quoted_snippet=c.quoted_snippet, verification_status=c.verification_status,
                    verification_note=c.verification_note, claim=claims[i] if i < len(claims) else None)
        for i, c in enumerate(f.citations)
    ]
    certainty = ex.get("certainty") if ex.get("certainty") in ("direct", "paraphrase", "inferred") else None
    return cls(
        id=f.id, case_id=f.case_id, finding_type=f.finding_type, text=f.text, kind=f.kind, certainty=certainty,
        confidence=f.confidence, verification_status=f.verification_status, officer_decision=f.officer_decision,
        decision=_decision(f, decisions), raw_time=f.raw_time, time_basis=f.time_basis,
        media_offset_seconds=f.media_offset_seconds, event_time=f.event_time, time_approximate=f.time_approximate,
        polarity=ex.get("polarity") if f.finding_type == "event" else None, procedural=bool(ex.get("procedural")),
        produced_by=f.produced_by, extra=ex, created_at=f.created_at, citations=cits, **extra_fields,
    )


def contradiction_out(f: Finding, decisions) -> ContradictionOut:
    ex = f.extra or {}
    return finding_out(f, decisions, ContradictionOut, aspect=ex.get("aspect"), times=ex.get("times") or [],
                       checks=ex.get("checks") or [])


def gap_out(f: Finding, decisions) -> GapOut:
    ex = f.extra or {}
    return finding_out(f, decisions, GapOut, references=ex.get("references") or [],
                       evidence_kind=ex.get("evidence_kind") or [])


def link_out(f: Finding, decisions) -> LinkOut:
    ex = f.extra or {}
    return finding_out(f, decisions, LinkOut, link_type=ex.get("link_type"), items=ex.get("items") or [],
                       entity_ids=ex.get("entity_ids") or [], consistent_points=ex.get("consistent_points") or [],
                       inconsistent_points=ex.get("inconsistent_points") or [])


# ---------------- pipeline ----------------
def case_pipeline_status(db: Session, case_id: str, running: bool) -> str:
    """not_run | running | done | done_with_errors | failed, from the latest run's stages."""
    if running:
        return "running"
    latest = db.scalars(select(PipelineStage).where(PipelineStage.case_id == case_id)
                        .order_by(PipelineStage.updated_at.desc()).limit(1)).first()
    if latest is None:
        return "not_run"
    stages = db.scalars(select(PipelineStage).where(PipelineStage.run_id == latest.run_id)).all()
    statuses = {s.status for s in stages}
    if statuses & {"pending", "running", "rate_limited"}:
        return "running"  # e.g. stage rows of a run that is still being set up
    if "failed" not in statuses:
        return "done"
    extract = [s for s in stages if s.stage == "extract"]
    if extract and all(s.status == "failed" for s in extract):
        return "failed"
    return "done_with_errors"


# ---------------- timeline helpers ----------------
def event_entities(events: list[Finding], mentions: list[Finding]) -> dict[str, list[str]]:
    """event id -> entity ids mentioned at the same source location (same file, overlapping lines/time)."""
    by_file: dict[str, list[tuple[Locator, str]]] = defaultdict(list)
    for m in mentions:
        eid = (m.extra or {}).get("entity_id")
        for c in m.citations[:1]:
            if eid:
                by_file[c.file_id].append((parse_locator(c.location), eid))
    out: dict[str, list[str]] = {}
    for e in events:
        ids: list[str] = []
        for c in e.citations[:1]:
            loc = parse_locator(c.location)
            for mloc, eid in by_file.get(c.file_id, []):
                if eid not in ids and _overlaps(loc, mloc):
                    ids.append(eid)
        out[e.id] = ids
    return out


# ---------------- graph ----------------
def build_graph(db: Session, case_id: str) -> tuple[list[GraphNode], list[GraphEdge]]:
    files = db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)
                       .order_by(EvidenceFile.uploaded_at)).all()
    ents = db.scalars(select(Entity).where(Entity.case_id == case_id).order_by(Entity.entity_type, Entity.name)).all()
    links = db.scalars(select(EntityLink).where(EntityLink.case_id == case_id)).all()
    findings = db.scalars(select(Finding).where(Finding.case_id == case_id)).all()

    file_findings: dict[str, list[str]] = defaultdict(list)
    ent_findings: dict[str, list[str]] = defaultdict(list)
    for f in findings:
        for c in f.citations[:1]:
            if f.finding_type in ("event", "entity"):
                file_findings[c.file_id].append(f.id)
        eid = (f.extra or {}).get("entity_id")
        if f.finding_type == "entity" and eid:
            ent_findings[eid].append(f.id)
        for e in (f.extra or {}).get("entity_ids") or []:
            ent_findings[e].append(f.id)

    nodes = [GraphNode(id=f"file:{f.id}", node_type="evidence", label=f.filename, file_type=f.type, ref_id=f.id,
                       attributes={"sha256": f.sha256_hash, "processing_status": f.processing_status},
                       finding_ids=file_findings.get(f.id, []))
             for f in files]
    nodes += [GraphNode(id=f"entity:{e.id}", node_type="entity", label=e.name, entity_type=e.entity_type, ref_id=e.id,
                        attributes={**(e.attributes or {}), "aliases": e.aliases or [],
                                    "description": e.description},
                        finding_ids=ent_findings.get(e.id, []))
              for e in ents]
    node_ids = {n.id for n in nodes}

    edges: list[GraphEdge] = []
    for l in links:
        src = f"entity:{l.entity_id}"
        if l.target_file_id:
            tgt, etype, label = f"file:{l.target_file_id}", "mentioned_in", "mentioned in"
        elif l.target_entity_id:
            tgt, etype, label = f"entity:{l.target_entity_id}", "relation", l.relation
        else:
            continue
        if src in node_ids and tgt in node_ids:
            edges.append(GraphEdge(id=f"link:{l.id}", source=src, target=tgt, edge_type=etype, label=label,
                                   finding_id=l.finding_id))
    seen = set()
    for f in findings:
        if f.finding_type == "contradiction":
            fids = list(dict.fromkeys(c.file_id for c in f.citations))
            pairs = [(fids[i], fids[j]) for i in range(len(fids)) for j in range(i + 1, len(fids))]
            for a, b in pairs:
                edges.append(GraphEdge(id=f"contradiction:{f.id}:{a}:{b}", source=f"file:{a}", target=f"file:{b}",
                                       edge_type="contradiction", label=(f.extra or {}).get("aspect") or "contradiction",
                                       finding_id=f.id, officer_decision=f.officer_decision))
        elif f.finding_type == "link":
            ent_ids = [e for e in (f.extra or {}).get("entity_ids") or [] if f"entity:{e}" in node_ids]
            if len(ent_ids) >= 2:
                ends = [f"entity:{e}" for e in ent_ids]
            else:  # a link between events: connect the files
                ends = [f"file:{x}" for x in dict.fromkeys(c.file_id for c in f.citations)]
            for i in range(len(ends)):
                for j in range(i + 1, len(ends)):
                    key = (f.id, ends[i], ends[j])
                    if key in seen:
                        continue
                    seen.add(key)
                    edges.append(GraphEdge(id=f"possible_link:{f.id}:{i}:{j}", source=ends[i], target=ends[j],
                                           edge_type="possible_link",
                                           label=((f.extra or {}).get("link_type") or "possible link").replace("_", " "),
                                           finding_id=f.id, officer_decision=f.officer_decision))
    return nodes, edges


# ---------------- report / ask citations ----------------
def claim_citation(f: Finding, c) -> dict:
    """A finding's citation in the report/ask shape (ClaimCitation = CitationOut + finding_id/citation_id)."""
    claims = (f.extra or {}).get("claims") or []
    i = next((n for n, x in enumerate(f.citations) if x is c), None)
    return {"id": c.id, "claim": claims[i] if i is not None and i < len(claims) else None,
            "finding_id": f.id, "citation_id": c.id, "file_id": c.file_id,
            "filename": c.file.filename if c.file else "", "file_type": c.file.type if c.file else "document",
            "location": c.location, "locator": parse_locator(c.location).model_dump(),
            "quoted_snippet": c.quoted_snippet, "verification_status": c.verification_status,
            "verification_note": c.verification_note}


def quote_citation(file: EvidenceFile, location: str, quote: str, status: str, note: str) -> dict:
    """A direct quote of a source (Ask agent), already checked against the source."""
    from schemas import quote_citation_id

    return {"id": quote_citation_id(file.id, location, quote), "claim": None,
            "finding_id": None, "citation_id": None, "file_id": file.id, "filename": file.filename,
            "file_type": file.type, "location": location, "locator": parse_locator(location).model_dump(),
            "quoted_snippet": quote, "verification_status": status, "verification_note": note}
