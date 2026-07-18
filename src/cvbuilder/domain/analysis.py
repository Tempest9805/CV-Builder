"""Value objects for Job Description analysis and resume planning."""

from __future__ import annotations

from pydantic import BaseModel, Field


class JobDescription(BaseModel):
    """Raw job posting plus lightly parsed metadata."""

    raw_text: str
    title: str | None = None
    company: str | None = None


class JobAnalysis(BaseModel):
    """Deterministic extraction from a Job Description."""

    title: str | None = None
    company: str | None = None
    seniority: str | None = None
    industry: str | None = None
    family: str | None = None  # detected job family (taxonomy/job_families.yaml)
    required_keywords: list[str] = Field(default_factory=list)
    preferred_keywords: list[str] = Field(default_factory=list)
    all_keywords: list[str] = Field(default_factory=list)
    soft_skills: list[str] = Field(default_factory=list)


class RankedItem(BaseModel):
    """An experience or project scored against the job."""

    id: str
    label: str
    score: float
    matched_keywords: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    """Comparison of a Job Description against the Master Career DB."""

    match_percentage: float
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    ranked_experiences: list[RankedItem] = Field(default_factory=list)
    ranked_projects: list[RankedItem] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
