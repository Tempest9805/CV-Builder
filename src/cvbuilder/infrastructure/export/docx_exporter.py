"""DOCX exporter — a clean, ATS-safe Word version of a ResumeView.

Uses only paragraphs and runs (no tables, text boxes, or images) so applicant
tracking systems parse it reliably. Right-aligned dates use a right tab stop
rather than a table.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.shared import Pt, RGBColor

from cvbuilder.application.resume_view import ResumeView

_FONT = "Calibri"  # Word's default; matches the Carlito PDF output visually.


def _style(document: Document) -> None:
    normal = document.styles["Normal"]
    normal.font.name = _FONT
    normal.font.size = Pt(10.5)
    for section in document.sections:
        section.top_margin = section.bottom_margin = Pt(43)  # ~0.6in
        section.left_margin = section.right_margin = Pt(43)


def _heading(document: Document, text: str) -> None:
    p = document.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(text.upper())
    run.bold = True
    run.font.size = Pt(11.5)
    # thin bottom border to mirror the LaTeX \titlerule
    _bottom_border(p)


def _bottom_border(paragraph) -> None:
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "000000")
    borders.append(bottom)
    p_pr.append(borders)


def _row(document: Document, left: str, right: str, bold_left: bool = True):
    p = document.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    tab_stops = p.paragraph_format.tab_stops
    tab_stops.add_tab_stop(Pt(500), WD_TAB_ALIGNMENT.RIGHT)
    run = p.add_run(left)
    run.bold = bold_left
    if right:
        p.add_run("\t" + right)
    return p


def export_docx(view: ResumeView, out_path: Path) -> Path:
    document = Document()
    _style(document)

    # Header
    name_p = document.add_paragraph()
    name_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name_run = name_p.add_run(view.name)
    name_run.bold = True
    name_run.font.size = Pt(18)
    if view.title:
        tp = document.add_paragraph()
        tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        tp.add_run(view.title)
    cp = document.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    crun = cp.add_run(view.contact_line)
    crun.font.size = Pt(9)
    crun.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    if view.summary:
        _heading(document, "Summary")
        document.add_paragraph(view.summary)

    if view.skill_groups:
        _heading(document, "Skills")
        for cat, items in view.skill_groups:
            p = document.add_paragraph()
            p.paragraph_format.space_after = Pt(1)
            p.add_run(f"{cat}: ").bold = True
            p.add_run(items)

    if view.experiences:
        _heading(document, "Experience")
        for exp in view.experiences:
            _row(document, exp.role, exp.dates)
            sub = exp.company + (f" — {exp.location}" if exp.location else "")
            sp = document.add_paragraph()
            sp.paragraph_format.space_after = Pt(1)
            sp.add_run(sub).italic = True
            for b in exp.bullets:
                document.add_paragraph(b.text, style="List Bullet")

    if view.education:
        _heading(document, "Education")
        for edu in view.education:
            _row(document, edu.institution, edu.dates)
            suffix = " (In progress)" if edu.status == "in_progress" else ""
            document.add_paragraph(f"{edu.degree}{suffix}").runs[0].italic = True

    if view.certifications:
        _heading(document, "Certifications")
        for c in view.certifications:
            extra = f" ({c.status.replace('_', ' ')})" if c.status != "obtained" else ""
            label = " — ".join(x for x in [c.name, c.issuer] if x)
            _row(document, f"{label}{extra}", c.date, bold_left=False)

    if view.languages:
        _heading(document, "Languages")
        document.add_paragraph(view.languages)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(out_path))
    return out_path
