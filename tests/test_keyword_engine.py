"""JD keyword extraction, required/preferred classification, and matching."""

from __future__ import annotations


def test_extract_finds_core_keywords(engine, sample_jd):
    analysis = engine.extract(sample_jd)
    assert analysis.seniority == "Junior"
    for kw in ["SQL", "Python", "ETL", "REST APIs", "Azure"]:
        assert kw in analysis.all_keywords


def test_preferred_vs_required_classification(engine, sample_jd):
    analysis = engine.extract(sample_jd)
    # Under "Nice to have": Tableau / Snowflake / Docker.
    assert "Snowflake" in analysis.preferred_keywords
    assert "Docker" in analysis.preferred_keywords
    # Under "Requirements": SQL / Python.
    assert "SQL" in analysis.required_keywords
    assert "Python" in analysis.required_keywords


def test_match_reports_hits_and_gaps(engine, sample_jd, master):
    analysis = engine.extract(sample_jd)
    match = engine.match(analysis, master)
    assert "SQL" in match.matched_keywords
    assert "Power BI" in match.matched_keywords
    # The candidate genuinely lacks these — must be reported as missing, not faked.
    assert "Snowflake" in match.missing_keywords
    assert "Apache Airflow" in match.missing_keywords
    assert 0 < match.match_percentage <= 100


def test_spanish_qa_jd_extraction(engine):
    jd = """Buscamos un QA Analyst para pruebas funcionales.
    Requisitos: experiencia en metodologías ágiles, gestión de defectos,
    criterios de aceptación e historias de usuario. Herramientas: Jira,
    Confluence, Xray for Jira, JMeter, herramientas similares a Postman,
    Git / GitHub. Apoyo a User Acceptance Testing (UAT)."""
    analysis = engine.extract(jd)
    for expected in ["QA", "Functional testing", "Agile", "Jira", "Confluence",
                     "Xray", "JMeter", "Postman", "Git", "UAT",
                     "Defect management", "Requirements analysis"]:
        assert expected in analysis.all_keywords, expected


def test_ranking_prefers_most_relevant_experience(engine, sample_jd, master):
    analysis = engine.extract(sample_jd)
    match = engine.match(analysis, master)
    top = match.ranked_experiences[0]
    assert top.score > 0
    assert top.score >= match.ranked_experiences[-1].score


def test_entry_level_beats_incidental_senior_mention(engine):
    jd = ("We are looking for an Entry-Level IT Support Specialist. "
          "You will escalate complex issues to senior engineers.")
    assert engine.extract(jd).seniority == "Junior"
