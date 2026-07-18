"""Master Career Database entities.

These Pydantic models are the single source of truth for a career. They are
relationship-aware: experiences, projects, skills, and certifications link to
one another by stable ``id`` so a generated resume can always be traced back to
real, authored content (the honesty invariant).

Bilingual-ready: any human-readable field is a :class:`Localized` value with an
English primary and optional Spanish variant. Bare strings in YAML are accepted
and treated as English.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator


class Localized(BaseModel):
    """A piece of text with an English primary and optional Spanish variant."""

    en: str
    es: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _accept_bare_string(cls, value: object) -> object:
        # Allow YAML authors to write a plain string instead of {en: ...}.
        if isinstance(value, str):
            return {"en": value}
        return value

    def get(self, language: str = "en") -> str:
        """Return the requested language, falling back to English."""
        if language == "es" and self.es:
            return self.es
        return self.en


class Bullet(BaseModel):
    """A single achievement/responsibility line, tagged for matching.

    ``text`` is real, authored content — never fabricated. ``skills``,
    ``technologies`` and ``keywords`` power deterministic JD matching, and
    ``metric`` records a verifiable, already-true number (never invented).
    """

    id: str
    text: Localized
    skills: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    metric: str | None = None

    def all_tags(self) -> set[str]:
        """Lowercased union of every tag used for keyword matching."""
        tags = {*self.skills, *self.technologies, *self.keywords}
        return {t.lower() for t in tags}


class Experience(BaseModel):
    id: str
    company: str
    role: Localized
    industry: str | None = None
    start_date: str  # "YYYY-MM"
    end_date: str  # "YYYY-MM" or "Present"
    location: str | None = None
    bullets: list[Bullet] = Field(default_factory=list)
    related_projects: list[str] = Field(default_factory=list)
    job_families: list[str] = Field(default_factory=list)

    def all_tags(self) -> set[str]:
        tags: set[str] = {f.lower() for f in self.job_families}
        for bullet in self.bullets:
            tags |= bullet.all_tags()
        return tags


class Project(BaseModel):
    id: str
    name: str
    summary: Localized | None = None
    technologies: list[str] = Field(default_factory=list)
    related_certifications: list[str] = Field(default_factory=list)
    bullets: list[Bullet] = Field(default_factory=list)

    def all_tags(self) -> set[str]:
        tags = {t.lower() for t in self.technologies}
        for bullet in self.bullets:
            tags |= bullet.all_tags()
        return tags


class Skill(BaseModel):
    id: str
    name: str
    category: str | None = None
    aliases: list[str] = Field(default_factory=list)
    proficiency: str | None = None

    def surface_forms(self) -> set[str]:
        """Every string that should match this skill in a JD, lowercased."""
        return {self.name.lower(), *(a.lower() for a in self.aliases)}


class Certification(BaseModel):
    id: str
    name: str
    issuer: str | None = None
    date: str | None = None
    # obtained | in_progress | in_preparation
    status: str = "obtained"


class Award(BaseModel):
    id: str
    name: str
    issuer: str | None = None
    date: str | None = None


class Education(BaseModel):
    id: str
    degree: Localized
    institution: str
    start_date: str | None = None
    end_date: str | None = None
    location: str | None = None
    status: str = "completed"  # completed | in_progress


class LanguageSkill(BaseModel):
    name: str
    proficiency: str  # e.g. "Native", "Advanced"


class Profile(BaseModel):
    name: str
    title: Localized
    location: str | None = None
    email: str
    phone: str | None = None
    links: dict[str, str] = Field(default_factory=dict)
    summary: Localized
    # Optional per-job-family variants (keys match taxonomy/job_families.yaml).
    # Every variant is human-authored and true — the generator only SELECTS the
    # variant matching the posting's detected family; it never writes prose.
    title_variants: dict[str, Localized] = Field(default_factory=dict)
    summary_variants: dict[str, Localized] = Field(default_factory=dict)

    def title_for(self, family: str | None, language: str = "en") -> str:
        variant = self.title_variants.get(family) if family else None
        return (variant or self.title).get(language)

    def summary_for(self, family: str | None, language: str = "en") -> str:
        variant = self.summary_variants.get(family) if family else None
        return (variant or self.summary).get(language)


class MasterResume(BaseModel):
    """Aggregate root binding every entity together."""

    profile: Profile
    experiences: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    awards: list[Award] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    languages: list[LanguageSkill] = Field(default_factory=list)

    # ---- lookup helpers -------------------------------------------------
    def project_ids(self) -> set[str]:
        return {p.id for p in self.projects}

    def certification_ids(self) -> set[str]:
        return {c.id for c in self.certifications}

    def project_by_id(self, pid: str) -> Project | None:
        return next((p for p in self.projects if p.id == pid), None)

    # ---- integrity ------------------------------------------------------
    @field_validator("experiences", "projects", "skills", "certifications")
    @classmethod
    def _no_duplicate_ids(cls, items: list) -> list:
        ids = [getattr(i, "id") for i in items]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate ids: {sorted(dupes)}")
        return items

    def relationship_errors(self) -> list[str]:
        """Return human-readable dangling-reference errors (empty = valid)."""
        errors: list[str] = []
        projects = self.project_ids()
        certs = self.certification_ids()
        for exp in self.experiences:
            for pid in exp.related_projects:
                if pid not in projects:
                    errors.append(
                        f"experience '{exp.id}' references unknown project '{pid}'"
                    )
        for proj in self.projects:
            for cid in proj.related_certifications:
                if cid not in certs:
                    errors.append(
                        f"project '{proj.id}' references unknown certification '{cid}'"
                    )
        return errors
