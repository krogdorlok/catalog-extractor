"""Reference text dump, independent of PyMuPDF, for Codex and manual checks.

Usage: python qa/reference_text.py <pdf> <out.txt>
Each page starts with a line '=== PDF PAGE <n> (label <label>) ===' and ends with a form feed.
ponytail: pypdf layout mode stands in for `pdftotext -layout` (poppler would need ~7 brew packages; disk is tight).
"""
import sys
from pypdf import PdfReader


def main(pdf, out):
    r = PdfReader(pdf)
    labels = r.page_labels
    with open(out, "w", encoding="utf-8") as f:
        for i, page in enumerate(r.pages):
            try:
                text = page.extract_text(extraction_mode="layout")
            except Exception as e:  # keep going; record the failure in the dump
                text = f"[pypdf extraction failed: {e!r}]"
            f.write(f"=== PDF PAGE {i + 1} (label {labels[i]}) ===\n{text}\n\f")


if __name__ == "__main__":
    main(*sys.argv[1:3])
