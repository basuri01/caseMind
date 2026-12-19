"""Written or spoken times and dates (English and Hindi) -> clock values. Pure code, no API.

parse_time("around 9:10 PM")   -> 21:10, approximate (tolerance 15 min), basis "explicit"
parse_time("रात 9:30 बजे")      -> 21:30, basis "context_word" (AM/PM inferred from रात)
parse_time("सवा दस बजे")        -> 10:15 or 22:15, basis "unknown" (the caller picks using other events)
parse_time("09:40 to 10:30")   -> 09:40-10:30, basis "24h" (two-digit hour = 24-hour clock)
parse_date("दिनांक 10/12", default_year=2026) -> 2026-12-10 (Indian order: day/month)

Times are minutes since midnight. A time whose AM/PM is not stated has two candidates; it is never guessed
here. The timeline (agents/timeline.py) picks one from the surrounding events and marks it inferred.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

APPROX_TOLERANCE_MINUTES = 15  # "around 9:10" = 8:55-9:25

_APPROX_WORDS = [
    "around", "about", "approx", "approximately", "roughly", "nearly", "almost", "or so", "ish",
    "लगभग", "करीब", "क़रीब", "तकरीबन", "तक़रीबन", "अंदाजन", "अंदाज़न", "आसपास", "के आस पास", "के आसपास",
]
# context word -> period of day
_CONTEXT_WORDS = {
    "night": "night", "tonight": "night", "रात": "night", "रात्रि": "night", "आधी रात": "midnight",
    "midnight": "midnight", "evening": "evening", "शाम": "evening", "सायं": "evening", "संध्या": "evening",
    "morning": "morning", "सुबह": "morning", "सुबह-सुबह": "morning", "प्रातः": "morning", "सवेरे": "morning",
    "सवेरा": "morning", "afternoon": "afternoon", "दोपहर": "afternoon", "noon": "noon",
}
_HINDI_NUMBERS = {
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6, "छे": 6, "छ": 6, "सात": 7,
    "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
    "पंद्रह": 15, "बीस": 20, "पच्चीस": 25, "तीस": 30, "पैंतीस": 35, "चालीस": 40, "पैंतालीस": 45,
    "पचास": 50, "पचपन": 55,
}
_EN_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "forty-five": 45, "fifty": 50,
}
_HI_MONTHS = {
    "जनवरी": 1, "फरवरी": 2, "फ़रवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
}
_EN_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


@dataclass
class ParsedTime:
    start: list[int]  # candidate minutes since midnight: one if AM/PM is known, two (AM, PM) if not
    end: list[int] | None = None  # same for the end of a range ("09:40 to 10:30")
    basis: str = "unknown"  # explicit (AM/PM written) | 24h | context_word | unknown
    context: str | None = None  # the context word used (e.g. "रात")
    approximate: bool = False
    tolerance_minutes: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def decided(self) -> bool:
        return len(self.start) == 1

    @property
    def meridiem_inferred(self) -> bool:
        return self.basis == "context_word"


def ascii_digits(s: str) -> str:
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in s)


def _clean(s: str) -> str:
    t = ascii_digits(unicodedata.normalize("NFC", s or "")).casefold()
    t = re.sub(r"(?<=\d)\s*[.]\s*(?=\d{2}\b)", ":", t)  # 9.10 -> 9:10
    t = re.sub(r"\b([ap])\.\s?m\.?", r"\1m", t)  # p.m. -> pm
    t = t.replace("बजकर", " बजकर ")
    return re.sub(r"\s+", " ", t).strip()


def _has_word(t: str, w: str) -> bool:
    if re.fullmatch(r"[a-z\- ]+", w):
        return re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) is not None
    return w in t  # Devanagari: no \b support for combining marks; substring is enough for these words


def _context(t: str) -> str | None:
    # longest match first so "आधी रात" wins over "रात"
    for w in sorted(_CONTEXT_WORDS, key=len, reverse=True):
        if _has_word(t, w):
            return w
    return None


def _apply_period(h: int, m: int, period: str) -> int | None:
    """12-hour h (1-12) + period of day -> minutes since midnight."""
    if period == "midnight":
        return (0 if h == 12 else h) * 60 + m if h in (12, 1, 2, 3) else None
    if period == "noon":
        return 12 * 60 + m if h == 12 else None
    if period == "morning":
        return (h % 12) * 60 + m
    if period == "afternoon":
        return (12 if h == 12 else h + 12) * 60 + m if h <= 6 or h == 12 else None
    if period == "evening":
        return (h % 12 + 12) * 60 + m if h != 12 else None
    if period == "night":
        if h == 12:
            return m  # 12 at night = 00:xx
        if 1 <= h <= 4:
            return h * 60 + m  # late night, AM
        return (h + 12) * 60 + m
    return None


@dataclass
class _Clock:
    h: int
    m: int
    two_digit_hour: bool = False
    meridiem: str | None = None  # am | pm


_NUM_TIME = re.compile(r"(?<![\d:])(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*(am|pm|hrs|hours|बजे|बजकर|o'?clock)?(?![\d:])")


def _hindi_word_time(t: str) -> _Clock | None:
    """सवा दस, साढ़े नौ, पौने बारह, डेढ़, ढाई, नौ बजे, नौ बजकर बीस मिनट (number words, not digits)."""
    words = "|".join(sorted(map(re.escape, _HINDI_NUMBERS), key=len, reverse=True))
    if re.search(r"डेढ़|डेढ", t):
        return _Clock(1, 30)
    if "ढाई" in t:
        return _Clock(2, 30)
    m = re.search(rf"(सवा|साढ़े|साढे|पौने)\s*({words}|\d{{1,2}})", t)
    if m:
        word, num = m.groups()
        n = int(num) if num.isdigit() else _HINDI_NUMBERS[num]
        if word == "सवा":
            return _Clock(n, 15)
        if word in ("साढ़े", "साढे"):
            return _Clock(n, 30)
        return _Clock(12 if n == 1 else n - 1, 45)  # पौने दस = 9:45
    m = re.search(rf"({words})\s*(?:बजे|बजकर)(?:\s*({words}|\d{{1,2}})\s*मिनट)?", t)
    if m and _HINDI_NUMBERS[m.group(1)] <= 12:
        mins = m.group(2)
        mm = 0 if not mins else int(mins) if mins.isdigit() else _HINDI_NUMBERS[mins]
        return _Clock(_HINDI_NUMBERS[m.group(1)], mm)
    return None


def _english_word_time(t: str) -> _Clock | None:
    words = "|".join(sorted(map(re.escape, _EN_NUMBERS), key=len, reverse=True))
    m = re.search(rf"\b(half|quarter)\s+(past|to)\s+({words}|\d{{1,2}})\b", t)
    if m:
        frac, rel, num = m.groups()
        n = int(num) if num.isdigit() else _EN_NUMBERS[num]
        if rel == "past":
            return _Clock(n, 30 if frac == "half" else 15)
        return _Clock(12 if n == 1 else n - 1, 45) if frac == "quarter" else None
    m = re.search(rf"\b({words}|\d{{1,2}})(?:\s+minutes?)?\s+(past|to)\s+({words}|\d{{1,2}})\b", t)
    if m:
        mins, rel, num = m.groups()
        mi = int(mins) if mins.isdigit() else _EN_NUMBERS[mins]
        n = int(num) if num.isdigit() else _EN_NUMBERS[num]
        if mi < 60 and 1 <= n <= 12:
            return _Clock(n, mi) if rel == "past" else _Clock(12 if n == 1 else n - 1, 60 - mi)
    m = re.search(rf"\b({words})\s+o'?clock\b", t)
    if m and _EN_NUMBERS[m.group(1)] <= 12:
        return _Clock(_EN_NUMBERS[m.group(1)], 0)
    m = re.search(rf"\b({words})\s+(am|pm)\b", t)
    if m and _EN_NUMBERS[m.group(1)] <= 12:
        return _Clock(_EN_NUMBERS[m.group(1)], 0, meridiem=m.group(2))
    return None


def _digit_times(t: str) -> list[_Clock]:
    out: list[_Clock] = []
    for m in _NUM_TIME.finditer(t):
        hs, ms, suffix = m.groups()
        # a bare number with no minutes and no time word is not a time ("Sector 18", "2 men")
        if ms is None and suffix is None:
            continue
        h, mi = int(hs), int(ms or 0)
        if h > 23 or mi > 59:
            continue
        mer = suffix if suffix in ("am", "pm") else None
        out.append(_Clock(h, mi, two_digit_hour=len(hs) == 2 and hs.startswith("0") or h == 0, meridiem=mer))
    return out


def _resolve(c: _Clock, period: str | None) -> tuple[list[int], str]:
    """-> (candidate minutes, basis)."""
    if c.meridiem:
        if c.h > 12:
            return [c.h * 60 + c.m], "24h"  # "21:10 pm": the 24-hour value wins
        return [((c.h % 12) + (12 if c.meridiem == "pm" else 0)) * 60 + c.m], "explicit"
    if c.h > 12 or c.h == 0 or c.two_digit_hour:
        return [c.h * 60 + c.m], "24h"
    if period:
        v = _apply_period(c.h, c.m, period)
        if v is not None:
            return [v], "context_word"
    return [(c.h % 12) * 60 + c.m, (c.h % 12 + 12) * 60 + c.m], "unknown"


def parse_time(raw: str | None) -> ParsedTime | None:
    """A time as written/spoken -> ParsedTime, or None if there is no clock time in it."""
    if not raw or not raw.strip():
        return None
    t = _clean(raw)
    approximate = any(_has_word(t, w) for w in _APPROX_WORDS)
    ctx_word = _context(t)
    period = _CONTEXT_WORDS.get(ctx_word) if ctx_word else None

    clocks = _digit_times(t)
    if not clocks:
        c = _hindi_word_time(t) or _english_word_time(t)
        clocks = [c] if c else []
    if not clocks and period in ("noon", "midnight"):
        v = 12 * 60 if period == "noon" else 0
        return ParsedTime(start=[v], basis="explicit", approximate=approximate,
                          tolerance_minutes=APPROX_TOLERANCE_MINUTES if approximate else 0)
    if not clocks:
        return None
    start, basis = _resolve(clocks[0], period)
    end = None
    notes: list[str] = []
    if len(clocks) > 1:
        # range: the end inherits the start's AM/PM when it has none of its own ("9:40 to 10:30 pm")
        e = clocks[1]
        if e.meridiem is None and clocks[0].meridiem and not (e.h > 12 or e.two_digit_hour):
            e.meridiem = clocks[0].meridiem
        if clocks[0].meridiem is None and e.meridiem and not (clocks[0].h > 12 or clocks[0].two_digit_hour):
            clocks[0].meridiem = e.meridiem
            start, basis = _resolve(clocks[0], period)
        end, _ = _resolve(e, period)
        if len(end) != len(start):
            end = end[:1] * len(start) if len(end) == 1 else [end[0] if s < 720 else end[1] for s in start]
        if len(clocks) > 2:
            notes.append(f"{len(clocks)} times in '{raw}'; the first two are used as a range")
    return ParsedTime(start=start, end=end, basis=basis, context=ctx_word if basis == "context_word" else None,
                      approximate=approximate, tolerance_minutes=APPROX_TOLERANCE_MINUTES if approximate else 0,
                      notes=notes)


# ---------------- dates ----------------
_NUM_DATE = re.compile(r"(?<!\d)(\d{1,4})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?(?!\d)")


def parse_date(raw: str | None, *, default_year: int | None = None) -> date | None:
    """'10/12/2026', '10-12-26', '2026-12-10', 'दिनांक 10/12', '10 December 2026', '10 दिसंबर' -> date.

    Numbers are read day/month/year (Indian order) unless the first number has four digits.
    """
    if not raw or not raw.strip():
        return None
    t = ascii_digits(unicodedata.normalize("NFC", raw)).casefold()
    m = _NUM_DATE.search(t)
    if m:
        a, b, c = m.groups()
        try:
            if len(a) == 4:
                return date(int(a), int(b), int(c)) if c else None
            year = int(c) if c else default_year
            if year is None:
                return None
            if year < 100:
                year += 2000
            return date(year, int(b), int(a))
        except ValueError:
            return None
    month = None
    for name, num in _HI_MONTHS.items():
        if name in t:
            month = num
    if month is None:
        mm = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t)
        month = _EN_MONTHS[mm.group(1)] if mm else None
    if month is None:
        return None
    nums = [int(x) for x in re.findall(r"(?<!\d)\d{1,4}(?!\d)", t)]
    day = next((n for n in nums if 1 <= n <= 31), None)
    year = next((n for n in nums if n >= 1900), default_year)
    if day is None or year is None:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def fmt_minutes(v: int) -> str:
    return f"{v // 60 % 24:02d}:{v % 60:02d}"
