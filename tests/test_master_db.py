"""Master Career DB: schema validation, relationships, bilingual coercion."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cvbuilder.domain.entities import Localized, MasterResume, Profile


def test_master_loads_and_relationships_resolve(master: MasterResume):
    assert master.profile.name == "Alex Mora Castillo"
    assert len(master.experiences) == 3
    assert master.relationship_errors() == []


def test_localized_accepts_bare_string():
    p = Profile(name="X", title="Dev", email="x@y.z", summary="hi")
    assert p.title.get("en") == "Dev"
    # Spanish falls back to English when absent.
    assert p.summary.get("es") == "hi"


def test_localized_prefers_spanish_when_present():
    loc = Localized(en="Hello", es="Hola")
    assert loc.get("es") == "Hola"
    assert loc.get("en") == "Hello"


def test_duplicate_experience_ids_rejected():
    with pytest.raises(ValidationError):
        MasterResume.model_validate(
            {
                "profile": {"name": "X", "title": "d", "email": "e@e.e", "summary": "s"},
                "experiences": [
                    {"id": "dup", "company": "A", "role": "R", "start_date": "2020-01", "end_date": "2020-02"},
                    {"id": "dup", "company": "B", "role": "R", "start_date": "2020-01", "end_date": "2020-02"},
                ],
            }
        )


def test_dangling_relationship_detected():
    master = MasterResume.model_validate(
        {
            "profile": {"name": "X", "title": "d", "email": "e@e.e", "summary": "s"},
            "experiences": [
                {"id": "e1", "company": "A", "role": "R", "start_date": "2020-01",
                 "end_date": "2020-02", "related_projects": ["ghost"]},
            ],
        }
    )
    errors = master.relationship_errors()
    assert any("ghost" in e for e in errors)
