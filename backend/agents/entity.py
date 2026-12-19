"""Entity agent: merges people, vehicles, phone numbers and places across files into unique entities.

One job: take every entity mention found by the extraction agents and group mentions of the same thing.
Deterministic merges happen first (same phone number, same registration plate, same exact name); Gemini
proposes the rest (e.g. "Rahul Verma" in the FIR = "the complainant" = "राहुल वर्मा" in a call).

Guardrail enforced in code: a person known only by appearance is never merged with a named person,
whatever the model proposes. That would amount to identifying someone.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from agents.common import GUARDRAILS, PREDICATE_GUIDE, EntityGroup, EntityResolution
from gemini_client import GeminiClient, StatusCallback
from models import Entity, EntityLink, Finding, new_id

log = logging.getLogger("casemind.entity")

AGENT = "entity"
PROMPT_VERSION = "entity-v5"
VISUAL_AGENTS = ("image", "video")

INSTRUCTIONS = """Below are entity mentions extracted from different evidence files of one case. Each has an
id (C1, C2, ...). Group the mentions that refer to the same real-world entity.
Rules:
- Only group mentions when the sources make it clear they are the same entity (same name in any script or
  spelling, same registration number, same phone number, or an explicit statement such as "the complainant").
- A person described only by appearance (appearance_only = yes) must never be grouped with a named person.
  Two appearance-only descriptions may be grouped only if the descriptions clearly match; say so in description.
