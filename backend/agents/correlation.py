"""Correlation agent (heavy tier): contradictions, gaps and possible links across the case's files.

The model sees only numbered inputs: files F1.., events E1.. (with resolved times), items X1.. (merged
entities with each source's description) and evidence references R1.. (only those a source says exist).
It answers with ids; everything else is done in code:
- contradictions: >= 2 valid event ids; citations are copied from those events (never written by the model);
  for a time contradiction, times that overlap within their tolerance downgrade it to "inferred".
- gaps: only from eligible references (status "exists", citation not failed, not a physical exhibit) that no
  uploaded file is. A model's "this reference is file F" is rejected when the file type cannot be that kind
  of evidence (a photo cannot be CCTV footage). Unanswered references count as not uploaded.
- possible links: >= 2 items/events from at least two different files; always kind "inference", never
  merges; the text always says "possibly"; consistent and inconsistent points are kept for the officer.
The prompt holds general rules only: no names, times or expected answers from any case.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from agents.common import (CERTAINTY_CONFIDENCE, GUARDRAILS, Certainty, certainty_kind, media_location,
                           neutral_text)
from agents.timeline import display_time, interval
from gemini_client import GeminiClient, StatusCallback
from models import Entity, EvidenceFile, Finding, FindingCitation

AGENT = "correlation"
PROMPT_VERSION = "correlation-v1"
LINK_CONFIDENCE = 0.5  # inferred
LINK_CONFIDENCE_WITH_MISMATCH = 0.4  # inferred, and the model listed points against it
GAP_CONFIDENCE = 0.75

# Which uploaded file types can be which kind of evidence.
KIND_FILE_TYPES = {"cctv": {"video", "image"}, "video": {"video"}, "photo": {"image"}, "audio": {"audio"},
                   "document": {"document"}, "other": {"document", "image", "audio", "video"}}



# ---------------- model output ----------------
class Contradiction(BaseModel):
    event_ids: list[str] = Field(description="Two or more event ids (E1, E2, ...) whose statements conflict")
    aspect: Literal["time", "place", "presence", "sequence", "description", "other"] = Field(
        description="time: the same happening at different times; place: different places; presence: something "
                    "is said to be somewhere/gone at a moment when another source says otherwise; sequence: "
                    "order of happenings; description: the same thing described differently")
    description: str = Field(description="Neutral English: what each source says and why both cannot be true "
                                         "as stated. Mention uncertainty of approximate or inferred times")
    certainty: Certainty = Field(description="direct = the statements plainly cannot both be true as stated; "
                                             "paraphrase = clear conflict after reading them together; inferred "
                                             "= conflict only under an assumption (say which)")


class ReferenceCheck(BaseModel):
    reference_id: str = Field(description="R1, R2, ...")
    uploaded_file_id: str = Field(description="The file id (F1, ...) that IS this evidence itself (the same "
                                              "camera, photo, recording or document), or empty if none is")
    reason: str = Field(description="Why, citing file names, summaries, on-screen text or places")


class Gap(BaseModel):
    reference_ids: list[str] = Field(description="References (R ids) that mention the same missing evidence")
    description: str = Field(description="What evidence is mentioned but not uploaded, neutrally")


class PossibleLink(BaseModel):
    link_type: Literal["same_vehicle", "same_person", "same_object", "same_place", "other"]
    item_ids: list[str] = Field(description="Two or more ids (X... items or E... events) from different files")
    description: str = Field(description="One sentence starting 'Possibly ...'; a possibility for the officer "
                                         "to check, never a conclusion")
    consistent_points: list[str] = Field(description="Details that agree (type, colour, parts, place, time)")
    inconsistent_points: list[str] = Field(description="Details that differ or argue against it; empty if none")


class CorrelationOutput(BaseModel):
    contradictions: list[Contradiction]
    reference_checks: list[ReferenceCheck] = Field(description="One entry for every reference R")
    gaps: list[Gap]
    possible_links: list[PossibleLink]


INSTRUCTIONS = """You compare the evidence of one case across its files for an investigating officer.
You get numbered files (F), events (E) with resolved times, items (X: people, vehicles, objects, places with
what each source says about them) and evidence references (R: evidence that a source says exists).

