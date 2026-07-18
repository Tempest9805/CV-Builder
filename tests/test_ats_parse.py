"""ATS parse simulation: the fields an ATS auto-fills from the CV are correct."""

from __future__ import annotations

from cvbuilder.application.resume_view import build_full_view
from cvbuilder.infrastructure.ats.parse_check import AtsParseSimulator
from cvbuilder.infrastructure.export.text_exporters import to_plain_text


def _report(master, settings):
    text = to_plain_text(build_full_view(master, "en", settings.generation))
    return AtsParseSimulator().check_text(text, master)


def test_contact_fields_extract_correctly(master, settings):
    report = _report(master, settings)
    by_field = {fc.field: fc for fc in report.fields}
    assert by_field["name"].ok
    assert by_field["email"].ok
    assert by_field["phone"].ok
    assert by_field["linkedin"].ok


def test_report_passes_and_finds_sections(master, settings):
    report = _report(master, settings)
    assert report.passed
    for heading in ("EXPERIENCE", "EDUCATION", "SKILLS"):
        assert heading in report.sections_found


def test_most_recent_title_reads_from_experience_heading(master, settings):
    report = _report(master, settings)
    title = next(fc for fc in report.fields if fc.field == "most_recent_title")
    # Should read the first experience role, not stray summary text.
    assert title.extracted and "structured data" not in title.extracted.lower()


def test_unparseable_text_fails(master):
    report = AtsParseSimulator().check_text("", master)
    assert not report.passed
