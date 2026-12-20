"""Turn document evidence into numbered lines so every citation can point to a page and line.

Line numbering rules (shown to the officer, used by the verification agent):
- .txt / .md: page 1; line numbers are the file's own line numbers (blank lines counted), so "L12" matches
  line 12 in any text editor.
- .pdf: per page, lines of the text extracted by pypdf (pypdf drops blank lines). "p2 L5" = page 2, 5th
  extracted line. The processed text is saved so the UI can show exactly what was numbered.
- A PDF with (almost) no extractable text is treated as scanned: has_text_layer=False, and the document agent
  sends the PDF itself to Gemini instead.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

MIN_CHARS_PER_PAGE = 20


@dataclass
class SourceText:
    pages: list[list[str]] = field(default_factory=list)  # pages[p-1][l-1] = text of page p, line l
    has_text_layer: bool = True
    method: str = "text"  # text | pdf_text | pdf_scanned

    def line(self, page: int, line: int) -> str | None:
        if 1 <= page <= len(self.pages) and 1 <= line <= len(self.pages[page - 1]):
            return self.pages[page - 1][line - 1]
        return None

    def lines_range(self, page: int, start: int, end: int | None = None) -> str:
        end = end or start
        if not (1 <= page <= len(self.pages)):
            return ""
        lines = self.pages[page - 1]
        start = max(start, 1)
        end = min(max(end, start), len(lines))
        return "\n".join(lines[start - 1:end])

    def full_text(self) -> str:
        return "\n".join("\n".join(p) for p in self.pages)

    def marked(self) -> str:
        """Text for the model: every non-blank line prefixed with [pX Ly]. Blank lines keep their numbers."""
        out = []
        for p, lines in enumerate(self.pages, start=1):
            for i, text in enumerate(lines, start=1):
                if text.strip():
                    out.append(f"[p{p} L{i}] {text}")
        return "\n".join(out)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=1)

    @classmethod
    def from_json(cls, raw: str) -> SourceText:
        return cls(**json.loads(raw))


def decode_text(data: bytes) -> str:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def split_lines(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


class UnreadableFile(ValueError):
    """The evidence file could not be read (corrupt, encrypted or not what its extension says)."""


def extract(path: Path | str, mime_type: str) -> SourceText:
    p = Path(path)
    if mime_type == "application/pdf" or p.suffix.lower() == ".pdf":
        try:
            return _extract_pdf(p)
        except (OSError, MemoryError):
            raise
        except Exception as e:  # pypdf raises many types for broken files
            raise UnreadableFile(f"{p.name.split('_', 1)[-1]} could not be read as a PDF ({type(e).__name__}: "
                                 f"{str(e)[:200]}). The file may be corrupt, encrypted or not a PDF.") from e
    lines = split_lines(decode_text(p.read_bytes()))
    while lines and not lines[-1].strip():  # trailing newline(s) are not lines anyone would cite
        lines.pop()
    return SourceText(pages=[lines], has_text_layer=True, method="text")


def _extract_pdf(p: Path) -> SourceText:
    from pypdf import PdfReader

    reader = PdfReader(str(p))
    pages: list[list[str]] = []
    total_chars = 0
    for page in reader.pages:
        txt = page.extract_text() or ""
        total_chars += len(txt.strip())
        pages.append([ln for ln in split_lines(txt)])
    has_text = total_chars >= MIN_CHARS_PER_PAGE * max(len(pages), 1)
    return SourceText(pages=pages, has_text_layer=has_text, method="pdf_text" if has_text else "pdf_scanned")
