"""End-to-end generation, honesty invariant, and package/manifest integrity."""

from __future__ import annotations

import json

import pytest

from cvbuilder.application.generate import GenerateResume, HonestyError
from cvbuilder.application.resume_view import ViewBullet, build_targeted_view
from cvbuilder.infrastructure.latex.renderer import HarvardRenderer


def _use_case(master, engine, settings, paths, tmp_path):
    return GenerateResume(
        master=master,
        engine=engine,
        renderer=HarvardRenderer(paths.templates),
        generation=settings.generation,
        output_root=tmp_path,
        compiler=None,  # exercised separately in test_latex
    )


def test_generation_writes_full_package(master, engine, settings, paths, sample_jd, tmp_path):
    result = _use_case(master, engine, settings, paths, tmp_path).run(
        sample_jd, company="Acme", job_source="sample.txt", compile_pdf=False
    )
    for kind in ["tex", "markdown", "text", "json", "docx", "analysis"]:
        assert result.files[kind].exists()
    assert (result.package_dir / "manifest.json").exists()


def test_every_bullet_traces_to_master(master, engine, settings, paths, sample_jd, tmp_path):
    result = _use_case(master, engine, settings, paths, tmp_path).run(
        sample_jd, compile_pdf=False
    )
    valid = {b.id for e in master.experiences for b in e.bullets}
    assert result.view.source_ids() <= valid


def test_manifest_records_match_and_sources(master, engine, settings, paths, sample_jd, tmp_path):
    result = _use_case(master, engine, settings, paths, tmp_path).run(
        sample_jd, compile_pdf=False
    )
    manifest = json.loads((result.package_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ats_match_percentage"] == result.match.match_percentage
    assert "Snowflake" in manifest["missing_keywords"]
    assert manifest["source_bullet_ids"]


def test_low_keyword_signal_warns(master, engine, settings, paths, tmp_path):
    sparse_jd = ("Buscamos una persona proactiva y responsable para unirse al "
                 "equipo, con muchas ganas de aprender y buena actitud. "
                 "Trabajo en equipo y compromiso son esenciales para la vacante.")
    result = _use_case(master, engine, settings, paths, tmp_path).run(
        sparse_jd, compile_pdf=False
    )
    assert any("keyword" in w.lower() for w in result.warnings)


def test_honesty_check_rejects_fabricated_bullet(master, engine, settings, paths, sample_jd, tmp_path):
    use_case = _use_case(master, engine, settings, paths, tmp_path)
    _, match = engine.extract(sample_jd), None
    view = build_targeted_view(master, engine.match(engine.extract(sample_jd), master),
                               "en", settings.generation)
    # Inject a fabricated source id — the invariant must catch it.
    view.experiences[0].bullets.append(ViewBullet(text="Invented achievement", source_id="ghost"))
    with pytest.raises(HonestyError):
        use_case._assert_honest(view)
