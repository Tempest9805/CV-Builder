"""Exporters and LaTeX escaping."""

from __future__ import annotations

import json

from cvbuilder.application.resume_view import build_full_view
from cvbuilder.infrastructure.export.text_exporters import to_json, to_markdown, to_plain_text
from cvbuilder.infrastructure.latex.renderer import latex_escape


def _view(master, settings):
    return build_full_view(master, "en", settings.generation)


def test_latex_escape_specials_and_unicode():
    assert latex_escape("R&D 50%") == r"R\&D 50\%"
    assert latex_escape("a • b") == r"a \textbullet{} b"
    assert latex_escape("2020–2021") == "2020--2021"


def test_markdown_contains_core_content(master, settings):
    md = to_markdown(_view(master, settings))
    assert "# Alex Mora Castillo" in md
    assert "## Experience" in md
    assert "Python" in md


def test_plaintext_is_markup_free(master, settings):
    txt = to_plain_text(_view(master, settings))
    assert "SUMMARY" in txt
    assert "#" not in txt and "**" not in txt


def test_json_export_keeps_source_ids(master, settings):
    data = json.loads(to_json(_view(master, settings)))
    first_bullet = data["experiences"][0]["bullets"][0]
    assert first_bullet["source_id"].startswith("exp-")
