"""Generate fir.pdf from fir.txt (text-layer PDF, so citations can be checked).

Run from the repo root:  backend/.venv/Scripts/python sample_case/make_fir_pdf.py
"""
from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).resolve().parent


def main() -> None:
    lines = (HERE / "fir.txt").read_text(encoding="utf-8").splitlines()
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    for line in lines:
        pdf.cell(0, 5, line, new_x="LMARGIN", new_y="NEXT")
    out = HERE / "fir.pdf"
    pdf.output(str(out))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
