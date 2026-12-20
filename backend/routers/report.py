from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from audit import log_event
from config import settings
from db import get_db
from errors import api_error
from models import AskEntry, Case, EvidenceFile, Finding, FindingCitation, Report
from routers.cases import get_case_or_404
from schemas import AskIn, AskOut, ReportOut
from views import claim_citation, quote_citation

router = APIRouter(tags=["report"])


def _ready(db: Session, case_id: str) -> tuple[list[EvidenceFile], list[Finding]]:
    from agents.orchestrator import is_running

    if is_running(case_id):
        raise api_error(409, "pipeline_running", "The analysis is running; try again when it has finished.")
    files = list(db.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)))
    findings = list(db.scalars(select(Finding).where(Finding.case_id == case_id)
                               .options(selectinload(Finding.citations).selectinload(FindingCitation.file))))
    if not any(f.finding_type == "event" for f in findings):
        raise api_error(409, "not_ready", "This case has no analysis yet: run the analysis first.")
    return files, findings


def _model_name(client, agent: str) -> str:
    return "mock" if settings.mock_gemini else (client.model_for(agent, None) or None)


@router.post("/cases/{case_id}/report", response_model=ReportOut, status_code=201)
def generate_report(case_id: str, force: bool = False, db: Session = Depends(get_db)):
    """Generate a new cited report (1 heavy-model request; can take a minute in real mode). Rejected findings are
    left out; uncited claims are dropped. force=true bypasses the Gemini cache."""
    from agents import report
    from gemini_client import GeminiError, get_client

    case = get_case_or_404(db, case_id)
    files, findings = _ready(db, case_id)
    inp = report.build_input(case, files, findings)
    client = get_client()
    try:
        draft = report.run(inp, client, force=force, max_retries=client.cfg.gemini_interactive_max_retries)
    except GeminiError as e:
        raise api_error(502, "upstream_error", e.message, {"kind": e.kind}) from e
    sections, dropped = report.to_report(inp, draft, claim_citation)
    row = Report(case_id=case_id, model=_model_name(client, report.AGENT))
    db.add(row)
    db.flush()
    cited_ids = {fid for s in sections for c in s["claims"] for fid in c["finding_ids"]}
    content = ReportOut(
        id=row.id, case_id=case_id, case_title=case.title, incident_date=case.incident_date, timezone=case.timezone,
        created_at=row.created_at, model=row.model, disclaimer=report.DISCLAIMER,
        files=[{"file_id": f.id, "filename": f.filename, "type": f.type, "sha256": f.sha256_hash}
               for f in sorted(files, key=lambda x: x.filename)],
        sections=sections, dropped=dropped, dropped_count=len(dropped), excluded_rejected=inp.excluded_rejected,
        pending_review_count=sum(1 for f in findings if f.id in cited_ids and f.officer_decision == "pending"),
    )
    row.content = content.model_dump(mode="json")
    log_event(db, "report_generate", case_id=case_id, target_type="report", target_id=row.id,
              details={"model": row.model, "claims": sum(len(s["claims"]) for s in sections),
                       "dropped": len(dropped), "excluded_rejected": inp.excluded_rejected}, commit=False)
    db.commit()
    return content


def _latest(db: Session, case_id: str) -> Report:
    get_case_or_404(db, case_id)
    row = db.scalars(select(Report).where(Report.case_id == case_id).order_by(Report.created_at.desc())
                     .limit(1)).first()
    if row is None:
        raise api_error(404, "not_available", "No report yet: generate one first.")
    return row


@router.get("/cases/{case_id}/report", response_model=ReportOut)
def get_report(case_id: str, db: Session = Depends(get_db)):
    """The latest report, with every claim's citations."""
    return ReportOut.model_validate(_latest(db, case_id).content)


@router.get("/cases/{case_id}/report/markdown", response_class=Response,
            responses={200: {"description": "The latest report as Markdown (UTF-8)",
                             "content": {"text/markdown": {"schema": {"type": "string"}}}}})
def report_markdown(case_id: str, db: Session = Depends(get_db)):
    """Download the latest report as a Markdown file. Audited as an export."""
    from agents.report import render_markdown

    row = _latest(db, case_id)
    md = render_markdown(row.content)
    log_event(db, "export", case_id=case_id, target_type="report", target_id=row.id,
              details={"format": "markdown", "bytes": len(md.encode("utf-8"))})
    stamp = row.created_at.astimezone(timezone.utc).strftime("%Y%m%d-%H%M")
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="casemind-report-{stamp}.md"'})


@router.post("/cases/{case_id}/ask", response_model=AskOut)
def ask(case_id: str, body: AskIn, db: Session = Depends(get_db)):
    """Ask a question (Hindi or English) about the case. The answer uses only this case's findings and processed
    text, and every answer is checked for citations (1 standard-model request)."""
    from agents import ask as ask_agent
    from gemini_client import GeminiError, get_client

    get_case_or_404(db, case_id)
    files, findings = _ready(db, case_id)
    question = body.question.strip()
    inp = ask_agent.build_input(files, findings, settings.processed_dir)
    client = get_client()
    try:
        draft = ask_agent.run(inp, question, client, max_retries=client.cfg.gemini_interactive_max_retries)
    except GeminiError as e:
        raise api_error(502, "upstream_error", e.message, {"kind": e.kind}) from e
    out = ask_agent.to_answer(inp, question, draft, claim_citation, quote_citation)
    row = AskEntry(case_id=case_id, question=question, model=_model_name(client, ask_agent.AGENT))
    db.add(row)
    db.flush()
    result = AskOut(id=row.id, case_id=case_id, created_at=row.created_at, question=question, model=row.model, **out)
    row.content = result.model_dump(mode="json")
    log_event(db, "ask", case_id=case_id, target_type="ask", target_id=row.id,
              details={"question": question, "answerable": out["answerable"], "cited": out["cited"],
                       "citations": len(out["citations"]), "warnings": len(out["warnings"])}, commit=False)
    db.commit()
    return result


@router.get("/cases/{case_id}/ask", response_model=list[AskOut])
def ask_history(case_id: str, db: Session = Depends(get_db)):
    """Questions asked about this case and their answers, oldest first (for the chat view)."""
    get_case_or_404(db, case_id)
    rows = db.scalars(select(AskEntry).where(AskEntry.case_id == case_id).order_by(AskEntry.created_at)).all()
    return [AskOut.model_validate(r.content) for r in rows]
