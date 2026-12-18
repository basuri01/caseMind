"""Document agent: PDFs and text files (FIRs, statements, forensic reports), Hindi and English.

One job: read one document and return events, entities and mentions of other evidence, each with a
page/line citation and a verbatim quoted snippet.
"""
from __future__ import annotations

from pathlib import Path

from agents.common import GUARDRAILS, DocumentExtraction, clean_snippet, make_finding, text_location
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding
from storage import processed_path
from textsource import SourceText, extract

AGENT = "document"
PROMPT_VERSION = "document-v1"

INSTRUCTIONS = """Read the case document below and extract:
1. events: every distinct action or occurrence the document reports (parking, seeing someone, a theft being
   discovered, a call being made, a shop closing, an inspection, items being found, etc.). Keep the time
   exactly as the document writes it in raw_time.
2. entities: every person, vehicle, phone number, place, object and organisation mentioned. One entry per
   mention that adds information; include identifiers such as registration or phone numbers.
3. evidence_references: any other evidence the document mentions that may or may not have been collected
   (for example a CCTV camera, call records, an exhibit sent to a lab).

Citations: the document is shown with markers like [p1 L12] at the start of each line. For every item give
the page and line range where it is stated, and copy quoted_snippet exactly from those lines (same language,
same script, same spelling and punctuation; do not include the markers; do not translate; do not fix typos).
"""

SCANNED_INSTRUCTIONS = """The attached PDF has no text layer (it is scanned). Extract events, entities and
evidence_references as described. For citations give the page number, set line_start and line_end to 0,
and copy quoted_snippet exactly as printed on the page in its original language and script.
"""


def load_source(file: EvidenceFile, processed_dir: Path) -> SourceText:
    """Extract numbered text once and save it next to the other processed outputs (original untouched)."""
    out = processed_path(processed_dir, file.case_id, file.id, "text.json")
    if out.exists():
        return SourceText.from_json(out.read_text(encoding="utf-8"))
    src = extract(file.storage_path, file.mime_type)
    out.write_text(src.to_json(), encoding="utf-8")
    return src


def run(
    file: EvidenceFile, client: GeminiClient, processed_dir: Path, *, force: bool = False,
    on_status: StatusCallback | None = None,
) -> DocumentExtraction:
    src = load_source(file, processed_dir)
    mock_key = Path(file.filename).stem
    if src.has_text_layer:
        prompt = f"{INSTRUCTIONS}\nDocument file name: {file.filename}\n\n<document>\n{src.marked()}\n</document>"
        files: list[FileInput] = []
    else:
        prompt = f"{INSTRUCTIONS}\n{SCANNED_INSTRUCTIONS}\nDocument file name: {file.filename}"
        files = [FileInput(path=Path(file.storage_path), mime_type=file.mime_type, display_name=file.filename,
                           sha256=file.sha256_hash)]
    result = client.generate_structured(
        agent=AGENT, schema=DocumentExtraction, prompt=prompt, system_instruction=GUARDRAILS, files=files,
        mock_key=mock_key, on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
    )
    return result


def to_findings(case_id: str, file: EvidenceFile, ex: DocumentExtraction) -> list[Finding]:
    out: list[Finding] = []
    for ev in ex.events:
        out.append(make_finding(
            case_id=case_id, file=file, finding_type="event", text=ev.description, kind=ev.kind,
            confidence=ev.confidence, location=text_location(ev.citation), snippet=clean_snippet(ev.citation.quoted_snippet),
            produced_by=AGENT, raw_time=ev.raw_time,
            extra={"date_text": ev.date_text, "place": ev.place, "participants": ev.participants,
                   "snippet_en": ev.citation.snippet_en},
        ))
    for seq, en in enumerate(ex.entities):
        label = en.name_en or en.name
        text = f"{en.entity_type.capitalize()}: {label}" + (f" ({en.description})" if en.description else "")
        out.append(make_finding(
            case_id=case_id, file=file, finding_type="entity", text=text, kind="observation", confidence=0.9,
            location=text_location(en.citation), snippet=clean_snippet(en.citation.quoted_snippet), produced_by=AGENT,
            extra={"entity_type": en.entity_type, "name": en.name, "name_en": en.name_en, "role": en.role,
                   "identifiers": en.identifiers, "appearance_only": en.appearance_only,
                   "description": en.description, "snippet_en": en.citation.snippet_en, "seq": seq},
        ))
    return out
