"""Markdown, plain-text (ATS), and JSON exporters for a ResumeView."""

from __future__ import annotations

import json
from dataclasses import asdict

from cvbuilder.application.resume_view import ResumeView


def to_markdown(view: ResumeView) -> str:
    lines: list[str] = [f"# {view.name}"]
    if view.title:
        lines.append(f"_{view.title}_")
    lines.append(view.contact_line)
    lines.append("")
    if view.summary:
        lines += ["## Summary", view.summary, ""]
    if view.skill_groups:
        lines.append("## Skills")
        for cat, items in view.skill_groups:
            lines.append(f"**{cat}:** {items}")
        lines.append("")
    if view.experiences:
        lines.append("## Experience")
        for exp in view.experiences:
            sub = exp.company + (f" — {exp.location}" if exp.location else "")
            lines.append(f"### {exp.role} ({exp.dates})")
            lines.append(f"_{sub}_")
            for b in exp.bullets:
                lines.append(f"- {b.text}")
            lines.append("")
    if view.education:
        lines.append("## Education")
        for edu in view.education:
            suffix = " (In progress)" if edu.status == "in_progress" else ""
            lines.append(f"**{edu.institution}** ({edu.dates})")
            lines.append(f"{edu.degree}{suffix}")
        lines.append("")
    if view.certifications:
        lines.append("## Certifications")
        for c in view.certifications:
            meta = " — ".join(x for x in [c.name, c.issuer] if x)
            extra = f" ({c.status.replace('_', ' ')})" if c.status != "obtained" else ""
            date = f" · {c.date}" if c.date else ""
            lines.append(f"- {meta}{date}{extra}")
        lines.append("")
    if view.languages:
        lines += ["## Languages", view.languages, ""]
    return "\n".join(lines).rstrip() + "\n"


def to_plain_text(view: ResumeView) -> str:
    """ATS-friendly plain text: no markup, one concept per line."""
    lines: list[str] = [view.name]
    if view.title:
        lines.append(view.title)
    lines.append(view.contact_line)
    lines.append("")
    if view.summary:
        lines += ["SUMMARY", view.summary, ""]
    if view.skill_groups:
        lines.append("SKILLS")
        for cat, items in view.skill_groups:
            lines.append(f"{cat}: {items}")
        lines.append("")
    if view.experiences:
        lines.append("EXPERIENCE")
        for exp in view.experiences:
            sub = exp.company + (f", {exp.location}" if exp.location else "")
            lines.append(f"{exp.role} | {exp.dates}")
            lines.append(sub)
            for b in exp.bullets:
                lines.append(f"- {b.text}")
            lines.append("")
    if view.education:
        lines.append("EDUCATION")
        for edu in view.education:
            suffix = " (In progress)" if edu.status == "in_progress" else ""
            lines.append(f"{edu.institution} | {edu.dates}")
            lines.append(f"{edu.degree}{suffix}")
        lines.append("")
    if view.certifications:
        lines.append("CERTIFICATIONS")
        for c in view.certifications:
            meta = ", ".join(x for x in [c.name, c.issuer] if x)
            extra = f" ({c.status.replace('_', ' ')})" if c.status != "obtained" else ""
            date = f" {c.date}" if c.date else ""
            lines.append(f"- {meta}{date}{extra}")
        lines.append("")
    if view.languages:
        lines += ["LANGUAGES", view.languages.replace(" · ", ", "), ""]
    return "\n".join(lines).rstrip() + "\n"


def to_json(view: ResumeView) -> str:
    """Structured JSON export (includes bullet source_ids for traceability)."""
    return json.dumps(asdict(view), indent=2, ensure_ascii=False)
