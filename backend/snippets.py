"""Check that a quoted snippet really appears in the source text at the cited place.

normalise -> exact substring check -> fuzzy check against sliding windows of similar length
(SequenceMatcher ratio >= FUZZY_THRESHOLD). Pure functions, no AI; used at extraction time by the document
agent and later by the verification agent.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from textsource import SourceText

FUZZY_THRESHOLD = 0.9
WINDOW_SCALES = (0.8, 0.9, 1.0, 1.1, 1.2)

_TRANSLATE = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "`": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2033": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ",
    "\u200b": None, "\u200c": None, "\u200d": None, "\ufeff": None,
})


def normalize(text: str) -> str:
    """Unicode NFKC, unify quotes/dashes/spaces, drop zero-width chars, casefold, collapse whitespace."""
    t = unicodedata.normalize("NFKC", text or "").translate(_TRANSLATE).casefold()
    return re.sub(r"\s+", " ", t).strip()


def fuzzy_best(snippet_n: str, text_n: str) -> float:
    """Best SequenceMatcher ratio of the (normalised) snippet against windows of similar length in text."""
    n = len(snippet_n)
    if n == 0 or not text_n:
        return 0.0
    best = 0.0
    step = 1 if len(text_n) <= 5000 else max(1, n // 10)
    sm = SequenceMatcher(autojunk=False)
    sm.set_seq2(snippet_n)
    for scale in WINDOW_SCALES:
        w = max(1, round(n * scale))
        if w > len(text_n):
            w = len(text_n)
        for start in range(0, len(text_n) - w + 1, step):
            sm.set_seq1(text_n[start:start + w])
            if sm.real_quick_ratio() < FUZZY_THRESHOLD or sm.quick_ratio() < FUZZY_THRESHOLD:
                continue
            r = sm.ratio()
            if r > best:
                best = r
                if best >= 0.999:
                    return best
    return best


@dataclass
class SnippetCheck:
    status: str  # verified | failed
    method: str  # exact | fuzzy | none
    score: float
    note: str


def check_in_text(snippet: str, text: str) -> SnippetCheck:
    s, t = normalize(snippet), normalize(text)
    if not s:
        return SnippetCheck("failed", "none", 0.0, "No quoted snippet was given")
    if s in t:
        return SnippetCheck("verified", "exact", 1.0, "Snippet found verbatim (after normalisation)")
    score = fuzzy_best(s, t)
    if score >= FUZZY_THRESHOLD:
        return SnippetCheck("verified", "fuzzy", score, f"Snippet matches the source closely (similarity {score:.2f})")
    return SnippetCheck("failed", "none", score, f"Snippet not found in the cited text (best similarity {score:.2f})")


def find_elsewhere(snippet: str, src: SourceText, span: int) -> str | None:
    """Smallest location ('p1 L12-13', up to `span` lines) where the snippet appears verbatim, if any."""
    s = normalize(snippet)
    if not s:
        return None
    for length in range(1, max(span, 1) + 1):
        for p, lines in enumerate(src.pages, start=1):
            for start in range(1, len(lines) - length + 2):
                end = start + length - 1
                if s in normalize(src.lines_range(p, start, end)):
                    return f"p{p} L{start}" + (f"-{end}" if end != start else "")
    return None


def check_citation(snippet: str, src: SourceText, page: int, line_start: int, line_end: int) -> SnippetCheck:
    """Verify a page/line citation against numbered source text."""
    if not src.has_text_layer:
        return SnippetCheck("unverified", "none", 0.0, "Source has no text layer; snippet cannot be checked in code")
    cited = src.lines_range(page, line_start, line_end or line_start)
    if not cited:
        return SnippetCheck("failed", "none", 0.0, f"Cited location p{page} L{line_start}-{line_end} does not exist")
    res = check_in_text(snippet, cited)
    if res.status == "failed":
        span = (line_end or line_start) - line_start + 1
        where = find_elsewhere(snippet, src, span + 2)
        if where:
            res.note = f"Snippet is in the source but at {where}, not at the cited lines"
    return res
