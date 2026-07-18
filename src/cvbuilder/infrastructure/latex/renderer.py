"""Render a :class:`ResumeView` into LaTeX source via Jinja2.

Jinja2 is configured with LaTeX-safe delimiters so template control syntax does
not collide with LaTeX's own braces:

* ``((* ... *))`` — statements (for/if)
* ``((( ... )))`` — expressions (variables)
* ``((# ... #))`` — comments

All text values pass through :func:`latex_escape` to neutralize special chars.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from cvbuilder.application.resume_view import ResumeView

_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

# Typographic Unicode -> LaTeX equivalents, so output compiles under pdflatex
# (whose utf8 inputenc does not define these) as well as xelatex.
_UNICODE = {
    "•": r"\textbullet{}",
    "·": r"\textperiodcentered{}",
    "–": "--",
    "—": "---",
    "‑": "-",
    "“": "``",
    "”": "''",
    "‘": "`",
    "’": "'",
    "…": r"\ldots{}",
    "→": r"$\rightarrow$",
    "™": r"\texttrademark{}",
    "©": r"\textcopyright{}",
    " ": "~",
}


def latex_escape(value: object) -> str:
    """Escape LaTeX special characters and normalize typographic Unicode."""
    if value is None:
        return ""
    text = str(value)
    out: list[str] = []
    for ch in text:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ch in _UNICODE:
            out.append(_UNICODE[ch])
        else:
            out.append(ch)
    return "".join(out)


def full_url(value: str) -> str:
    """Bare domain -> absolute https URL (for \\href targets)."""
    value = (value or "").strip()
    if not value or value.startswith(("http://", "https://", "mailto:")):
        return value
    return f"https://{value}"


class HarvardRenderer:
    """Renders the reusable Harvard LaTeX template from a ResumeView."""

    def __init__(self, templates_dir: Path, template_name: str = "harvard/resume.tex.j2") -> None:
        self._template_name = template_name
        self._env = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            block_start_string="((*",
            block_end_string="*))",
            variable_start_string="(((",
            variable_end_string=")))",
            comment_start_string="((#",
            comment_end_string="#))",
            trim_blocks=True,
            lstrip_blocks=True,
            autoescape=False,
            undefined=StrictUndefined,
        )
        self._env.filters["latex"] = latex_escape
        self._env.filters["full_url"] = full_url

    def render(self, view: ResumeView) -> str:
        template = self._env.get_template(self._template_name)
        return template.render(view=view)
