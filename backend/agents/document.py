"""Document agent: PDFs and text files (FIRs, statements, forensic reports), Hindi and English.

One job: read one document and return events, entities and mentions of other evidence, each with a
page/line citation and a verbatim quoted snippet.
"""
from __future__ import annotations

from pathlib import Path

from agents.common import (
    CERTAINTY_CONFIDENCE,
    FAILED_CITATION_CONFIDENCE,
    GUARDRAILS,
    DocumentExtraction,
    TextCitation,
    certainty_kind,
    clean_snippet,
    make_finding,
    text_location,
)
from agents.rules import clean_name, is_procedural, neutral_role, rule_certainty
from db import utcnow
from snippets import check_citation, find_elsewhere_range
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding
from storage import processed_path
from textsource import SourceText, extract

AGENT = "document"
PROMPT_VERSION = "document-v2"

INSTRUCTIONS = """Read the case document below and extract:
1. events: one event per distinct action, observation or time. Never combine two actions into one event,
   even when they are in the same sentence. For example "At 9:10 PM I saw a man near the bike. He bent down
   near the handle, then started the bike and rode it away" is THREE events: the man seen near the bike, the
   man bending down near the handle, and the man riding the bike away. Each gets the time that applies to it
   (raw_time copied exactly as written; if the time is stated once for a sequence, repeat it for each event
   of that sequence). Keep each quote to the words that support that one event.
2. Negative statements are events too: when the source says something did NOT happen, was NOT seen or was
   NOT found ("I did not see anyone take the motorcycle", "no usable fingerprints were found"), extract it as
   an event with polarity "negative".
3. entities: every person, vehicle, phone number, place, object and organisation mentioned. One entry per
   mention that adds information; include identifiers such as registration or phone numbers.
4. evidence_references: other evidence the document mentions (cameras, footage, call records, exhibits sent
   to a lab, documents). Set status: "exists" if the source says it exists or may exist; "does_not_exist" if
   the source says there is no such evidence (for example "there is no camera outside my shop"); "unclear"
   otherwise.

Citations: the document is shown with markers like [p1 L12] at the start of each line. For every item give
the page and line range where it is stated, and copy quoted_snippet exactly from those lines (same language,
same script, same spelling and punctuation; do not translate; do not fix typos). Never copy the [pX Ly]
markers into quoted_snippet: when a quote spans two lines, join the text of the lines with a single space.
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


def apply_citation_check(f: Finding, c: TextCitation, src: SourceText) -> None:
    """Check the quote against the numbered source at the cited lines; a failed quote lowers confidence."""
    cit = f.citations[0]
    res = check_citation(cit.quoted_snippet, src, c.page, c.line_start, c.line_end)
    cit.verification_status = res.status
    cit.verification_note = f"{res.note} [{res.method}]" if res.method != "none" else res.note
    cit.verified_at = utcnow()
    f.verification_status = res.status
    if res.status == "failed":
        f.confidence = min(f.confidence, FAILED_CITATION_CONFIDENCE)


def to_findings(case_id: str, file: EvidenceFile, ex: DocumentExtraction, src: SourceText) -> list[Finding]:
    """Model output -> findings, with the deterministic rules applied (see agents/rules.py)."""
    out: list[Finding] = []
    for ev in ex.events:
        snippet = clean_snippet(ev.citation.quoted_snippet)
        certainty, reason = rule_certainty(ev.certainty, snippet, raw_time=ev.raw_time, texts=(ev.description,))
        f = make_finding(
            case_id=case_id, file=file, finding_type="event", text=ev.description, kind=certainty_kind(certainty),
            confidence=CERTAINTY_CONFIDENCE[certainty], location=text_location(ev.citation), snippet=snippet,
            produced_by=AGENT, raw_time=ev.raw_time,
            extra={"date_text": ev.date_text, "place": ev.place, "participants": ev.participants,
                   "polarity": ev.polarity, "certainty": certainty, "certainty_model": ev.certainty,
                   "certainty_rule": reason, "snippet_en": ev.citation.snippet_en,
                   "procedural": is_procedural(ev.description, snippet, ev.citation.snippet_en)},
        )
        apply_citation_check(f, ev.citation, src)
        out.append(f)
    for seq, en in enumerate(ex.entities):
        name, fields = clean_name(en.name)
        name_en, fields_en = clean_name(en.name_en or en.name)
        snippet = clean_snippet(en.citation.quoted_snippet)
        certainty, reason = rule_certainty(en.certainty, snippet, texts=tuple(en.identifiers))
        text = f"{en.entity_type.capitalize()}: {name_en or name}" + (f" ({en.description})" if en.description else "")
        role, role_changed = neutral_role(en.role)
        extra = {"entity_type": en.entity_type, "name": name, "name_en": name_en, "role": role,
                 "identifiers": en.identifiers, "appearance_only": en.appearance_only, "certainty": certainty,
                 "certainty_model": en.certainty, "certainty_rule": reason,
                 "description": en.description, "snippet_en": en.citation.snippet_en, "seq": seq}
        if role_changed:
            extra["role_model"] = en.role
        if fields or fields_en:
            extra["raw_name"] = en.name_en or en.name
            extra["name_fields"] = fields_en or fields
        f = make_finding(
            case_id=case_id, file=file, finding_type="entity", text=text, kind=certainty_kind(certainty),
            confidence=CERTAINTY_CONFIDENCE[certainty], location=text_location(en.citation), snippet=snippet,
            produced_by=AGENT, extra=extra,
        )
        apply_citation_check(f, en.citation, src)
        out.append(f)
    return out


def checked_dump(ex: DocumentExtraction, src: SourceText) -> dict:
    """Model output as saved to <file>.document.json, with evidence references checked like findings.

    Evidence references are not findings (they feed Phase 4 gap detection), so their citations are checked
    here: the quote is cleaned of [pX Ly] markers and looked up at the cited lines; if it is somewhere else
    nearby, the line range is corrected (the model's range is kept in citation_check.model_location).
    """
    data = ex.model_dump(mode="json")
    for ref in data["evidence_references"]:
        c = ref["citation"]
        c["quoted_snippet"] = clean_snippet(c["quoted_snippet"])
        model_loc = text_location(TextCitation(**c))
        res = check_citation(c["quoted_snippet"], src, c["page"], c["line_start"], c["line_end"])
        check = {"status": res.status, "method": res.method, "note": res.note, "model_location": model_loc,
                 "corrected": False}
        if res.status == "failed" and src.has_text_layer:
            span = max(c["line_end"] or c["line_start"], c["line_start"]) - c["line_start"] + 1
            where = find_elsewhere_range(c["quoted_snippet"], src, span + 2)
            if where:
                c["page"], c["line_start"], c["line_end"] = where
                check.update(status="verified", corrected=True,
                             note=f"Quote is at {text_location(TextCitation(**c))}; model cited {model_loc}")
        ref["citation_check"] = check
    return data
