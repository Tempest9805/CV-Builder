"""Presentation view model for a rendered resume.

A :class:`ResumeView` is the fully-resolved, language-specific,
selection-applied data that goes onto a single page. Both the "full" render
(P3) and the JD-targeted render (P5) produce a ``ResumeView``; renderers and
exporters consume only this, never the raw Master DB.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cvbuilder.application.formatting import format_range
from cvbuilder.config import GenerationSettings
from cvbuilder.domain.analysis import MatchResult
from cvbuilder.domain.entities import Experience, MasterResume


@dataclass
class ViewBullet:
    text: str
    source_id: str  # traceability: which Master DB bullet this came from


@dataclass
class ViewExperience:
    role: str
    company: str
    location: str
    dates: str
    bullets: list[ViewBullet]


@dataclass
class ViewEducation:
    degree: str
    institution: str
    dates: str
    status: str


@dataclass
class ViewCertification:
    name: str
    issuer: str
    date: str
    status: str


@dataclass
class ResumeView:
    name: str
    title: str
    contact_line: str
    links: dict[str, str]
    summary: str
    skill_groups: list[tuple[str, str]]  # (category, "A · B · C")
    experiences: list[ViewExperience]
    education: list[ViewEducation]
    certifications: list[ViewCertification]
    languages: str
    language: str = "en"
    warnings: list[str] = field(default_factory=list)
    # Structured contact parts so the LaTeX template can hyperlink them
    # (contact_line stays as the plain-text form for ATS/text exports).
    location: str = ""
    email: str = ""
    phone: str = ""

    def source_ids(self) -> set[str]:
        """Every Master DB bullet id that appears in this view (honesty check)."""
        return {b.source_id for exp in self.experiences for b in exp.bullets}


def _contact_line(master: MasterResume) -> str:
    p = master.profile
    parts = [p.location, p.email, p.phone, *p.links.values()]
    return "  •  ".join(part for part in parts if part)


def _skill_groups(
    master: MasterResume, priority: set[str] | None = None
) -> list[tuple[str, str]]:
    """Group skills by category, surfacing what the posting cares about.

    With ``priority`` (matched JD keywords): matched skills come first within
    each group AND groups with more matches rise to the top — order is the
    only thing that changes; nothing is added or removed."""
    priority = priority or set()
    grouped: dict[str, list[tuple[str, bool]]] = {}
    for skill in master.skills:
        matched = bool(priority & skill.surface_forms())
        grouped.setdefault(skill.category or "Skills", []).append((skill.name, matched))
    categories = list(grouped)
    if priority:
        categories.sort(key=lambda c: -sum(1 for _, m in grouped[c] if m))
    out: list[tuple[str, str]] = []
    for cat in categories:
        names = grouped[cat]
        if priority:
            names = sorted(names, key=lambda n: (not n[1],))  # matched first, stable
        out.append((cat, " · ".join(n for n, _ in names)))
    return out


def _select_bullets(exp: Experience, relevance: set[str], limit: int, language: str) -> list[ViewBullet]:
    """Pick the most relevant real bullets, most relevant FIRST.

    Within a job, bullet order is emphasis, not chronology: the recruiter's
    6-second scan reads the first bullet, so the one matching the posting
    leads. Ties keep authoring order (stable)."""
    scored = [
        (idx, len(relevance & b.all_tags()), b)
        for idx, b in enumerate(exp.bullets)
    ]
    chosen = sorted(scored, key=lambda t: (-t[1], t[0]))[: max(1, limit)]
    return [ViewBullet(text=b.text.get(language), source_id=b.id) for _, _, b in chosen]


def build_full_view(
    master: MasterResume,
    language: str,
    generation: GenerationSettings,
) -> ResumeView:
    """Build a view containing all content (capped for a single page)."""
    experiences: list[ViewExperience] = []
    for exp in master.experiences[: generation.max_experiences]:
        bullets = [
            ViewBullet(text=b.text.get(language), source_id=b.id)
            for b in exp.bullets[: generation.max_bullets_per_experience]
        ]
        experiences.append(
            ViewExperience(
                role=exp.role.get(language),
                company=exp.company,
                location=exp.location or "",
                dates=format_range(exp.start_date, exp.end_date),
                bullets=bullets,
            )
        )

    education = [
        ViewEducation(
            degree=e.degree.get(language),
            institution=e.institution,
            dates=format_range(e.start_date, e.end_date),
            status=e.status,
        )
        for e in master.education
    ]
    certifications = [
        ViewCertification(
            name=c.name,
            issuer=c.issuer or "",
            date=c.date or "",
            status=c.status,
        )
        for c in master.certifications
    ]
    languages = " · ".join(f"{l.name} ({l.proficiency})" for l in master.languages)

    return ResumeView(
        name=master.profile.name,
        title=master.profile.title.get(language),
        contact_line=_contact_line(master),
        links=master.profile.links,
        summary=master.profile.summary.get(language),
        skill_groups=_skill_groups(master),
        experiences=experiences,
        education=education,
        certifications=certifications,
        languages=languages,
        language=language,
        location=master.profile.location or "",
        email=master.profile.email,
        phone=master.profile.phone or "",
    )


def build_targeted_view(
    master: MasterResume,
    match: MatchResult,
    language: str,
    generation: GenerationSettings,
    family: str | None = None,
    relevance_terms: set[str] | None = None,
) -> ResumeView:
    """Build a JD-targeted view: reorder experiences by relevance, keep the most
    relevant real bullets, surface matched skills first, and use the human-
    authored title/summary variant for the posting's job family. This only
    selects and reorders authored content — it never invents anything.

    ``relevance_terms`` is the alias-expanded form set of the matched keywords
    (KeywordEngine.surface_relevance); falls back to bare canonical names."""
    relevance = relevance_terms or {k.lower() for k in match.matched_keywords}
    by_id = {e.id: e for e in master.experiences}

    ranked_ids = [item.id for item in match.ranked_experiences if item.id in by_id]
    for e in master.experiences:  # append any not ranked, preserving DB order
        if e.id not in ranked_ids:
            ranked_ids.append(e.id)

    experiences: list[ViewExperience] = []
    for exp_id in ranked_ids[: generation.max_experiences]:
        exp = by_id[exp_id]
        bullets = _select_bullets(
            exp, relevance, generation.max_bullets_per_experience, language
        )
        experiences.append(
            ViewExperience(
                role=exp.role.get(language),
                company=exp.company,
                location=exp.location or "",
                dates=format_range(exp.start_date, exp.end_date),
                bullets=bullets,
            )
        )

    education = [
        ViewEducation(
            degree=e.degree.get(language), institution=e.institution,
            dates=format_range(e.start_date, e.end_date), status=e.status,
        )
        for e in master.education
    ]
    certifications = [
        ViewCertification(name=c.name, issuer=c.issuer or "", date=c.date or "",
                          status=c.status)
        for c in master.certifications
    ]
    languages = " · ".join(f"{l.name} ({l.proficiency})" for l in master.languages)

    return ResumeView(
        name=master.profile.name,
        title=master.profile.title_for(family, language),
        contact_line=_contact_line(master),
        links=master.profile.links,
        summary=master.profile.summary_for(family, language),
        skill_groups=_skill_groups(master, priority=relevance),
        experiences=experiences,
        education=education,
        certifications=certifications,
        languages=languages,
        language=language,
        location=master.profile.location or "",
        email=master.profile.email,
        phone=master.profile.phone or "",
    )
