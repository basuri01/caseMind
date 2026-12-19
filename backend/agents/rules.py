"""Deterministic post-extraction rules (no AI): certainty by rule, procedural events, clean labelled names.

These run on every extraction (including cached ones), so changing a rule re-applies on the next pipeline
run without any Gemini request.
"""
from __future__ import annotations

import re
import unicodedata

from snippets import normalize

# ---------------- certainty by rule ----------------
_DIGIT_RUN = re.compile(r"\d{1,2}(?:[:.]\d{2})?")
_PLATE = re.compile(r"\b[A-Z]{2}\s?-?\d{1,2}\s?-?[A-Z]{1,3}\s?-?\d{3,4}\b", re.IGNORECASE)
_PHONE = re.compile(r"\+?\d[\d\s-]{8,}\d")
_AMOUNT = re.compile(r"(?:rs\.?|₹|inr)\s*[\d,]+(?:\.\d+)?", re.IGNORECASE)
_TIME_FILLER = re.compile(r"\b(at|about|around|approx\.?|approximately|roughly|nearly|by|on|the|of)\b", re.I)


def ascii_digits(s: str) -> str:
    """Devanagari (and other) digits -> ASCII, so '९:३०' matches '9:30'."""
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in s)


def _norm(s: str) -> str:
    return ascii_digits(normalize(s)).replace(".", ":")


def time_in_snippet(raw_time: str, snippet: str) -> bool:
    """Does every time value in raw_time appear in the snippet? Times without digits must appear as text."""
    if not raw_time or not raw_time.strip():
        return True
    rt, sn = _norm(raw_time), _norm(snippet)
    tokens = _DIGIT_RUN.findall(rt)
    if tokens:
        return all(re.search(rf"(?<![\d:]){re.escape(t)}(?![\d:])", sn) for t in tokens)
    core = re.sub(r"\s+", " ", _TIME_FILLER.sub(" ", rt)).strip()
    return not core or core in sn


def key_values(text: str) -> list[tuple[str, str]]:
    """(kind, value) for plates, phone numbers and amounts mentioned in text."""
    out: list[tuple[str, str]] = []
    for m in _PLATE.finditer(text or ""):
        out.append(("plate", m.group(0)))
    for m in _PHONE.finditer(text or ""):
        if len(re.sub(r"\D", "", m.group(0))) >= 10:
            out.append(("phone", m.group(0)))
    for m in _AMOUNT.finditer(text or ""):
        out.append(("amount", m.group(0)))
    return out


def value_in_snippet(kind: str, value: str, snippet: str) -> bool:
    if kind == "plate":
        return re.sub(r"[^A-Z0-9]", "", value.upper()) in re.sub(r"[^A-Z0-9]", "", ascii_digits(snippet).upper())
    digits = re.sub(r"\D", "", ascii_digits(value))
    sn_digits = re.sub(r"\D", "", ascii_digits(snippet))
    if kind == "phone":
        return digits[-10:] in sn_digits
    return digits in sn_digits  # amount


def rule_certainty(certainty: str, snippet: str, *, raw_time: str = "", texts: tuple[str, ...] = ()) -> tuple[str, str | None]:
    """Downgrade 'direct' to 'paraphrase' when a time or key value is not in the quote. Never upgrades.

    Returns (certainty, reason or None).
    """
    if certainty != "direct":
        return certainty, None
    if not time_in_snippet(raw_time, snippet):
        return "paraphrase", f"time '{raw_time}' is not in the quoted text"
    for t in texts:
        for kind, value in key_values(t):
            if not value_in_snippet(kind, value, snippet):
                return "paraphrase", f"{kind} '{value}' is not in the quoted text"
    return certainty, None


# ---------------- procedural events ----------------
_PROCEDURAL = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(read|reads|has read|have read|had read)\b.{0,40}\bstatement\b",
    r"\bstatement\b.{0,40}\b(is|was) (correct|true|read)\b",
    r"\bsign(s|ed|ing|ature)?\b.{0,40}\b(statement|fir|report|document|memo)\b",
    r"\b(statement|fir|report|document|memo)\b.{0,40}\bsign(ed|ature)\b",
    r"\bstatement (was |is )?recorded by\b",
    r"\bthumb impression\b",
    r"हस्ताक्षर",
    r"बयान पढ़ (लिया|ली)",
)]


def is_procedural(*texts: str) -> bool:
    """Formal steps of record-keeping (reading/signing a statement) rather than case events."""
    return any(p.search(t or "") for t in texts for p in _PROCEDURAL)


# ---------------- labelled names ----------------
# "District: Gautam Buddh Nagar          Police Station: Sector 20, Noida"
_LABEL = re.compile(r"(?:^|\s{2,}|;\s*|\|\s*)([A-Za-z\u0900-\u097F][\w\u0900-\u097F .()/-]{1,30}?):\s*")
_NUMBERING = re.compile(r"^\s*\d+[.)]\s*")
# Labels that are part of the place's name (kept as a prefix); others are dropped.
_NAME_LABELS = {"police station", "ps", "thana", "थाना", "post office", "village", "ward"}
_KNOWN_LABELS = _NAME_LABELS | {
    "district", "location", "address", "place", "place of occurrence", "place of incident", "area", "city",
    "state", "sector", "locality", "landmark", "tehsil", "pin", "pin code", "name", "जिला", "पता", "स्थान",
}


def split_labelled(text: str) -> dict[str, str]:
    """Parse 'Label: value  Label: value' into an ordered dict; {} when the text has no labels."""
    t = _NUMBERING.sub("", text or "").strip()
    matches = list(_LABEL.finditer(t))
    if not matches or matches[0].start() > 0 and t[: matches[0].start()].strip():
        return {}
    if len(matches) == 1 and matches[0].group(1).strip().lower() not in _KNOWN_LABELS:
        return {}  # one unknown "label" is probably prose ("Rahul said: ...")
    fields: dict[str, str] = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(t)
        value = re.sub(r"\s+", " ", t[m.end():end]).strip(" ,;|")
        if value:
            fields[m.group(1).strip()] = value
    return fields


def clean_name(text: str) -> tuple[str, dict[str, str]]:
    """Clean a labelled/numbered name. Returns (clean name, fields).

    'District: Gautam Buddh Nagar   Police Station: Sector 20, Noida'
        -> ('Police Station Sector 20, Noida, Gautam Buddh Nagar', {...})
    '2. Place of occurrence: Outside Sharma General Store' -> ('Outside Sharma General Store', {...})
    """
    fields = split_labelled(text)
    if not fields:
        return re.sub(r"\s+", " ", _NUMBERING.sub("", text or "")).strip(), {}
    parts = []
    for label, value in reversed(list(fields.items())):  # most specific (usually last) first
        parts.append(f"{label} {value}" if label.lower() in _NAME_LABELS else value)
    return ", ".join(parts), fields


# ---------------- neutral roles ----------------
_GUILT_ROLE_RE = re.compile(
    r"suspect|accused|thief|culprit|offender|criminal|perpetrator|चोर|संदिग्ध|आरोपी|अपराधी|मुलजिम", re.IGNORECASE)
NEUTRAL_ROLE = "person described in the source"


def neutral_role(role: str | None) -> tuple[str, bool]:
    """The app never labels anyone a suspect/accused/thief: such roles become a neutral label.
    Returns (role, changed); the caller keeps the model's wording in extra.role_model."""
    if role and _GUILT_ROLE_RE.search(role):
        return NEUTRAL_ROLE, True
    return role or "", False
