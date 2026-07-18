"""init-profile: scaffold another person's Master DB from their resume PDFs."""

from __future__ import annotations

import fitz
import pytest
import yaml

from cvbuilder.application.init_profile import ScaffoldError, scaffold_profile
from tests.conftest import FIXTURE_MASTER


@pytest.fixture()
def other_person_pdf(tmp_path):
    """A synthetic resume PDF for a different person."""
    source = tmp_path / "sources"
    source.mkdir()
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "MARIA PEREZ SOLANO", fontsize=16)
    page.insert_text((72, 100), "Panama City • maria.perez@example.com • +507 6000 1234")
    page.insert_text((72, 120), "linkedin.com/in/mariaperez • mariaperez.dev")
    page.insert_text((72, 160), "EXPERIENCE")
    page.insert_text((72, 180), "Backend Developer at Globant, 2021 - Present")
    doc.save(source / "maria_cv.pdf")
    doc.close()
    return source


def test_scaffold_extracts_contact_and_writes_skeleton(other_person_pdf, tmp_path):
    target = tmp_path / "master"
    result = scaffold_profile(
        other_person_pdf, target,
        taxonomy_source=FIXTURE_MASTER / "taxonomy" / "skills_ontology.yaml",
    )
    profile = yaml.safe_load((target / "profile.yaml").read_text(encoding="utf-8"))
    assert profile["name"] == "MARIA PEREZ SOLANO"
    assert profile["email"] == "maria.perez@example.com"
    assert "linkedin.com/in/mariaperez" in profile["links"]["LinkedIn"]
    # Full skeleton + reference dump + generic ontology copied.
    for name in ("experiences.yaml", "skills.yaml", "education.yaml",
                 "EXTRACTED_SOURCES.md", "taxonomy/skills_ontology.yaml"):
        assert (target / name).exists(), name
    assert "Backend Developer at Globant" in (
        (target / "EXTRACTED_SOURCES.md").read_text(encoding="utf-8"))
    assert result.name_guess == "MARIA PEREZ SOLANO"


def test_scaffold_refuses_to_overwrite_without_force(other_person_pdf, tmp_path):
    target = tmp_path / "master"
    scaffold_profile(other_person_pdf, target)
    with pytest.raises(ScaffoldError):
        scaffold_profile(other_person_pdf, target)
    # With force it proceeds.
    result = scaffold_profile(other_person_pdf, target, force=True)
    assert result.files_written


def test_scaffold_without_pdfs_still_writes_skeleton(tmp_path):
    target = tmp_path / "master"
    result = scaffold_profile(tmp_path / "empty", target)
    assert (target / "profile.yaml").exists()
    assert result.sources == []
    profile = yaml.safe_load((target / "profile.yaml").read_text(encoding="utf-8"))
    assert profile["name"].startswith("TODO")
