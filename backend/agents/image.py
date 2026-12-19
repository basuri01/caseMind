"""Image agent: describes observable content in photos. Never identifies people.

One job: read one image and return observations and entities, each located by image region.
"""
from __future__ import annotations

from pathlib import Path

from agents.common import CERTAINTY_CONFIDENCE, GUARDRAILS, ImageExtraction, certainty_kind, make_finding
from db import utcnow
from gemini_client import FileInput, GeminiClient, StatusCallback
from models import EvidenceFile, Finding

AGENT = "image"
PROMPT_VERSION = "image-v3"

INSTRUCTIONS = """Describe this evidence photo for an investigating officer.
- observations: each distinct thing visible that could matter to the case (vehicles, damage, objects, tools,
  marks, signage, the scene). Say where in the image it is (region) and copy any readable text exactly.
- entities: people, vehicles, objects, places or phone numbers visible. List every distinct object
  separately as well as the whole it belongs to: for example a parked car, a bag on its seat and a sticker on
  its window are three entities, not one car whose description mentions the bag and the sticker. Things
  attached to, hanging from or inserted into a vehicle are separate objects. People must be described only by
  visible appearance and clothing (for example "person in red jacket and black helmet"); never guess who
  they are, their name, age, caste, religion or any identity.
- visible_timestamp: any date/time printed on the image (camera overlay), exactly as shown.
Only report what is actually visible. If something is unclear, say it is unclear and lower the confidence.
"""


def run(
    file: EvidenceFile, client: GeminiClient, *, force: bool = False, on_status: StatusCallback | None = None,
) -> ImageExtraction:
    return client.generate_structured(
        agent=AGENT, schema=ImageExtraction, prompt=f"{INSTRUCTIONS}\nImage file name: {file.filename}",
        system_instruction=GUARDRAILS,
        files=[FileInput(path=Path(file.storage_path), mime_type=file.mime_type, display_name=file.filename,
                         sha256=file.sha256_hash)],
        mock_key=Path(file.filename).stem, on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
    )


def _loc(region: str) -> str:
    return f"image: {region.strip()}" if region and region.strip() else "image"


UNVERIFIED_NOTE = "Photo not re-checked in code; verify by looking at the cited region"


def to_findings(case_id: str, file: EvidenceFile, ex: ImageExtraction) -> list[Finding]:
    out = _to_findings(case_id, file, ex)
    for f in out:  # media findings stay "unverified" until the officer verifies them
        cit = f.citations[0]
        cit.verification_status, cit.verification_note, cit.verified_at = "unverified", UNVERIFIED_NOTE, utcnow()
        f.verification_status = "unverified"
    return out


def _to_findings(case_id: str, file: EvidenceFile, ex: ImageExtraction) -> list[Finding]:
    out: list[Finding] = []
    for ob in ex.observations:
        out.append(make_finding(
            case_id=case_id, file=file, finding_type="event", text=ob.description,
            kind=certainty_kind(ob.certainty), confidence=CERTAINTY_CONFIDENCE[ob.certainty],
            location=_loc(ob.region), snippet=ob.visible_text, produced_by=AGENT,
            raw_time=ex.visible_timestamp or None,
            extra={"region": ob.region, "visible_timestamp": ex.visible_timestamp, "media": "image",
                   "certainty": ob.certainty, "polarity": "affirmative"},
        ))
    for seq, en in enumerate(ex.entities):
        # Guardrail enforced in code too: any person seen in an image is appearance-only.
        appearance_only = en.entity_type == "person"
        out.append(make_finding(
            case_id=case_id, file=file, finding_type="entity",
            text=f"{en.entity_type.capitalize()}: {en.name}" + (f" ({en.description})" if en.description else ""),
            kind="observation", confidence=CERTAINTY_CONFIDENCE["direct"], location=_loc(en.region),
            snippet=en.visible_text,
            produced_by=AGENT,
            extra={"entity_type": en.entity_type, "name": en.name, "name_en": en.name, "role": "",
                   "identifiers": en.identifiers, "appearance_only": appearance_only,
                   "description": en.description, "media": "image", "seq": seq},
        ))
    return out
