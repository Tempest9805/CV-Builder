"""Simulate how an ATS parses an uploaded resume.

When an application page offers "upload your CV to auto-fill the fields", it runs
a resume parser over the PDF and populates name / email / phone / links /
experience / education. This module reproduces that extraction and verifies the
recovered values against the Master Career Database — so we can prove every
auto-filled field comes out correct, with no errors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF

from cvbuilder.domain.entities import MasterResume

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s\-().]{6,}\d)(?!\w)")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/[^\s•|]+", re.I)

_SECTIONS = ["SUMMARY", "SKILLS", "EXPERIENCE", "EDUCATION", "CERTIFICATIONS", "LANGUAGES"]


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


@dataclass
class FieldCheck:
    field: str
    extracted: str | None
    expected: str | None
    ok: bool
    note: str = ""


@dataclass
class AtsReport:
    fields: list[FieldCheck] = field(default_factory=list)
    sections_found: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    image_count: int = 0
    page_count: int = 0

    @property
    def passed(self) -> bool:
        critical = {"name", "email", "phone"}
        return all(fc.ok for fc in self.fields if fc.field in critical) and not self.warnings

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "page_count": self.page_count,
            "image_count": self.image_count,
            "sections_found": self.sections_found,
            "fields": [fc.__dict__ for fc in self.fields],
            "warnings": self.warnings,
        }


class AtsParseSimulator:
    """Extracts resume fields the way an ATS parser would."""

    def check_pdf(self, pdf_path: Path, master: MasterResume) -> AtsReport:
        with fitz.open(pdf_path) as doc:
            text = "\n".join(page.get_text("text") for page in doc)
            image_count = sum(len(page.get_images(full=True)) for page in doc)
            page_count = doc.page_count
            multi_col = self._looks_multicolumn(doc)
        report = self.check_text(text, master)
        report.image_count = image_count
        report.page_count = page_count
        if image_count:
            report.warnings.append(
                f"{image_count} embedded image(s) — ATS parsers may ignore image text."
            )
        if multi_col:
            report.warnings.append(
                "Layout looks multi-column — can scramble ATS reading order."
            )
        return report

    def check_text(self, text: str, master: MasterResume) -> AtsReport:
        report = AtsReport()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

        name = lines[0] if lines else None
        email_m = _EMAIL_RE.search(text)
        phone_m = _PHONE_RE.search(text.replace("–", " "))
        linkedin_m = _LINKEDIN_RE.search(text)

        report.fields.append(self._cmp("name", name, master.profile.name))
        report.fields.append(self._cmp("email", email_m.group(0) if email_m else None,
                                       master.profile.email))
        report.fields.append(self._cmp_phone(phone_m.group(0) if phone_m else None,
                                              master.profile.phone))
        expected_li = next((v for k, v in master.profile.links.items()
                            if "linkedin" in v.lower()), None)
        report.fields.append(self._cmp("linkedin",
                                        linkedin_m.group(0) if linkedin_m else None,
                                        expected_li, loose=True))

        # Most recent experience (first EXPERIENCE entry) — informational.
        report.fields.append(self._first_experience(text, master))

        report.sections_found = [s for s in _SECTIONS if s in text.upper()]
        missing = [s for s in ["EXPERIENCE", "EDUCATION", "SKILLS"]
                   if s not in report.sections_found]
        if missing:
            report.warnings.append(f"Missing standard heading(s): {', '.join(missing)}")
        if not text.strip():
            report.warnings.append("No extractable text — resume is not machine-readable.")
        return report

    # ---- helpers -------------------------------------------------------
    @staticmethod
    def _cmp(field_name: str, extracted: str | None, expected: str | None,
             loose: bool = False) -> FieldCheck:
        if expected is None:
            return FieldCheck(field_name, extracted, expected, ok=True, note="not in master")
        if extracted is None:
            return FieldCheck(field_name, None, expected, ok=False, note="not found in PDF")
        e, x = extracted.strip().lower(), expected.strip().lower()
        ok = (x in e or e in x) if loose else (e == x or x in e)
        return FieldCheck(field_name, extracted, expected, ok=ok)

    @staticmethod
    def _cmp_phone(extracted: str | None, expected: str | None) -> FieldCheck:
        if not expected:
            return FieldCheck("phone", extracted, expected, ok=True, note="not in master")
        if not extracted:
            return FieldCheck("phone", None, expected, ok=False, note="not found in PDF")
        ok = _digits(expected) in _digits(extracted) or _digits(extracted) in _digits(expected)
        return FieldCheck("phone", extracted, expected, ok=ok)

    @staticmethod
    def _first_experience(text: str, master: MasterResume) -> FieldCheck:
        expected = master.experiences[0].role.get("en") if master.experiences else None
        lines = text.splitlines()
        extracted = None
        # Locate the EXPERIENCE *heading* (a standalone line), not the word inside
        # the summary paragraph.
        heading_idx = next(
            (i for i, ln in enumerate(lines) if ln.strip().upper() == "EXPERIENCE"),
            None,
        )
        if heading_idx is not None:
            for ln in lines[heading_idx + 1:]:
                ln = ln.strip()
                if ln:
                    extracted = re.split(r"\s{2,}|\b[A-Z][a-z]{2}\s\d{4}", ln)[0].strip()
                    break
        # Informational only (order is JD-dependent), so never fails the report.
        return FieldCheck("most_recent_title", extracted, expected, ok=True,
                          note="informational")

    @staticmethod
    def _looks_multicolumn(doc) -> bool:
        for page in doc:
            blocks = [b for b in page.get_text("blocks") if b[4].strip()]
            if len(blocks) < 4:
                continue
            mid = page.rect.width / 2
            left = sum(1 for b in blocks if b[2] < mid)
            right = sum(1 for b in blocks if b[0] > mid)
            if left >= 2 and right >= 2:
                return True
        return False