1. contradictions: events from different sources that cannot all be true as stated: the same happening at
   different times or places, something said to be present/parked/gone at a moment when another source says
   otherwise, an impossible order, or the same thing described differently. Respect the tolerance of
   approximate times ("~", ±min): differences inside it are not contradictions. Times marked "AM/PM
   inferred" or "date = incident date" were worked out, not stated: say so when a conflict depends on them.
   Do not report events that simply happen at different moments. Never decide who is right or lying.
2. reference_checks: for EVERY reference R, decide which uploaded file F, if any, is that evidence itself
   (the same camera, photo, recording or document). Use file names, file summaries, on-screen text and
   places. A file only showing the same area is not enough. If unsure, leave uploaded_file_id empty.
3. gaps: group references with no uploaded file that mention the same evidence, and say what is missing.
4. possible_links: items or events from different files that may be the same vehicle, object, place or
   person. People only by visible appearance and clothing, never by face, and never name an unnamed person.
   List what is consistent and, separately, every detail that differs (colours, parts, markings, position,
   time). These are possibilities for the officer to check: never say they are the same.
Use only the ids given. Describe neutrally; never call anyone a suspect, thief or offender.
"""


# ---------------- inputs ----------------
@dataclass
class RefInput:
    rid: str
    file: EvidenceFile
    description: str
    kind: str
    status: str
    location: str
    snippet: str
    check_status: str | None


@dataclass
class CorrelationInput:
    files: dict[str, EvidenceFile]  # F id -> file
    file_summaries: dict[str, str]  # F id -> summary line
    events: dict[str, Finding]  # E id -> event finding
    items: dict[str, tuple[Entity, list[Finding]]]  # X id -> (entity, its mention findings)
    refs: dict[str, RefInput]  # R id -> eligible reference
    excluded_refs: list[dict] = field(default_factory=list)  # references that can never be gaps, and why

    def fid(self, file_id: str) -> str | None:
        return next((k for k, f in self.files.items() if f.id == file_id), None)


def load_references(file: EvidenceFile, processed_dir: Path) -> list[dict]:
    """Evidence references saved by the document/audio agents (with their checked citations)."""
    from storage import processed_path

    out = []
    for agent in ("document", "audio"):
        p = processed_path(processed_dir, file.case_id, file.id, f"{agent}.json")
        if not p.exists():
            continue
        for r in json.loads(p.read_text(encoding="utf-8")).get("evidence_references", []):
            c = r.get("citation", {})
            if agent == "document":
                loc = f"p{c.get('page')} L{c.get('line_start')}" + (
                    f"-{c['line_end']}" if c.get("line_end") and c.get("line_end") != c.get("line_start") else "")
                snippet = c.get("quoted_snippet", "")
            else:
                loc, _ = media_location("audio", c.get("start", ""), c.get("end", ""))
                snippet = c.get("quote", "")
            out.append({"description": r.get("description", ""), "kind": r.get("evidence_kind", "other"),
                        "status": r.get("status", "unclear"), "location": loc, "snippet": snippet,
                        "check_status": (r.get("citation_check") or {}).get("status")})
    return out


def file_summary(file: EvidenceFile, processed_dir: Path) -> str:
    """One line per file from the agents' saved outputs (document type, summary, camera view, overlay)."""
    from storage import processed_path

    for agent in ("document", "audio", "video", "image"):
        p = processed_path(processed_dir, file.case_id, file.id, f"{agent}.json")
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        if agent == "document":
            return f"{d.get('document_type', '')}: {d.get('summary', '')}"
        if agent == "video":
            clocks = [c.get("text") for c in d.get("clock_readings", []) if c.get("text")]
            parts = [d.get("camera_view", ""), d.get("summary", "")]
            if d.get("overlay_text"):
                parts.append(f"on-screen text: {d['overlay_text']}")
            if clocks:
                parts.append(f"on-screen clock {clocks[0]} to {clocks[-1]}")
            return " | ".join(p for p in parts if p)
        return d.get("summary", "")
    return ""


def reference_eligible(ref: dict) -> tuple[bool, str | None]:
    """Only evidence a source says exists, with a quote that checks out, and that could be uploaded."""
    if ref["status"] != "exists":
        return False, f"status {ref['status']}"
    if ref.get("check_status") == "failed":
        return False, "its quote failed the citation check"
    if ref["kind"] == "physical":
        return False, "a physical exhibit cannot be uploaded as a file"
    return True, None


