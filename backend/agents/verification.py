"""Verification agent: re-checks the citations of derived findings (contradictions, gaps, links).

- Document citations: the snippet checker against the numbered source text at the cited lines (no API).
- Audio citations: first the quote against the audio agent's own transcript (no API).
- Media (audio, video, image) citations of contradiction and gap findings: one heavy-model request per media
  file, with every claim for that file batched: "is this said/shown at this position?" -> supported
  (verified) / not_supported (failed) / unclear (unverified). Links and other findings stay "unverified"
  for media until the officer asks (POST .../verify, media=True).
A finding's verification_status is the worst of its citations. Results are stored on each citation
(verification_note, verified_at).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from agents.common import GUARDRAILS, AudioExtraction, MediaQuote, parse_media_time
from db import utcnow
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding, FindingCitation
from snippets import check_citation

AGENT = "verification"
PROMPT_VERSION = "verification-v1"
MEDIA_TYPES = ("audio", "video", "image")
MEDIA_REQUERY_TYPES = ("contradiction", "gap")
_STATUS_RANK = {"failed": 0, "unverified": 1, "pending": 2, "verified": 3}
_LOC_RE = re.compile(r"p(\d+)\s*L(\d+)(?:-(\d+))?")


def worst(statuses: list[str]) -> str:
    return min(statuses, key=lambda s: _STATUS_RANK.get(s, 1)) if statuses else "pending"


# ---------------- model output for media re-checks ----------------
class ClaimCheck(BaseModel):
    claim_id: str = Field(description="Q1, Q2, ...")
    verdict: Literal["supported", "not_supported", "unclear"] = Field(
        description="supported = clearly said/shown at that position; not_supported = what is there differs or "
                    "it is absent; unclear = cannot tell (quality, angle, too short)")
    observed: str = Field(description="What is actually said or shown at that position, neutrally, in English")


class MediaVerification(BaseModel):
    checks: list[ClaimCheck]


INSTRUCTIONS = """Check each claim below against this {kind} evidence for an investigating officer.
For each claim look at the given position (MM:SS from the start; for an image, the given region) and decide
whether the claim is supported there. For audio, the quoted words must actually be spoken there. Report what
is really there in "observed", even when it supports the claim. Do not use outside knowledge.
"""


@dataclass
class Claim:
    cid: str
    citation: FindingCitation
    text: str


def _claim_text(f: Finding, i: int) -> str:
    claims = (f.extra or {}).get("claims") or []
    return claims[i] if i < len(claims) else f.text


def check_text_citation(c: FindingCitation, file: EvidenceFile, processed_dir: Path) -> tuple[str, str]:
    from agents.document import load_source

    m = _LOC_RE.search(c.location or "")
    if not m:
        return "failed", f"Unreadable location '{c.location}'"
    page, a, b = int(m.group(1)), int(m.group(2)), int(m.group(3) or m.group(2))
    res = check_citation(c.quoted_snippet, load_source(file, processed_dir), page, a, b)
    return res.status, (f"{res.note} [{res.method}]" if res.method != "none" else res.note)


def check_transcript_citation(c: FindingCitation, file: EvidenceFile, processed_dir: Path) -> tuple[str, str]:
    from agents.audio import check_quote
    from storage import processed_path

    p = processed_path(processed_dir, file.case_id, file.id, "audio.json")
    if not p.exists():
        return "unverified", "No transcript saved for this recording"
    ex = AudioExtraction.model_validate(json.loads(p.read_text(encoding="utf-8")))
    m = re.search(r"(\d+:\d+(?::\d+)?)(?:-(\d+:\d+(?::\d+)?))?", c.location or "")
    if not m:
        return "failed", f"Unreadable location '{c.location}'"
    return check_quote(MediaQuote(start=m.group(1), end=m.group(2) or m.group(1), quote=c.quoted_snippet), ex)


def build_media_prompt(kind: str, claims: list[Claim]) -> str:
    lines = [INSTRUCTIONS.format(kind=kind), "<claims>"]
    for cl in claims:
        pos = re.sub(r"^(audio|video|image:?)\s*", "", cl.citation.location or "")
        quote = f' | quoted words: "{cl.citation.quoted_snippet}"' if kind == "audio" and cl.citation.quoted_snippet else ""
        lines.append(f"{cl.cid} | position {pos} | claim: {cl.text}{quote}")
    lines.append("</claims>")
    return "\n".join(lines)


def requery_media(file: EvidenceFile, claims: list[Claim], client: GeminiClient, *, force: bool = False,
                  on_status: StatusCallback | None = None, max_retries: int | None = None) -> dict[str, ClaimCheck]:
    cfg = client.cfg
    fi = FileInput(path=Path(file.storage_path), mime_type=file.mime_type, display_name=file.filename,
                   sha256=file.sha256_hash,
                   fps=cfg.gemini_video_fps or None if file.type == "video" else None,
                   media_resolution=cfg.gemini_video_resolution or None if file.type == "video" else None)
    out = client.generate_structured(
        agent=AGENT, schema=MediaVerification, prompt=build_media_prompt(file.type, claims),
        system_instruction=GUARDRAILS, files=[fi], mock_key=Path(file.filename).stem, on_status=on_status,
        prompt_version=PROMPT_VERSION, force=force, tier="heavy", max_retries=max_retries,
    )
    return {c.claim_id.strip(): c for c in out.checks}


_VERDICT_STATUS = {"supported": "verified", "not_supported": "failed", "unclear": "unverified"}


def verify(findings: list[Finding], files: dict[str, EvidenceFile], client: GeminiClient, processed_dir: Path, *,
           media_types: tuple[str, ...] = MEDIA_REQUERY_TYPES, force: bool = False,
           on_status: StatusCallback | None = None, max_retries: int | None = None) -> dict:
    """Re-check every citation of the given findings in place. Returns counts for the stage message/report."""
    stats = {"text_checked": 0, "transcript_checked": 0, "media_requests": 0, "media_claims": 0,
             "by_status": {}, "errors": []}
    media_claims: dict[str, list[Claim]] = {}
    n = 0
    for f in findings:
        for i, c in enumerate(f.citations):
            file = files.get(c.file_id)
            if file is None:
                c.verification_status, c.verification_note = "failed", "Cited file is no longer in the case"
                continue
            if file.type == "document":
                c.verification_status, c.verification_note = check_text_citation(c, file, processed_dir)
                stats["text_checked"] += 1
            elif file.type == "audio":
                c.verification_status, c.verification_note = check_transcript_citation(c, file, processed_dir)
                stats["transcript_checked"] += 1
            else:
                c.verification_status = "unverified"
                c.verification_note = "Media not re-checked; verify by viewing the cited position"
            c.verified_at = utcnow()
            if file.type in MEDIA_TYPES and f.finding_type in media_types and c.verification_status != "failed":
                n += 1
                media_claims.setdefault(file.id, []).append(Claim(f"Q{n}", c, _claim_text(f, i)))
    for file_id, claims in media_claims.items():
        file = files[file_id]
        try:
            results = requery_media(file, claims, client, force=force, on_status=on_status, max_retries=max_retries)
        except Exception as e:  # one file failing must not stop the others; the citation stays as it was
            stats["errors"].append(f"{file.filename}: {getattr(e, 'message', None) or e}")
            continue
        stats["media_requests"] += 1
        for cl in claims:
            stats["media_claims"] += 1
            r = results.get(cl.cid)
            if r is None:
                cl.citation.verification_status = "unverified"
                cl.citation.verification_note = f"Re-checked with the {file.type}: no verdict returned"
            else:
                cl.citation.verification_status = _VERDICT_STATUS[r.verdict]
                cl.citation.verification_note = f"Re-checked with the {file.type} ({r.verdict}): {r.observed}"
            cl.citation.verified_at = utcnow()
    for f in findings:
        f.verification_status = worst([c.verification_status for c in f.citations])
        stats["by_status"][f.verification_status] = stats["by_status"].get(f.verification_status, 0) + 1
    return stats


def media_position_seconds(location: str) -> float | None:
    m = re.search(r"(\d+:\d+(?::\d+)?)", location or "")
    return parse_media_time(m.group(1)) if m else None
