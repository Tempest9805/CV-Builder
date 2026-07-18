"""Shared pytest fixtures.

Tests run against a FROZEN copy of the Master DB (tests/fixtures/master_resume)
so editing your real career data never breaks the suite — the tool must work
for any person's data, and the live master_resume/ belongs to its owner.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cvbuilder.config import get_settings
from cvbuilder.infrastructure.keywords.engine import KeywordEngine
from cvbuilder.infrastructure.repository import YamlMasterRepository

FIXTURE_MASTER = Path(__file__).parent / "fixtures" / "master_resume"
FIXTURE_ANSWERS = Path(__file__).parent / "fixtures" / "application_answers.yaml"


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session")
def paths(settings):
    return settings.resolved_paths()


@pytest.fixture(scope="session")
def master():
    return YamlMasterRepository(FIXTURE_MASTER).load()


@pytest.fixture(scope="session")
def engine() -> KeywordEngine:
    return KeywordEngine(FIXTURE_MASTER / "taxonomy" / "skills_ontology.yaml")


@pytest.fixture(scope="session")
def answers() -> dict:
    from cvbuilder.application.application_profile import load_answers

    return load_answers(FIXTURE_ANSWERS)


@pytest.fixture(scope="session")
def sample_jd(paths) -> str:
    return (paths.jobs / "sample.txt").read_text(encoding="utf-8")
