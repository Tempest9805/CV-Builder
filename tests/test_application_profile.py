"""Application autofill profile: merges master DB with config answers."""

from __future__ import annotations

from cvbuilder.application.application_profile import (
    build_application_profile,
    load_answers,
)


def _profile(master, settings):
    from tests.conftest import FIXTURE_ANSWERS

    return build_application_profile(master, load_answers(FIXTURE_ANSWERS), "en")


def test_identity_from_master(master, settings):
    prof = _profile(master, settings)
    assert prof.full_name == "Alex Mora Castillo"
    assert prof.first_name == "Alex"
    assert prof.last_name == "Mora Castillo"
    assert prof.email == master.profile.email
    assert prof.phone == master.profile.phone


def test_preferences_from_config(master, settings):
    prof = _profile(master, settings)
    assert prof.preferences.get("remote_only") is True
    assert prof.preferences.get("salary_expectation_crc") == 600000
    assert "Costa Rica" in prof.work_authorization.get("authorized_countries", [])


def test_career_fields_present(master, settings):
    prof = _profile(master, settings)
    assert prof.years_experience and prof.years_experience > 0
    assert prof.skills and prof.languages
    assert prof.city == "San José"


def test_missing_config_yields_master_only_profile(master):
    prof = build_application_profile(master, {}, "en")
    assert prof.full_name == "Alex Mora Castillo"
    assert prof.preferences == {}


def test_years_experience_excludes_gaps(master, settings):
    # One job ends 2021-06, the next starts 2022-07: the 13-month gap must NOT count.
    prof = _profile(master, settings)
    assert prof.years_experience is not None
    # Summed intervals ≈ 4.3y; calendar span would be ≈ 5.9y (dishonest).
    assert prof.years_experience < 5.0


def test_highest_education_is_completed_degree(master, settings):
    prof = _profile(master, settings)
    # Must be the completed Bachelor's, not the in-progress Técnico.
    assert "Business Informatics" in prof.highest_education


def test_load_answers_falls_back_to_example(tmp_path):
    example = tmp_path / "application_answers.example.yaml"
    example.write_text("personal:\n  city: Demo City\n", encoding="utf-8")
    answers = load_answers(tmp_path / "application_answers.yaml")
    assert answers["personal"]["city"] == "Demo City"
