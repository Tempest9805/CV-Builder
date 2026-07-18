"""Build a structured application profile for autofill.

Merges the Master Career Database (contact, links, skills, education,
experience — the single source of truth) with supplementary answers from
``config/application_answers.yaml`` (work authorization, salary, preferences,
repetitive questions). The autofill engine consumes this — never the raw DB.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from cvbuilder.application.formatting import format_month
from cvbuilder.domain.entities import MasterResume


class ApplicationProfile(BaseModel):
    # Identity / contact (from master)
    full_name: str
    first_name: str
    last_name: str
    email: str
    phone: str | None = None
    city: str | None = None
    country: str | None = None
    links: dict[str, str] = Field(default_factory=dict)

    # Career (from master)
    current_title: str | None = None
    years_experience: float | None = None
    highest_education: str | None = None
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)

    # Preferences / answers (from config)
    work_authorization: dict[str, Any] = Field(default_factory=dict)
    preferences: dict[str, Any] = Field(default_factory=dict)
    common_answers: dict[str, str] = Field(default_factory=dict)


def _split_name(full: str) -> tuple[str, str]:
    parts = full.split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _month_index(value: str) -> int | None:
    """'YYYY-MM' -> absolute month number; 'Present' -> current month."""
    if value.lower() in {"present", "current"}:
        today = date.today()
        return today.year * 12 + (today.month - 1)
    try:
        year, month = (int(x) for x in value.split("-")[:2])
        return year * 12 + (month - 1)
    except ValueError:
        return None


def _years_experience(master: MasterResume) -> float | None:
    """Actual employed time: sum of merged experience intervals.

    Calendar span (earliest start -> today) would count employment gaps and
    overstate experience — this project never overstates.
    """
    intervals: list[tuple[int, int]] = []
    for exp in master.experiences:
        start = _month_index(exp.start_date) if exp.start_date else None
        end = _month_index(exp.end_date) if exp.end_date else None
        if start is None or end is None or end < start:
            continue
        intervals.append((start, end))
    if not intervals:
        return None
    intervals.sort()
    merged = [intervals[0]]
    for start, end in intervals[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    months = sum(end - start + 1 for start, end in merged)
    return round(months / 12, 1)


def load_answers(config_path: Path) -> dict[str, Any]:
    """Load supplementary answers; fall back to the .example template.

    The personal file is gitignored, so a fresh clone still works using the
    committed example until the user writes their own copy.
    """
    if not config_path.exists():
        example = config_path.with_name(
            f"{config_path.stem}.example{config_path.suffix}"
        )
        if example.exists():
            config_path = example
        else:
            return {}
    return yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}


def build_application_profile(
    master: MasterResume,
    answers: dict[str, Any],
    language: str = "en",
) -> ApplicationProfile:
    first, last = _split_name(master.profile.name)
    personal = answers.get("personal", {})
    # Highest education = the highest COMPLETED degree; an in-progress program
    # must not be auto-filled as the education level.
    completed = [e for e in master.education if e.status == "completed"]
    highest_edu = completed[0] if completed else (master.education[0] if master.education else None)
    highest = highest_edu.degree.get(language) if highest_edu else None

    return ApplicationProfile(
        full_name=master.profile.name,
        first_name=first,
        last_name=last,
        email=master.profile.email,
        phone=master.profile.phone,
        city=personal.get("city"),
        country=master.profile.location,
        links={**master.profile.links, **({"GitHub": answers.get("links", {}).get("github")}
                                          if answers.get("links", {}).get("github") else {})},
        current_title=master.profile.title.get(language),
        years_experience=_years_experience(master),
        highest_education=highest,
        skills=[s.name for s in master.skills],
        languages=[f"{l.name} ({l.proficiency})" for l in master.languages],
        work_authorization=answers.get("work_authorization", {}),
        preferences=answers.get("preferences", {}),
        common_answers=answers.get("common_answers", {}),
    )