def build_input(files: list[EvidenceFile], events: list[Finding], entities: list[Entity],
                mentions: list[Finding], refs_by_file: dict[str, list[dict]],
                summaries: dict[str, str]) -> CorrelationInput:
    """Number everything. events must already be in timeline order (timed first); procedural ones are skipped."""
    fmap = {f"F{i}": f for i, f in enumerate(sorted(files, key=lambda f: f.filename), start=1)}
    by_file_id = {f.id: k for k, f in fmap.items()}
    evs = [e for e in events if not (e.extra or {}).get("procedural")]
    emap = {f"E{i}": e for i, e in enumerate(evs, start=1)}
    ment_by_entity: dict[str, list[Finding]] = {}
    for m in mentions:
        eid = (m.extra or {}).get("entity_id")
        if eid:
            ment_by_entity.setdefault(eid, []).append(m)
    fname = {f.id: f.filename for f in files}

    def place(m: Finding) -> tuple:  # content-based, so identical cases (e.g. a loaded snapshot) give one prompt
        c = _cit(m)
        return (fname.get(c.file_id, "") if c else "", c.location if c else "", m.text)

    for ms in ment_by_entity.values():
        ms.sort(key=place)
    # Ties are broken by content, never by database ids: the prompt (and its cache key) must not depend on ids.
    ents = sorted(entities, key=lambda e: (e.entity_type, e.name.casefold(), e.name,
                                           [place(m) for m in ment_by_entity.get(e.id, [])], e.id))
    xmap = {f"X{i}": (e, ment_by_entity.get(e.id, [])) for i, e in enumerate(ents, start=1)}
    rmap: dict[str, RefInput] = {}
    excluded = []
    n = 0
    for fk, f in fmap.items():
        for r in refs_by_file.get(f.id, []):
            ok, why = reference_eligible(r)
            if not ok:
                excluded.append({"file": f.filename, "location": r["location"], "description": r["description"],
                                 "reason": why})
                continue
            n += 1
            rmap[f"R{n}"] = RefInput(f"R{n}", f, r["description"], r["kind"], r["status"], r["location"],
                                     r["snippet"], r.get("check_status"))
    return CorrelationInput(files=fmap, file_summaries={k: summaries.get(f.id, "") for k, f in fmap.items()},
                            events=emap, items=xmap, refs=rmap, excluded_refs=excluded)


def _cit(f: Finding) -> FindingCitation | None:
    return f.citations[0] if f.citations else None


def build_prompt(inp: CorrelationInput) -> str:
    lines = ["<files>"]
    for k, f in inp.files.items():
        lines.append(f"{k} | {f.filename} | {f.type} | {inp.file_summaries.get(k, '')}")
    lines += ["</files>", "<events>"]
    for k, e in inp.events.items():
        c = _cit(e)
        t = display_time((e.extra or {}).get("time") or {})
        pol = (e.extra or {}).get("polarity", "affirmative")
        lines.append(f"{k} | {t} | {inp.fid(c.file_id) if c else '?'} {c.location if c else ''} | {pol} | "
                     f"{e.text} | quote: \"{(c.quoted_snippet if c else '')[:200]}\"")
    lines += ["</events>", "<items>"]
    for k, (ent, ms) in inp.items.items():
        srcs = []
        for m in ms[:6]:
            c = _cit(m)
            if c:
                srcs.append(f"{inp.fid(c.file_id)} {c.location}: {m.text}")
        lines.append(f"{k} | {ent.entity_type} | {ent.name} | " + " ; ".join(srcs))
    lines += ["</items>", "<references>"]
    for k, r in inp.refs.items():
        lines.append(f"{k} | {inp.fid(r.file.id)} {r.location} | {r.kind} | {r.description} | "
                     f"quote: \"{r.snippet[:200]}\"")
    lines.append("</references>")
    return INSTRUCTIONS + "\n" + "\n".join(lines)


def mock_key_for(files: dict[str, EvidenceFile]) -> str:
    return "+".join(sorted(Path(f.filename).stem for f in files.values()))


def run(inp: CorrelationInput, client: GeminiClient, *, force: bool = False,
        on_status: StatusCallback | None = None) -> CorrelationOutput:
    return client.generate_structured(
        agent=AGENT, schema=CorrelationOutput, prompt=build_prompt(inp), system_instruction=GUARDRAILS,
        mock_key=mock_key_for(inp.files), on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
    )


