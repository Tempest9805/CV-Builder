"""LaTeX compilation + ATS parsing of the produced PDF.

Skipped gracefully when no LaTeX engine is available so the suite stays green
on machines without MiKTeX.
"""

from __future__ import annotations

import fitz  # PyMuPDF
import pytest

from cvbuilder.application.resume_view import build_full_view
from cvbuilder.infrastructure.latex.compiler import MiktexLatexCompiler
from cvbuilder.infrastructure.latex.renderer import HarvardRenderer


@pytest.fixture(scope="module")
def compiled_pdf(master, settings, paths, tmp_path_factory):
    compiler = MiktexLatexCompiler(settings.latex)
    if not compiler.available():
        pytest.skip("No LaTeX engine available")
    view = build_full_view(master, "en", settings.generation)
    tex = HarvardRenderer(paths.templates).render(view)
    out = tmp_path_factory.mktemp("latex")
    tex_path = out / "resume.tex"
    tex_path.write_text(tex, encoding="utf-8")
    return compiler.compile(tex_path, out)


def test_pdf_is_produced(compiled_pdf):
    assert compiled_pdf.exists()
    assert compiled_pdf.stat().st_size > 1000


def test_pdf_text_is_machine_readable(compiled_pdf):
    with fitz.open(compiled_pdf) as doc:
        text = "\n".join(page.get_text("text") for page in doc)
    # ATS parseability: real content must be extractable as selectable text.
    assert "Alex Mora Castillo" in text
    assert "SQL" in text and "Python" in text
    assert "EXPERIENCE" in text.upper()


def test_pdf_has_no_embedded_images(compiled_pdf):
    # ATS-safe: no images/logos that a parser could choke on.
    with fitz.open(compiled_pdf) as doc:
        total_images = sum(len(page.get_images(full=True)) for page in doc)
    assert total_images == 0


def test_pdf_contact_links_are_clickable(compiled_pdf):
    with fitz.open(compiled_pdf) as doc:
        uris = {link.get("uri", "") for page in doc for link in page.get_links()}
    assert any(u.startswith("mailto:") for u in uris), uris
    assert any("linkedin.com" in u for u in uris), uris
    assert any("alexmora-dev.example.com" in u for u in uris), uris
