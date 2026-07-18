# ADR 0003 — YAML Master Career Database validated by Pydantic

**Status:** Accepted

## Context
The career needs a single, reusable source of truth that a human can edit and
that the system can validate and query. It must model relationships
(experience↔skills↔technologies, projects↔certifications) and support bilingual
content (EN primary, ES optional).

## Decision
Store the career as per-entity **YAML** files under `master_resume/`, loaded and
validated by **Pydantic v2** models (`domain/entities.py`). Human-readable text
fields are `Localized` (bare strings accepted as English). Cross-references are
validated at load time; dangling ids are a hard error.

## Consequences
- Human-editable and git-diffable; edits propagate to every future resume.
- Schema + relationship validation catch data errors early (`validate` command).
- Alternatives rejected: JSON-only (less readable), SQLite (overkill for MVP,
  harder diffs).