# ---------------- output -> findings (all checks in code) ----------------
_ID_REFS = re.compile(r"\s*\((?:[EFXR]\d+(?:\s*(?:,|and|&)\s*)?)+\)")
# "In E7, Amit says" / "According to E9, ..." at the start of a sentence or clause
_ID_LEAD = re.compile(r"(?:(?<=^)|(?<=[.;:]\s))(?:In|From|According to|Per)\s+[EFXR]\d+\s*,\s*(\w)")
_ID_BARE = re.compile(r"\b(?:in|from)\s+[EFXR]\d+\b,?")


def strip_ids(s: str) -> str:
    """Remove the prompt's internal ids the model sometimes copies into text, e.g. ' (E7)', ' (E7, E9)' or
    'In E7, Amit Sharma states ...'."""
    s = _ID_REFS.sub("", s or "")
    s = _ID_LEAD.sub(lambda m: m.group(1).upper(), s)
    s = _ID_BARE.sub("", s)
    s = re.sub(r",\s*,", ",", s)  # "Conversely, , witness" left by a removed clause
    return re.sub(r"\s{2,}", " ", s).strip()


def _copy_citations(f: Finding, sources: list[Finding], *, per_file_once: bool = False) -> list[str]:
    """Copy the first citation of each source finding; returns the claim text per copied citation."""
    claims, seen = [], set()
    for src in sources:
        c = _cit(src)
        if c is None or (per_file_once and c.file_id in seen):
            continue
        seen.add(c.file_id)
        f.citations.append(FindingCitation(file_id=c.file_id, position=len(f.citations), location=c.location,
                                           quoted_snippet=c.quoted_snippet, verification_status="pending"))
        claims.append(src.text)
    return claims


def _files_of(inp: CorrelationInput, xid: str) -> set[str]:
    if xid in inp.events:
        c = _cit(inp.events[xid])
        return {c.file_id} if c else set()
    if xid in inp.items:
        return {c.file_id for m in inp.items[xid][1] for c in m.citations[:1]}
    return set()


def _times_overlap(events: list[Finding]) -> bool | None:
    ivs = [interval((e.extra or {}).get("time") or {}) for e in events]
    if any(i is None for i in ivs):
        return None
    return max(a for a, _ in ivs) <= min(b for _, b in ivs)


