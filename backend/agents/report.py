"""Report agent (heavy tier): a structured, cited case report for the officer.

The model sees numbered findings (F1..): contradictions, gaps, possible links and events (timeline order),
each with its officer decision, kind and verification status. Rejected findings and procedural events are
left out. The model writes claims per section, each citing finding ids; everything else is code:
- citations are attached from the cited findings (never written by the model);
- a claim with no valid finding id is dropped (counted and logged), as is a claim that judges guilt;
- loaded words (suspect, thief, चोर...) are replaced; labels come from the cited findings: pending officer
  review, inference, unverified / citation failed;
- a clock time in a claim that is not in its cited findings is flagged in the claim's checks.
The prompt holds general rules only (no case names, times or expected answers).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from agents.common import GUARDRAILS, judges_guilt, neutral_text
from agents.timeline import build_view, display_time
from agents.verification import worst
from gemini_client import GeminiClient, StatusCallback
from models import Case, EvidenceFile, Finding
from timeparse import parse_time

log = logging.getLogger("casemind.report")

AGENT = "report"
PROMPT_VERSION = "report-v1"
DISCLAIMER = "Investigative assistance only. Findings require officer verification."
SECTIONS = [("summary", "Summary"), ("timeline", "Timeline of key events"), ("contradictions", "Contradictions"),
            ("gaps", "Gaps: evidence mentioned but not uploaded"),
            ("possible_links", "Possible links (for officer verification)"), ("follow_ups", "Suggested follow-ups")]
TYPE_ORDER = {"contradiction": 0, "gap": 1, "link": 2}


class ModelClaim(BaseModel):
    text: str = Field(description="One sentence or two, in English, neutral")
    finding_ids: list[str] = Field(description="The finding ids (F1, F2...) this claim rests on; at least one")


class ReportDraft(BaseModel):
    summary: list[ModelClaim] = Field(description="3 to 6 claims: what was reported and the key evidence")
    timeline: list[ModelClaim] = Field(description="Key moments in time order, each starting with its time as given")
    contradictions: list[ModelClaim] = Field(description="One per contradiction finding: what each source says")
    gaps: list[ModelClaim] = Field(description="One per gap finding: what is mentioned but not uploaded")
    possible_links: list[ModelClaim] = Field(description="One per possible link, with the points against it")
    follow_ups: list[ModelClaim] = Field(description="Practical next steps for the officer, each citing the "
                                                     "findings that motivate it")


INSTRUCTIONS = """Write a case report for the investigating officer from the numbered findings below.
Use only these findings. Every claim lists the finding ids it rests on in finding_ids; a claim without a valid
id is deleted. Do not add any name, time, number, place or detail that is not in the cited findings.

Sections:
- summary: 3 to 6 claims: what was reported and the key evidence.
- timeline: the key moments in time order. Start each with the time exactly as given in the finding (keep
  "~", "±" and "AM/PM inferred"). Leave out minor or repeated events.
- contradictions: one claim per contradiction finding, stating what each source says, without deciding who
  is right.
- gaps: one claim per gap finding.
- possible_links: one claim per possible-link finding. Say "possibly", and include the points against it.
- follow_ups: practical next steps for the officer (obtain missing evidence, verify a detail, re-check a
  time), each citing the findings that motivate it.

Caution:
- Findings marked "pending officer review", "inference", "unverified" or "citation failed" are not
  established: word them cautiously ("according to ...", "possibly").
- Use neutral language. Never call anyone a suspect, thief, culprit, offender or accused, and never state or
  imply guilt or innocence.
