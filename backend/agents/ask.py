"""Ask agent (standard tier): answers an officer's question (Hindi or English) from this case's evidence only.

Context: numbered findings (F1.., rejected and procedural ones left out), the numbered text of every document
([D1 p1 L12] lines) and every audio transcript ([A1 00:17-00:19] segments). The model returns whether the
evidence answers the question, the answer in the question's language, the finding ids it used and direct
quotes (source id + location + exact quote). Code then:
- attaches the citations of the cited findings;
- re-checks every quote: documents with the snippet checker at the cited lines, audio against the transcript
  at the cited time; quotes that fail are dropped with a warning;
- flags an answer that claims to answer (yes/partly) but has no valid citation ("uncited");
- when a cited finding or place is part of a recorded contradiction and the answer does not cite every side,
  adds a warning and the contradiction's sources (ask-v2: the prompt also asks for both sides);
- replaces loaded words and refuses statements of guilt or innocence.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from agents.common import GUARDRAILS, MediaQuote, judges_guilt, neutral_text
from agents.timeline import display_time
from gemini_client import GeminiClient, StatusCallback
from models import EvidenceFile, Finding
from snippets import check_citation

AGENT = "ask"
PROMPT_VERSION = "ask-v2"
GUILT_REPLY = {"en": "CaseMind does not assess guilt or innocence; that is for the investigating officer and the court.",
               "hi": "CaseMind दोष या निर्दोषता तय नहीं करता; यह जांच अधिकारी और न्यायालय का काम है।"}
UNCITED_WARNING = "Uncited answer: no citation supports it. Treat it as unverified."
CONFLICT_WARNING = ("The evidence conflicts on this point and the answer did not cite every side: {text} "
                    "The conflicting sources have been added to the citations.")


class SourceQuote(BaseModel):
    source_id: str = Field(description="D1, D2... (documents) or A1, A2... (audio transcripts)")
    location: str = Field(description="Documents: 'p1 L12' or 'p1 L12-13'. Audio: 'MM:SS-MM:SS'")
    quote: str = Field(description="Exact words copied from that location, in the original language and script")


class AskDraft(BaseModel):
    answerable: Literal["yes", "partly", "no"] = Field(
        description="yes = the evidence answers it; partly = only in part; no = the evidence does not say")
    answer: str = Field(description="The answer in the language and script of the question. If answerable is "
                                    "'no', say plainly that the evidence does not contain this")
    finding_ids: list[str] = Field(description="Finding ids (F1...) the answer rests on")
    quotes: list[SourceQuote] = Field(description="Direct quotes from documents/transcripts that support the answer")


INSTRUCTIONS = """Answer the officer's question using ONLY the evidence of this case below: numbered findings
(F...), document lines ([D1 p1 L12]) and audio transcript segments ([A1 00:17-00:19]).

Rules:
- Every statement in the answer must be supported. List the finding ids you used in finding_ids, and copy
  exact supporting words into quotes (source id, location, exact quote in the original script).
- If the evidence does not answer the question, set answerable to "no" and say so plainly. Do not guess,
  and do not use outside knowledge. If it answers only part, set "partly" and say what is missing.
- If the sources disagree on what is asked (for example different times, places, people or descriptions for
  the same thing), do not choose one version. Say plainly that the evidence conflicts, give each version with
  its source, and cite every side: the finding ids of each side (and of the contradiction finding, if one is
  listed) in finding_ids, and a quote from each side in quotes.
- Mention when something is only an inference, is uncertain or is still pending officer review.
- Answer in the language and script of the question: Hindi questions in Hindi (Devanagari), English
  questions in English. Keep it short: 1 to 4 sentences.
- Use neutral language. Never call anyone a suspect, thief, culprit or accused (even if the question does),
  and never state guilt or innocence. People seen in photos or video are described by appearance only.