def to_findings(case_id: str, inp: CorrelationInput, out: CorrelationOutput) -> tuple[list[Finding], dict]:
    findings: list[Finding] = []
    report: dict = {"dropped": [], "covered_references": [], "excluded_references": inp.excluded_refs}

    # contradictions
    for c in out.contradictions:
        ids = list(dict.fromkeys(i.strip() for i in c.event_ids))
        bad = [i for i in ids if i not in inp.events]
        ids = [i for i in ids if i in inp.events]
        if len(ids) < 2:
            report["dropped"].append({"type": "contradiction", "reason": f"fewer than 2 valid event ids {c.event_ids}",
                                      "description": c.description})
            continue
        srcs = [inp.events[i] for i in ids]
        certainty, notes = c.certainty, []
        if bad:
            notes.append(f"unknown ids ignored: {', '.join(bad)}")
        if c.aspect == "time" and _times_overlap(srcs):
            certainty = "inferred"
            notes.append("the times overlap within their stated tolerance")
        inferred_times = [i for i, e in zip(ids, srcs)
                          if ((e.extra or {}).get("time") or {}).get("meridiem_inferred")
                          or ((e.extra or {}).get("time") or {}).get("date_source") == "incident_date"]
        if inferred_times:
            notes.append(f"time of {', '.join(inferred_times)} was worked out, not stated")
        text, changed = neutral_text(strip_ids(c.description))
        f = Finding(case_id=case_id, finding_type="contradiction", text=text, kind=certainty_kind(certainty),
                    confidence=min([CERTAINTY_CONFIDENCE[certainty], *[e.confidence for e in srcs]]),
                    produced_by=AGENT, verification_status="pending", officer_decision="pending")
        claims = _copy_citations(f, srcs)
        f.extra = {"aspect": c.aspect, "certainty": certainty, "certainty_model": c.certainty,
                   "event_ids": ids, "source_finding_ids": [e.id for e in srcs], "claims": claims,
                   "times": [display_time((e.extra or {}).get("time") or {}) for e in srcs],
                   "checks": notes, **({"wording_changed": True} if changed else {})}
        findings.append(f)

    # gaps: which eligible references have no uploaded file
    covered: dict[str, str] = {}
    answered = set()
    for rc in out.reference_checks:
        rid = rc.reference_id.strip()
        if rid not in inp.refs:
            continue
        answered.add(rid)
        fk = rc.uploaded_file_id.strip()
        if not fk:
            continue
        ref, file = inp.refs[rid], inp.files.get(fk)
        if file is None:
            report["dropped"].append({"type": "reference_check", "reason": f"{rid}: unknown file id {fk}"})
            continue
        if file.type not in KIND_FILE_TYPES.get(ref.kind, set()):
            report["dropped"].append({"type": "reference_check",
                                      "reason": f"{rid} ({ref.kind}) cannot be {file.filename} ({file.type})"})
            continue
        covered[rid] = fk
        report["covered_references"].append({"reference": rid, "description": ref.description,
                                             "source": f"{ref.file.filename} {ref.location}",
                                             "uploaded_file": file.filename, "reason": rc.reason})
    missing = [rid for rid in inp.refs if rid not in covered]
    grouped: list[tuple[list[str], str]] = []
    used: set[str] = set()
    for g in out.gaps:
        rids = [r.strip() for r in g.reference_ids if r.strip() in missing and r.strip() not in used]
        if rids:
            used.update(rids)
            grouped.append((rids, g.description))
    for rid in missing:
        if rid not in used:
            why = "" if rid in answered else " (the model gave no answer for this reference)"
            grouped.append(([rid], f"Not uploaded: {inp.refs[rid].description}{why}"))
    for rids, desc in grouped:
        text, changed = neutral_text(strip_ids(desc))
        f = Finding(case_id=case_id, finding_type="gap", text=text, kind="observation", confidence=GAP_CONFIDENCE,
                    produced_by=AGENT, verification_status="pending", officer_decision="pending")
        claims = []
        for rid in rids:
            r = inp.refs[rid]
            f.citations.append(FindingCitation(file_id=r.file.id, position=len(f.citations), location=r.location,
                                               quoted_snippet=r.snippet, verification_status="pending"))
            claims.append(f"The source mentions {r.description}")
        f.extra = {"reference_ids": rids, "references": [inp.refs[r].description for r in rids],
                   "evidence_kind": sorted({inp.refs[r].kind for r in rids}), "claims": claims,
                   **({"wording_changed": True} if changed else {})}
        findings.append(f)

    # possible links (inference only; nothing is merged)
    for ln in out.possible_links:
        ids = [i.strip() for i in dict.fromkeys(ln.item_ids) if i.strip() in inp.items or i.strip() in inp.events]
        file_sets = [_files_of(inp, i) for i in ids]
        all_files = set().union(*file_sets) if file_sets else set()
        if len(ids) < 2 or len(all_files) < 2:
            report["dropped"].append({"type": "link", "reason": f"needs 2+ ids from 2+ files: {ln.item_ids}",
                                      "description": ln.description})
            continue
        text, changed = neutral_text(strip_ids(ln.description))
        if not re.search(r"\b(possibl[ey]|may|might|could)\b", text, re.I):
            text = f"Possibly: {text}"
        sources: list[Finding] = []
        names = []
        for i in ids:
            if i in inp.events:
                sources.append(inp.events[i])
                names.append(inp.events[i].text)
            else:
                ent, ms = inp.items[i]
                names.append(ent.name)
                sources.extend(ms)
        f = Finding(case_id=case_id, finding_type="link", text=text, kind="inference",
                    confidence=LINK_CONFIDENCE_WITH_MISMATCH if ln.inconsistent_points else LINK_CONFIDENCE,
                    produced_by=AGENT, verification_status="pending", officer_decision="pending")
        claims = _copy_citations(f, sources, per_file_once=True)
        f.extra = {"link_type": ln.link_type, "item_ids": ids, "items": names,
                   "entity_ids": [inp.items[i][0].id for i in ids if i in inp.items],
                   "source_finding_ids": [inp.events[i].id for i in ids if i in inp.events],
                   "consistent_points": ln.consistent_points, "inconsistent_points": ln.inconsistent_points,
                   "claims": claims, **({"wording_changed": True} if changed else {})}
        findings.append(f)
    return findings, report
