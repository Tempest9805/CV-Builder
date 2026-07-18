"""Use case: analyze a Job Description against the Master Career Database."""

from __future__ import annotations

from cvbuilder.domain.analysis import JobAnalysis, MatchResult
from cvbuilder.domain.entities import MasterResume
from cvbuilder.infrastructure.keywords.engine import KeywordEngine


def analyze_job(
    jd_text: str, master: MasterResume, engine: KeywordEngine
) -> tuple[JobAnalysis, MatchResult]:
    """Return the extracted JD analysis and its match against the master DB."""
    analysis = engine.extract(jd_text)
    analysis.family = engine.detect_family(analysis, jd_text)
    match = engine.match(analysis, master)
    return analysis, match
