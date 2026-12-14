"""Build docs/Ultimate-Strategy-Dash-Changelog.pdf from docs/CHANGELOG.md.

    python tools/changelog.py

The Markdown file is the one source: this reads it and sets it in the same
style as the manual, so the two documents sit side by side in docs/. Only
what CHANGELOG.md uses is understood - `#` and `##` headings, `- ` bullets
with continuation lines, paragraphs, **bold** and `code` (both shown plain).
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from minipdf import Pdf                                           # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
SOURCE = os.path.join(DOCS, "CHANGELOG.md")
OUT = os.path.join(DOCS, "Ultimate-Strategy-Dash-Changelog.pdf")

INK = (0.05, 0.09, 0.16)
QUIET = (0.35, 0.37, 0.40)

# The base-14 fonts speak Latin-1 only: anything outside it is spelled out.
PLAIN = {"—": " - ", "–": "-", "→": "->", "…": "...",
         "‘": "'", "’": "'", "“": '"', "”": '"',
         "·": "-"}


def plain(text: str) -> str:
    """Markdown inline marks off, and the text made Latin-1."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = text.replace("`", "")
    for char, sub in PLAIN.items():
        text = text.replace(char, sub)
    return re.sub(r"  +", " ", text).strip()


def blocks(markdown: str) -> list[tuple[str, str]]:
    """("title" | "version" | "bullet" | "para", text), lines joined up."""
    out: list[tuple[str, str]] = []
    kind, buf = None, []

    def flush():
        nonlocal kind, buf
        if kind and buf:
            out.append((kind, plain(" ".join(buf))))
        kind, buf = None, []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush()
        elif line.startswith("## "):
            flush()
            out.append(("version", plain(line[3:])))
        elif line.startswith("# "):
            flush()
            out.append(("title", plain(line[2:])))
        elif line.startswith("- "):
            flush()
            kind, buf = "bullet", [line[2:]]
        elif kind is not None:
            buf.append(line.strip())
        else:
            kind, buf = "para", [line.strip()]
    flush()
    return out


def build(source: str = SOURCE, out: str = OUT) -> Pdf:
    with open(source, encoding="utf-8") as fh:
        parts = blocks(fh.read())
    pdf = Pdf()
    for kind, text in parts:
        if kind == "title":
            pdf.space(20)
            pdf.line(text.upper(), "F2", 26, INK)
            pdf.space(10)
        elif kind == "version":
            pdf.heading(text, 14)
        elif kind == "bullet":
            pdf.bullet(text)
        else:
            pdf.para(text)
    pdf.number_pages()
    pdf.save(out)
    return pdf


def main() -> int:
    pdf = build()
    print(f"wrote {OUT}  ({os.path.getsize(OUT):,} bytes, "
          f"{len(pdf.pages)} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
