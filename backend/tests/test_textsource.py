from pathlib import Path

from fpdf import FPDF

from textsource import decode_text, extract

SAMPLE = Path(__file__).resolve().parents[2] / "sample_case"


def test_txt_line_numbers_match_editor_including_blank_lines(tmp_path):
    p = tmp_path / "s.txt"
    p.write_bytes("first\n\nthird line\r\nfourth\n\n".encode("utf-8"))
    src = extract(p, "text/plain")
    assert src.pages == [["first", "", "third line", "fourth"]]
    assert src.line(1, 3) == "third line"
    marked = src.marked()
    assert "[p1 L3] third line" in marked and "[p1 L2]" not in marked  # blank lines keep numbers, aren't sent


def test_hindi_text_and_bom_decoding(tmp_path):
    p = tmp_path / "hi.txt"
    p.write_bytes("\ufeffमैंने अपनी दुकान रात 9:30 बजे बंद की।".encode("utf-8"))
    src = extract(p, "text/plain")
    assert src.line(1, 1) == "मैंने अपनी दुकान रात 9:30 बजे बंद की।"
    assert decode_text("ab".encode("utf-16")) == "ab"


def test_sample_fir_pdf_has_text_layer_and_lines():
    src = extract(SAMPLE / "fir.pdf", "application/pdf")
    assert src.has_text_layer and src.method == "pdf_text"
    assert "at about 9:00 PM I parked my black" in src.line(1, 18)


def test_pdf_without_text_is_scanned(tmp_path):
    pdf = FPDF()
    pdf.add_page()
    pdf.rect(10, 10, 50, 50)
    out = tmp_path / "scan.pdf"
    pdf.output(str(out))
    src = extract(out, "application/pdf")
    assert not src.has_text_layer and src.method == "pdf_scanned"


def test_lines_range_clamps():
    from textsource import SourceText

    s = SourceText(pages=[["a", "b", "c"]])
    assert s.lines_range(1, 2, 9) == "b\nc"
    assert s.lines_range(2, 1) == ""


def test_clean_snippet_strips_copied_line_markers():
    from agents.common import clean_snippet

    raw = "At around 9:10 PM I saw a man\n[p1 L13] in a red jacket near the black motorcycle"
    assert clean_snippet(raw) == "At around 9:10 PM I saw a man\nin a red jacket near the black motorcycle"
    assert clean_snippet("[p2 L5] रात 9:30 बजे") == "रात 9:30 बजे"
    assert clean_snippet("Price [note] p1 L2 stays") == "Price [note] p1 L2 stays"