- Every id must appear in exactly one group; a mention with no match is a group of one.
- Ownership: when a complainant, caller or other speaker refers to "my <vehicle>" ("I parked my black
  motorcycle", "मेरी bike चोरी हो गई") and the same source gives that vehicle's registration number, add
  "<that person> owner_of <the vehicle>". Use each mention's role to see who is speaking.
- relations: links between entities that the sources state, each one sentence "<subject> <predicate>
  <object>" using only the allowed predicates below. Use candidate ids for subject_id and object_id, and list
  in basis_ids the candidates whose source text supports the relation. Do not infer guilt or involvement in
  the offence.
"""

# Direction rules for common predicates: (predicate prefixes, allowed subject types, allowed object types).
# A relation whose types only fit the other way round is flipped; one that fits neither way is dropped.
_ANY = frozenset({"person", "vehicle", "phone", "place", "object", "organization"})
_HOLDERS = frozenset({"person", "organization"})
RELATION_RULES: list[tuple[tuple[str, ...], frozenset, frozenset]] = [
    (("phone_of",), frozenset({"phone"}), _HOLDERS),
    (("owner_of",), _HOLDERS, frozenset({"vehicle", "object", "place", "organization", "phone"})),
    (("possession_of",), _HOLDERS, frozenset({"vehicle", "object", "phone"})),
    (("located_at",), frozenset({"vehicle", "object", "organization", "phone"}), frozenset({"place"})),
    (("resides_at",), frozenset({"person"}), frozenset({"place"})),
    (("works_at",), frozenset({"person"}), frozenset({"organization", "place"})),
    (("seen_at",), frozenset({"person", "vehicle"}), frozenset({"place"})),
    (("seen_with",), frozenset({"person"}), frozenset({"vehicle", "object", "person"})),
]


def check_relation_direction(subject_type: str, predicate: str, object_type: str) -> str:
    """'keep', 'flip' or 'reject' for a subject -> predicate -> object relation."""
    p = re.sub(r"[\s-]+", "_", predicate.strip().lower())
    for prefixes, subj_ok, obj_ok in RELATION_RULES:
        if p in prefixes:
            if subject_type in subj_ok and object_type in obj_ok:
                return "keep"
            if object_type in subj_ok and subject_type in obj_ok:
                return "flip"
            return "reject"
    return "keep"

_PLATE_RE = re.compile(r"\b[A-Z]{2}\s?-?\d{1,2}\s?-?[A-Z]{1,3}\s?-?\d{3,4}\b", re.IGNORECASE)


@dataclass
class Candidate:
    cid: str
    finding: Finding
    entity_type: str
    name: str
    name_en: str
    identifiers: list[str]
    appearance_only: bool
    filename: str
    location: str
    snippet: str
    visual: bool = False   # seen in an image/video, not stated in a document or recording


def normalize_name(s: str) -> str:
    """Casefold, punctuation -> space. Keeps combining marks, so Hindi vowel signs survive ('थाना', not 'थ न')."""
    s = unicodedata.normalize("NFKC", s).casefold()
    s = "".join(ch if ch.isalnum() or ch.isspace() or unicodedata.category(ch).startswith("M") else " " for ch in s)
    return re.sub(r"\s+", " ", s).strip()


_PS_WORDS_RE = re.compile(r"(?<!\w)(police station|police thana|thana|kotwali|p s|ps|पुलिस स्टेशन|पुलिस थाना|थाना|थाने|"
                          r"कोतवाली)(?!\w)")
_PS_TRANSLIT = {"सेक्टर": "sector", "फेज": "phase", "फ़ेज़": "phase", "फेज़": "phase", "ब्लॉक": "block"}


def police_station_key(name: str) -> str | None:
    """'Police Station Sector 20, Noida' = 'PS Sector 20' = 'थाना सेक्टर 20, नोएडा' -> 'sector 20'.

    Only names that say they are a police station are keyed; the station's own name is the part before the
    first comma with the station words removed. Station names that are only words (e.g. 'कोतवाली नगर') are
    not transliterated, so they merge only within one script.
    """
    from agents.rules import ascii_digits

    first = ascii_digits((name or "").split(",")[0])
    n = normalize_name(first)
    if not _PS_WORDS_RE.search(n):
        return None
    rest = _PS_WORDS_RE.sub(" ", n)
    words = [_PS_TRANSLIT.get(w, w) for w in rest.split()]
    return " ".join(words) or None


def phone_key(s: str) -> str | None:
    digits = re.sub(r"\D", "", s)
    return digits[-10:] if len(digits) >= 10 else None


def plate_key(s: str) -> str | None:
    m = _PLATE_RE.search(s)
    return re.sub(r"[^A-Z0-9]", "", m.group(0).upper()) if m else None


def deterministic_keys(c: Candidate) -> set[str]:
    keys: set[str] = set()
    texts = [c.name, c.name_en, *c.identifiers]
    if c.entity_type == "phone":
        keys |= {f"phone:{k}" for t in texts if (k := phone_key(t))}
    if c.entity_type == "vehicle":
        keys |= {f"plate:{k}" for t in texts if (k := plate_key(t))}
    if c.entity_type in ("person", "place", "organization") and not c.appearance_only:
        for t in (c.name, c.name_en):
            n = normalize_name(t)
            if n:
                keys.add(f"name:{c.entity_type}:{n}")
    if c.entity_type == "place":
        for t in (c.name, c.name_en):
            if k := place_key(t):
                keys.add(f"place:{k}")
    if c.entity_type in ("place", "organization"):
        # Police stations merge across languages and across organization/place types.
        for t in (c.name, c.name_en):
            if k := police_station_key(t):
                keys.add(f"police_station:{k}")
    return keys


_PLACE_PREFIX_RE = re.compile(r"^(outside|near|opposite|in front of|behind|next to|at)\s+", re.IGNORECASE)


def place_key(name: str) -> str | None:
    """'Outside Sharma General Store, Market Road, Sector 18' -> 'sharma general store'.

    Only names with a specific first part are keyed (at least two words), so 'Noida' or 'Market' alone never
    merge with each other through this rule.
    """
    first = _PLACE_PREFIX_RE.sub("", (name or "").strip()).split(",")[0]
    n = normalize_name(first)
    return n if len(n.split()) >= 2 else None


def build_candidates(findings: list[Finding], filenames: dict[str, str]) -> list[Candidate]:
    """Stable order (filename, then creation order) so candidate ids are reproducible across runs."""
    ents = [f for f in findings if f.finding_type == "entity" and f.citations]
    ents.sort(key=lambda f: (filenames.get(f.citations[0].file_id, ""), (f.extra or {}).get("seq", 0), f.id))
    out = []
    for i, f in enumerate(ents, start=1):
        x = f.extra or {}
        cit = f.citations[0]
        out.append(Candidate(
            cid=f"C{i}", finding=f, entity_type=x.get("entity_type", "object"), name=x.get("name", f.text),
            name_en=x.get("name_en", "") or x.get("name", f.text), identifiers=list(x.get("identifiers", [])),
            appearance_only=bool(x.get("appearance_only", False)), filename=filenames.get(cit.file_id, "?"),
            location=cit.location, snippet=cit.quoted_snippet,
            visual=f.produced_by in VISUAL_AGENTS,
        ))
    return out


class _UnionFind:
    def __init__(self, ids):
        self.parent = {i: i for i in ids}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def model_mergeable(c: Candidate) -> bool:
    """May the model merge this mention with others?

    No for vehicles without a plate, and no for anything seen in a photo or video: "the red cloth on the
    handlebar" may or may not be the red fabric in Exhibit B, and "a rider in a dark jacket" on CCTV may or may
    not be the man a witness described. Such links are inferences for the officer (correlation agent), never
    automatic merges. Plate matches still merge deterministically.
    """
    if c.visual:
        return False
    if c.entity_type == "vehicle":
        return any(k.startswith("plate:") for k in deterministic_keys(c))
    return True


def _compatible(a: Candidate, b: Candidate) -> bool:
    if a.entity_type == "person" or b.entity_type == "person":
        return a.appearance_only == b.appearance_only
    return True


def group_candidates(
    cands: list[Candidate], resolution: EntityResolution | None
) -> list[tuple[list[Candidate], EntityGroup | None]]:
    """Union of deterministic and model-proposed groups, never joining appearance-only with named people.

    Returns [(members, model_group)] where model_group is the model's group for these members, used for
    naming only when the final group contains every member the model put in it (i.e. it was not split).
    """
    by_id = {c.cid: c for c in cands}
    uf = _UnionFind(by_id)
    # deterministic merges
    seen: dict[str, str] = {}
    for c in cands:
        for k in deterministic_keys(c):
            if k in seen and _compatible(by_id[seen[k]], c):
                uf.union(seen[k], c.cid)
            else:
                seen.setdefault(k, c.cid)
    # model merges (unknown ids ignored), split by appearance_only so they can never be joined
    model_groups: list[tuple[EntityGroup, set[str]]] = []
    if resolution:
        for g in resolution.groups:
            # Vehicles with no registration plate are never merged by the model ("a black motorcycle" may or
            # may not be UP16 AB 4521); the correlation agent proposes such links for the officer to approve.
            members = [by_id[m] for m in g.member_ids if m in by_id and model_mergeable(by_id[m])]
            for subset in ([m for m in members if m.appearance_only], [m for m in members if not m.appearance_only]):
                for m in subset[1:]:
                    if _compatible(subset[0], m):
                        uf.union(subset[0].cid, m.cid)
            if members:
                model_groups.append((g, {m.cid for m in members}))
    groups: dict[str, list[Candidate]] = {}
    for c in cands:
        groups.setdefault(uf.find(c.cid), []).append(c)
    out = []
    for members in groups.values():
        ids = {m.cid for m in members}
        match = None
        for g, gids in model_groups:
            if gids <= ids and (match is None or len(gids) > len(match[1])):
                match = (g, gids)
        out.append((members, match[0] if match else None))
    return out


def _prompt(cands: list[Candidate]) -> str:
    lines = []
    for c in cands:
        ids = f"; identifiers: {', '.join(c.identifiers)}" if c.identifiers else ""
        role = (c.finding.extra or {}).get("role") or ""
        ids += f"; role: {role}" if role else ""
        lines.append(
            f"{c.cid} [{c.entity_type}] {c.name}"
            + (f" (en: {c.name_en})" if c.name_en and c.name_en != c.name else "")
            + f"; appearance_only: {'yes' if c.appearance_only else 'no'}{ids}; "
            f"source: {c.filename} {c.location}; text: \"{c.snippet}\""
        )
    return f"{INSTRUCTIONS}\n{PREDICATE_GUIDE}\n<mentions>\n" + "\n".join(lines) + "\n</mentions>"


def mock_key_for(filenames: dict[str, str]) -> str:
    """Mock mode only: canned merges are keyed by the case's set of file names (stems, sorted)."""
    from pathlib import Path

    return "+".join(sorted(Path(n).stem for n in filenames.values()))


def run(
    case_id: str, findings: list[Finding], filenames: dict[str, str], client: GeminiClient, *,
    force: bool = False, on_status: StatusCallback | None = None, texts: dict[str, str] | None = None,
) -> tuple[list[Entity], list[EntityLink], dict[str, str]]:
    """Returns (entities, links, finding_id -> entity_id). Caller persists them.

    texts: file_id -> full source text (documents, transcripts), used by the "my <vehicle>" owner rule."""
    cands = build_candidates(findings, filenames)
    if not cands:
        return [], [], {}
    resolution = None
    if len(cands) > 1:
        resolution = client.generate_structured(
            agent=AGENT, schema=EntityResolution, prompt=_prompt(cands), system_instruction=GUARDRAILS,
            mock_key=mock_key_for(filenames), on_status=on_status, prompt_version=PROMPT_VERSION, force=force,
        )
    grouped = group_candidates(cands, resolution)

    entities: list[Entity] = []
    links: list[EntityLink] = []
    cid_to_entity: dict[str, Entity] = {}
    finding_to_entity: dict[str, str] = {}

    for members, model_group in grouped:
        etype = Counter(m.entity_type for m in members).most_common(1)[0][0]
        if model_group is not None:
            name, description = model_group.canonical_name, model_group.description
        else:
            name = members[0].name_en or members[0].name
            description = (members[0].finding.extra or {}).get("description", "")
        aliases = sorted({n for m in members for n in (m.name, m.name_en) if n and n != name})
        ent = Entity(
            id=new_id(), case_id=case_id, entity_type=etype, name=name, description=description or None,
            aliases=aliases,
            attributes={
                "identifiers": sorted({i for m in members for i in m.identifiers}),
                "appearance_only": all(m.appearance_only for m in members) if etype == "person" else False,
                "mention_count": len(members),
            },
            finding_id=members[0].finding.id,
        )
        entities.append(ent)
        seen_files: set[str] = set()
        for m in members:
            cid_to_entity[m.cid] = ent
            finding_to_entity[m.finding.id] = ent.id
            fid = m.finding.citations[0].file_id
            if fid not in seen_files:
                seen_files.add(fid)
                links.append(EntityLink(case_id=case_id, entity_id=ent.id, target_file_id=fid,
                                        relation="mentioned_in", finding_id=m.finding.id))

    if resolution:
        seen_rel: set[tuple[str, str, str]] = set()
        for r in resolution.relations:
            a, b = cid_to_entity.get(r.subject_id), cid_to_entity.get(r.object_id)
            if a is None or b is None or a.id == b.id:
                continue
            verdict = check_relation_direction(a.entity_type, r.predicate, b.entity_type)
            if verdict == "reject":
                log.warning("Dropped relation with impossible direction: %s (%s) -%s-> %s (%s)",
                            a.name, a.entity_type, r.predicate, b.name, b.entity_type)
                continue
            if verdict == "flip":
                log.info("Flipped reversed relation: %s -%s-> %s", a.name, r.predicate, b.name)
                a, b = b, a
            key = (a.id, b.id, r.predicate.strip().lower())
            if key in seen_rel:
                continue
            seen_rel.add(key)
            basis = next((c.finding.id for c in cands if c.cid in r.basis_ids), None)
            links.append(EntityLink(case_id=case_id, entity_id=a.id, target_entity_id=b.id,
                                    relation=r.predicate.strip()[:100], finding_id=basis))
    links += possessive_owner_links(case_id, cands, cid_to_entity, links, texts or {})
    return entities, links, finding_to_entity


# ---------------- code rule: "my <vehicle>" + plate in the same source -> owner_of ----------------
_MY_VEHICLE_RE = re.compile(
    r"(?<!\w)my(?!\w)[^.।?!]{0,40}?(?<!\w)(motorcycle|motor ?bike|bike|scooter|scooty|car|vehicle)(?!\w)"
    r"|(?:मेरी|मेरा|मेरे)\s+(?:\S+\s+){0,3}?(?:bike|motorcycle|scooter|car|गाड़ी|गाडी|मोटरसाइकिल|मोटर साइकिल|"
    r"स्कूटर|स्कूटी|कार|बाइक|वाहन)",
    re.IGNORECASE,
)
_OWNER_ROLE_RE = re.compile(r"complainant|informant|caller|owner|victim|शिकायतकर्ता|सूचनाकर्ता|मालिक|फोन करने",
                            re.IGNORECASE)


def possessive_owner_links(case_id: str, cands: list[Candidate], cid_to_entity: dict[str, Entity],
                           existing: list[EntityLink], texts: dict[str, str]) -> list[EntityLink]:
    """In a source that says "my <vehicle>" and names exactly one plated vehicle and exactly one complainant /
    caller / owner, add <that person> owner_of <that vehicle>. Ambiguous sources get nothing."""
    have = {(l.entity_id, l.target_entity_id, l.relation) for l in existing if l.target_entity_id}
    out: list[EntityLink] = []
    by_file: dict[str, list[Candidate]] = {}
    for c in cands:
        by_file.setdefault(c.finding.citations[0].file_id, []).append(c)
    for fid, cs in by_file.items():
        if not _MY_VEHICLE_RE.search(re.sub(r"\s+", " ", texts.get(fid, ""))):
            continue
        vehicles = {cid_to_entity[c.cid].id: c for c in cs
                    if c.entity_type == "vehicle" and any(k.startswith("plate:") for k in deterministic_keys(c))}
        owners = {cid_to_entity[c.cid].id: c for c in cs
                  if c.entity_type == "person" and not c.appearance_only
                  and _OWNER_ROLE_RE.search((c.finding.extra or {}).get("role") or "")}
        if len(vehicles) != 1 or len(owners) != 1:
            continue
        (vid, vc), (pid, pc) = next(iter(vehicles.items())), next(iter(owners.items()))
        if (pid, vid, "owner_of") in have:
            continue
        have.add((pid, vid, "owner_of"))
        log.info("Rule owner_of: %s -> %s (\"my <vehicle>\" in %s)", pc.name_en or pc.name, vc.name_en or vc.name,
                 pc.filename)
        out.append(EntityLink(case_id=case_id, entity_id=pid, target_entity_id=vid, relation="owner_of",
                              finding_id=vc.finding.id))
    return out