"""


@dataclass
class AskInput:
    findings: dict[str, Finding]
    documents: dict[str, tuple[EvidenceFile, object]]  # D id -> (file, SourceText)
    audio: dict[str, tuple[EvidenceFile, dict]]  # A id -> (file, saved audio.json)
    files: dict[str, EvidenceFile] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)  # sources that could not be read (reported as warnings)


def is_hindi(s: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", s or ""))


def mock_key(question: str) -> str:
    """Mock mode: canned answers are keyed by a hash of the normalised question."""
    q = re.sub(r"\s+", " ", unicodedata.normalize("NFC", question).strip().casefold())
    return "q_" + hashlib.sha256(q.encode("utf-8")).hexdigest()[:12]


def build_input(files: list[EvidenceFile], findings: list[Finding], processed_dir: Path) -> AskInput:
    from agents.document import load_source
    from storage import processed_path

    kept = [f for f in findings if f.officer_decision != "rejected" and not (f.extra or {}).get("procedural")
            and f.finding_type in ("event", "entity", "contradiction", "gap", "link")]
    order = {"contradiction": 0, "gap": 1, "link": 2, "event": 3, "entity": 4}
    kept.sort(key=lambda f: (order[f.finding_type], f.event_time is None, f.event_time or f.created_at, f.text))
    docs, auds, skipped = {}, {}, []
    for f in sorted(files, key=lambda x: x.filename):
        if f.type == "document":
            try:
                docs[f"D{len(docs) + 1}"] = (f, load_source(f, processed_dir))
            except Exception as e:  # unreadable document: its findings are still used; the answer says so
                skipped.append(f"{f.filename} (text unreadable: {type(e).__name__})")
        elif f.type == "audio":
            p = processed_path(processed_dir, f.case_id, f.id, "audio.json")
            if p.exists():
                try:
                    auds[f"A{len(auds) + 1}"] = (f, json.loads(p.read_text(encoding="utf-8")))
                except Exception as e:
                    skipped.append(f"{f.filename} (transcript unreadable: {type(e).__name__})")
            elif f.processing_status == "done":
                skipped.append(f"{f.filename} (transcript missing)")
    return AskInput(findings={f"F{i}": f for i, f in enumerate(kept, start=1)}, documents=docs, audio=auds,
                    files={f.id: f for f in files}, skipped=skipped)


def build_prompt(inp: AskInput, question: str) -> str:
    lines = ["<findings>"]
    for k, f in inp.findings.items():
        t = display_time((f.extra or {}).get("time") or {}) if f.finding_type == "event" else ""
        src = "; ".join(f"{inp.files[c.file_id].filename if c.file_id in inp.files else '?'} {c.location}"
                        for c in f.citations[:3])
        tags = [f.finding_type, f.kind, f.verification_status]
        if f.officer_decision == "pending":
            tags.append("pending officer review")
        lines.append(f"{k} | {', '.join(tags)} | {t} | {f.text} | {src}")
    lines.append("</findings>")
    for k, (f, src) in inp.documents.items():
        lines.append(f"<document id={k} name={f.filename}>")
        for p, page in enumerate(src.pages, start=1):
            lines += [f"[{k} p{p} L{i}] {txt}" for i, txt in enumerate(page, start=1) if txt.strip()]
        lines.append("</document>")
    for k, (f, data) in inp.audio.items():
        lines.append(f"<transcript id={k} name={f.filename}>")
        lines += [f"[{k} {s.get('start')}-{s.get('end')}] {s.get('speaker')}: {s.get('text')}"
                  for s in data.get("transcript", [])]
        lines.append("</transcript>")
    return f"{INSTRUCTIONS}\n" + "\n".join(lines) + f"\n<question>\n{question}\n</question>"


def run(inp: AskInput, question: str, client: GeminiClient, *, on_status: StatusCallback | None = None,
        max_retries: int | None = None) -> AskDraft:
    return client.generate_structured(
        agent=AGENT, schema=AskDraft, prompt=build_prompt(inp, question), system_instruction=GUARDRAILS,
        mock_key=mock_key(question), on_status=on_status, prompt_version=PROMPT_VERSION, max_retries=max_retries,
    )


_DOC_LOC = re.compile(r"^p(\d+)\s*L(\d+)(?:\s*-\s*(?:L)?(\d+))?$")
_AUD_LOC = re.compile(r"^(\d+:\d{2}(?::\d{2})?)(?:\s*-\s*(\d+:\d{2}(?::\d{2})?))?$")


def check_quote(inp: AskInput, q: SourceQuote) -> tuple[EvidenceFile | None, str, str, str]:
    """-> (file, location as stored on citations, status, note)."""
    sid, loc = q.source_id.strip(), q.location.strip()
    if sid in inp.documents:
        f, src = inp.documents[sid]
        m = _DOC_LOC.match(loc)
        if not m:
            return f, loc, "failed", f"Unreadable location '{loc}'"
        a = int(m.group(2))
        b = int(m.group(3) or a)
        res = check_citation(q.quote, src, int(m.group(1)), a, b)
        return f, f"p{m.group(1)} L{a}" + (f"-{b}" if b != a else ""), res.status, res.note
    if sid in inp.audio:
        from agents.audio import check_quote as audio_check
        from agents.common import AudioExtraction

        f, data = inp.audio[sid]
        m = _AUD_LOC.match(loc)
        if not m:
            return f, loc, "failed", f"Unreadable location '{loc}'"
        start, end = m.group(1), m.group(2) or m.group(1)
        status, note = audio_check(MediaQuote(start=start, end=end, quote=q.quote),
                                   AudioExtraction.model_validate(data))
        return f, f"audio {start}-{end}", status, note
    return None, loc, "failed", f"Unknown source id '{sid}'"


_REFS = re.compile(r"\s*\[(?:[DA]\d+|F\d+)(?:[\s,;]+(?:p\d+\s*L\d+(?:-\d+)?|\d+:\d{2}(?:-\d+:\d{2})?|F\d+))*\]"
                   r"|\s*\((?:F\d+(?:\s*,\s*)?)+\)")


def strip_refs(s: str) -> str:
    """Drop the prompt's internal source tags ('[D3 p1 L12-15]', '[A1 00:17-00:19]', '(F12)') from an answer: the
    citations carry the sources."""
    return re.sub(r"\s+([.,;:])", r"\1", _REFS.sub("", s)).strip()


def _dedupe(citations: list[dict]) -> list[dict]:
    """One chip per place (a contradiction, its events and entity mentions often share a place); the answer's
    finding_ids still list every finding."""
    seen, out = set(), []
    for c in citations:
        key = (c["file_id"], c["location"])
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def to_answer(inp: AskInput, question: str, draft: AskDraft, citation_out, quote_out) -> dict:
    """-> dict with answer, answerable, cited, warnings, citations (API shape without id/time/model)."""
    warnings: list[str] = []
    hi = is_hindi(question)
    answer, changed = neutral_text(strip_refs(draft.answer.strip()))
    if changed:
        warnings.append("Loaded wording in the answer was replaced with neutral wording.")
    if judges_guilt(answer):
        answer = GUILT_REPLY["hi" if hi else "en"]
        warnings.append("The draft answer judged guilt or innocence and was replaced.")
    ids = [i.strip() for i in dict.fromkeys(draft.finding_ids) if i.strip() in inp.findings]
    bad = [i for i in draft.finding_ids if i.strip() not in inp.findings]
    if bad:
        warnings.append(f"Unknown finding ids ignored: {', '.join(bad)}")
    citations = [citation_out(inp.findings[i], c) for i in ids for c in inp.findings[i].citations]
    failed = 0
    for q in draft.quotes:
        f, loc, status, note = check_quote(inp, q)
        if f is None or status == "failed":
            failed += 1
            continue
        if any(c["file_id"] == f.id and c["location"] == loc for c in citations):
            continue  # same place as a finding's citation already attached
        citations.append(quote_out(f, loc, q.quote, status, note))
    if failed:
        warnings.append(f"{failed} quote(s) were not found in the source at the cited place and were removed.")
    conflicts = check_conflicts(inp, ids, citations, citation_out, warnings)
    citations = _dedupe(citations)
    if inp.skipped:
        warnings.append("Not available for this answer: " + "; ".join(inp.skipped))
    answerable = draft.answerable
    uncited = answerable != "no" and not citations
    if uncited:
        warnings.append(UNCITED_WARNING)
    return {"answer": answer, "answerable": answerable, "cited": bool(citations), "uncited": uncited,
            "warnings": warnings, "finding_ids": [inp.findings[k].id for k in ids], "citations": citations,
            "conflicts": conflicts}


def check_conflicts(inp: AskInput, ids: list[str], citations: list[dict], citation_out, warnings: list[str]) -> list[dict]:
    """Recorded contradictions that the answer touches (cites one of its findings, or a place overlapping one of
    its sources). When the answer does not cover every side, add a warning and the uncovered sides' citations
    (the contradiction is added to the finding ids). Mutates ids/citations."""
    from views import _overlaps, parse_locator

    cited_ids = {inp.findings[k].id for k in ids}
    places = [(c["file_id"], parse_locator(c["location"])) for c in citations]

    def covered(c) -> bool:
        loc = parse_locator(c.location)
        return any(fid == c.file_id and _overlaps(loc, other) for fid, other in places)

    out = []
    for k, f in list(inp.findings.items()):
        if f.finding_type != "contradiction":
            continue
        sources = set((f.extra or {}).get("source_finding_ids") or [])
        sides = [covered(c) for c in f.citations]
        if not (f.id in cited_ids or cited_ids & sources or any(sides)):
            continue
        both = f.id in cited_ids or (len(sources) >= 2 and sources <= cited_ids) or (bool(sides) and all(sides))
        out.append({"finding_id": f.id, "text": f.text, "both_sides_cited": both})
        if not both:
            warnings.append(CONFLICT_WARNING.format(text=f.text))
            ids.append(k)
            citations.extend(citation_out(f, c) for c, cov in zip(f.citations, sides) if not cov)
    return out