- Describe people seen in photos or video by appearance only.
- Write in English. Quote Hindi only if needed, in Devanagari.
"""


@dataclass
class ReportInput:
    case: Case
    files: dict[str, EvidenceFile]
    findings: dict[str, Finding]  # F id -> finding
    excluded_rejected: int


def build_input(case: Case, files: list[EvidenceFile], findings: list[Finding]) -> ReportInput:
    fmap = {f.id: f for f in files}
    kept = [f for f in findings if f.officer_decision != "rejected"]
    rejected = len(findings) - len(kept)
    derived = sorted([f for f in kept if f.finding_type in TYPE_ORDER],
                     key=lambda f: (TYPE_ORDER[f.finding_type], f.created_at, f.text))
    events = [f for f in kept if f.finding_type == "event"]
    view = build_view(case, fmap, events, include_procedural=False)
    by_id = {e.id: e for e in events}
    ordered = [by_id[x["finding_id"]] for x in (*view["events"], *view["untimed"])]
    numbered = {f"F{i}": f for i, f in enumerate([*derived, *ordered], start=1)}
    return ReportInput(case=case, files=fmap, findings=numbered, excluded_rejected=rejected)


def status_labels(fs: list[Finding]) -> list[str]:
    labels = []
    if any(f.officer_decision == "pending" for f in fs):
        labels.append("pending officer review")
    if any(f.kind == "inference" for f in fs):
        labels.append("inference")
    w = worst([f.verification_status for f in fs])
    if w == "failed":
        labels.append("citation failed")
    elif w in ("unverified", "pending"):
        labels.append("unverified")
    return labels


def _finding_line(fid: str, f: Finding, files: dict[str, EvidenceFile]) -> str:
    t = (f.extra or {}).get("time") or {}
    when = display_time(t) if f.finding_type == "event" else ""
    status = ", ".join(status_labels([f])) or "approved, verified"
    srcs = "; ".join(f"{files[c.file_id].filename if c.file_id in files else '?'} {c.location}"
                     + (f' "{c.quoted_snippet[:160]}"' if c.quoted_snippet else "") for c in f.citations[:4])
    extra = ""
    ex = f.extra or {}
    if f.finding_type == "link":
        extra = (f" | for: {'; '.join(ex.get('consistent_points') or [])} | against: "
                 f"{'; '.join(ex.get('inconsistent_points') or []) or 'none listed'}")
    elif f.finding_type == "gap":
        extra = f" | missing: {'; '.join(ex.get('references') or [])}"
    return f"{fid} | {f.finding_type} | {status} | {when} | {f.text}{extra} | sources: {srcs}"


def build_prompt(inp: ReportInput) -> str:
    c = inp.case
    head = [f"Case: {c.title}", f"Incident date: {c.incident_date or 'not set'} ({c.timezone})",
            "Files: " + ", ".join(f"{f.filename} ({f.type})" for f in inp.files.values())]
    lines = [_finding_line(k, f, inp.files) for k, f in inp.findings.items()]
    return INSTRUCTIONS + "\n" + "\n".join(head) + "\n<findings>\n" + "\n".join(lines) + "\n</findings>"


def mock_key_for(files: dict[str, EvidenceFile]) -> str:
    return "+".join(sorted(Path(f.filename).stem for f in files.values()))


def run(inp: ReportInput, client: GeminiClient, *, force: bool = False,
        on_status: StatusCallback | None = None, max_retries: int | None = None) -> ReportDraft:
    return client.generate_structured(
        agent=AGENT, schema=ReportDraft, prompt=build_prompt(inp), system_instruction=GUARDRAILS,
        mock_key=mock_key_for(inp.files), on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
        max_retries=max_retries,
    )


# ---------------- checks ----------------
_CLOCK = re.compile(r"(?<![\d:])(\d{1,2})[:.](\d{2})(?![\d])")


def _clock_set(texts: list[str]) -> set[tuple[int, int]]:
    """(hour mod 12, minute) for every clock time in the texts, Hindi times included."""
    out = set()
    for t in texts:
        for h, m in _CLOCK.findall(t or ""):
            out.add((int(h) % 12, int(m)))
        pt = parse_time(t) if t else None
        if pt:
            for v in [*pt.start, *(pt.end or [])]:
                out.add(((v // 60) % 12, v % 60))
    return out


def unsupported_times(text: str, cited: list[Finding]) -> list[str]:
    """Clock times in a claim that appear in none of its cited findings (compared on a 12-hour clock)."""
    src: list[str] = []
    for f in cited:
        t = (f.extra or {}).get("time") or {}
        src += [f.text, f.raw_time or "", display_time(t) if t else "", *(c.quoted_snippet for c in f.citations),
                *((f.extra or {}).get("times") or [])]
    have = _clock_set(src)
    return [f"{h}:{m}" for h, m in _CLOCK.findall(text) if (int(h) % 12, int(m)) not in have]


def to_report(inp: ReportInput, draft: ReportDraft, citation_out) -> tuple[list[dict], list[dict]]:
    """-> (sections, dropped). citation_out(finding, citation) builds the API citation dict."""
    sections, dropped = [], []
    for key, title in SECTIONS:
        claims = []
        for n, mc in enumerate(getattr(draft, key), start=1):
            ids = [i.strip() for i in dict.fromkeys(mc.finding_ids) if i.strip() in inp.findings]
            text, changed = neutral_text(mc.text.strip())
            if not ids:
                dropped.append({"section": key, "text": mc.text, "reason": f"no valid finding id ({mc.finding_ids})"})
                continue
            if judges_guilt(text):
                dropped.append({"section": key, "text": mc.text, "reason": "states or implies guilt or innocence"})
                continue
            if not text:
                dropped.append({"section": key, "text": mc.text, "reason": "empty"})
                continue
            cited = [inp.findings[i] for i in ids]
            checks = []
            bad = [i for i in mc.finding_ids if i.strip() not in inp.findings]
            if bad:
                checks.append(f"unknown finding ids ignored: {', '.join(bad)}")
            if changed:
                checks.append("loaded wording replaced with neutral wording")
            times = unsupported_times(text, cited)
            if times:
                checks.append(f"time not found in the cited findings: {', '.join(times)}")
            labels = status_labels(cited)
            claims.append({
                "id": f"{key}-{len(claims) + 1}", "text": text, "finding_ids": [f.id for f in cited],
                "citations": [citation_out(f, c) for f in cited for c in f.citations],
                "pending_review": any(f.officer_decision == "pending" for f in cited),
                "inference": any(f.kind == "inference" for f in cited),
                "verification_status": worst([f.verification_status for f in cited]),
                "labels": labels, "checks": checks,
            })
        sections.append({"key": key, "title": title, "claims": claims})
    if dropped:
        log.warning("Report for case %s: %d uncited or invalid claims dropped", inp.case.id, len(dropped))
    return sections, dropped


# ---------------- Markdown ----------------
def render_markdown(r: dict) -> str:
    """The report as Markdown: claims with labels and numbered source notes (file, location, quote)."""
    out = [f"# Case report: {r['case_title']}", "", f"> **{r['disclaimer']}**", "",
           f"- Incident date: {r['incident_date'] or 'not set'} ({r['timezone']})",
           f"- Generated: {r['created_at']} by {r['model'] or 'unknown model'}",
           f"- Findings rejected by the officer and left out: {r['excluded_rejected']}",
           f"- Cited findings still pending officer review: {r['pending_review_count']}", "",
           "## Evidence files", "", "| File | Type | SHA-256 |", "|---|---|---|"]
    out += [f"| {f['filename']} | {f['type']} | `{f['sha256']}` |" for f in r["files"]]
    notes: list[str] = []
    note_no: dict[tuple, int] = {}
    for sec in r["sections"]:
        out += ["", f"## {sec['title']}", ""]
        if not sec["claims"]:
            out.append("_Nothing to report._")
            continue
        for cl in sec["claims"]:
            refs = []
            for c in cl["citations"]:
                k = (c["file_id"], c["location"], c["quoted_snippet"])
                if k not in note_no:
                    note_no[k] = len(notes) + 1
                    quote = f' "{c["quoted_snippet"]}"' if c["quoted_snippet"] else ""
                    notes.append(f"{note_no[k]}. {c['filename']}, {c['location']}{quote} ({c['verification_status']})")
                if note_no[k] not in refs:
                    refs.append(note_no[k])
            labels = f" _({'; '.join(cl['labels'])})_" if cl["labels"] else ""
            out.append(f"- {cl['text']}{labels} " + "".join(f"[{n}]" for n in refs))
    out += ["", "## Sources", "", *notes]
    if r["dropped_count"]:
        out += ["", f"_{r['dropped_count']} draft claim(s) were removed because they had no valid citation or "
                    f"did not meet the neutrality rules._"]
    out += ["", "---", f"_{r['disclaimer']}_", ""]
    return "\n".join(out)
