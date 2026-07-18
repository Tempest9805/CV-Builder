"""PDF text extraction via PyMuPDF.

Read-only: the source PDFs are opened but never written. Used by the
``analyze-docs`` command to dump structured text from every source resume so a
human can review it before authoring the Master Career Database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF


# Uppercase-ish lines that look like resume section headers.
_HEADER_RE = re.compile(r"^[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ &/]{2,40}$")


@dataclass
class ExtractedSection:
    heading: str
    lines: list[str] = field(default_factory=list)


@dataclass
class ExtractedDocument:
    source: Path
    page_count: int
    raw_text: str
    sections: list[ExtractedSection] = field(default_factory=list)


class PyMuPdfExtractor:
    """Extracts plain text and a naive section breakdown from a PDF."""

    def extract(self, path: Path) -> ExtractedDocument:
        with fitz.open(path) as doc:
            pages = [page.get_text("text") for page in doc]
            page_count = doc.page_count
        raw_text = "\n".join(pages)
        return ExtractedDocument(
            source=path,
            page_count=page_count,
            raw_text=raw_text,
            sections=self._split_sections(raw_text),
        )

    def extract_many(self, paths: list[Path]) -> list[ExtractedDocument]:
        return [self.extract(p) for p in paths]

    @staticmethod
    def _split_sections(text: str) -> list[ExtractedSection]:
        sections: list[ExtractedSection] = []
        current = ExtractedSection(heading="(header)")
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if _HEADER_RE.match(line):
                sections.append(current)
                current = ExtractedSection(heading=line)
            else:
                current.lines.append(line)
        sections.append(current)
        return [s for s in sections if s.lines or s.heading != "(header)"]
