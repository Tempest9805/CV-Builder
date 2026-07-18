"""Map application-form fields to profile values by their label/name signature.

Pure logic (no browser): given a field's textual "signature" (label + name +
id + placeholder + aria-label) we decide which logical field it is, and given a
profile we know what value to put there. This is what makes autofill work across
different pages — we match on meaning, not on hardcoded per-site selectors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from cvbuilder.application.application_profile import ApplicationProfile

# kind: "text" (fill), "yesno" (select/radio Yes|No), "file" (upload resume)


@dataclass(frozen=True)
class FieldSpec:
    logical: str
    kind: str
    patterns: tuple[str, ...]


# Order matters: more specific specs first so "first name" wins over "name".
SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("first_name", "text", ("first name", "given name", "first_name", "fname", "firstname")),
    FieldSpec("last_name", "text", ("last name", "family name", "surname", "last_name", "lname", "lastname")),
    FieldSpec("full_name", "text", ("full name", "your name", "legal name", "candidate name")),
    FieldSpec("email", "text", ("email", "e-mail")),
    FieldSpec("phone", "text", ("phone", "mobile", "telephone", "cell")),
    FieldSpec("linkedin", "text", ("linkedin",)),
    FieldSpec("github", "text", ("github",)),
    FieldSpec("portfolio", "text", ("portfolio", "website", "personal site", "personal website")),
    FieldSpec("location", "text", ("city", "location", "current location", "where are you")),
    FieldSpec("salary", "text", ("salary", "compensation", "expected pay", "rate expectation")),
    FieldSpec("notice", "text", ("notice period", "when can you start", "availability", "start date")),
    FieldSpec("resume", "file", ("resume", "cv", "curriculum")),
    FieldSpec("work_authorized", "yesno", ("authorized to work", "legally authorized", "work authorization", "right to work")),
    FieldSpec("sponsorship", "yesno", ("sponsorship", "require visa", "visa sponsorship", "need sponsorship")),
    FieldSpec("remote_ok", "yesno", ("comfortable working remotely", "work remotely", "remote work")),
)


def match_spec(signature: str, field_type: str) -> FieldSpec | None:
    """Return the best FieldSpec for a field, or None if nothing matches."""
    sig = signature.lower()
    if field_type == "file":
        # File inputs are almost always the resume — but never upload the
        # resume into a cover-letter (or other document) slot.
        if any(k in sig for k in ("cover letter", "cover_letter", "coverletter", "portfolio file")):
            return None
        return next((s for s in SPECS if s.logical == "resume"), None)
    for spec in SPECS:
        if spec.kind == "file":
            continue
        if any(p in sig for p in spec.patterns):
            return spec
    return None


def _first_link(profile: ApplicationProfile, needle: str) -> str:
    for value in profile.links.values():
        if needle in value.lower():
            return value
    return ""


def value_map(profile: ApplicationProfile) -> dict[str, str]:
    """Concrete string values for each logical field, derived from the profile."""
    prefs = profile.preferences
    auth = profile.work_authorization
    authorized = bool(auth.get("authorized_countries"))
    location = ", ".join(p for p in [profile.city, profile.country] if p)
    salary = prefs.get("salary_expectation_crc")
    return {
        "first_name": profile.first_name,
        "last_name": profile.last_name,
        "full_name": profile.full_name,
        "email": profile.email,
        "phone": profile.phone or "",
        "linkedin": _first_link(profile, "linkedin"),
        "github": profile.links.get("GitHub", ""),
        "portfolio": _first_link(profile, "portfolio") or _first_link(profile, "netlify"),
        "location": location,
        "salary": f"{salary} {prefs.get('salary_currency', '')}".strip() if salary else "",
        "notice": prefs.get("notice_period", ""),
        "work_authorized": "Yes" if authorized else "No",
        "sponsorship": "No" if not auth.get("requires_sponsorship") else "Yes",
        # Always willing to work remotely (remote_only just narrows the search).
        "remote_ok": "Yes",
    }


# Countries that work-authorization questions commonly name. Used to avoid
# answering "Yes" to authorization for a country the candidate is NOT
# authorized in — honesty first.
_COUNTRY_HINTS = (
    "united states", "u.s.", " usa", "canada", "united kingdom", " uk",
    "germany", "france", "spain", "mexico", "brazil", "argentina", "colombia",
    "chile", "peru", "costa rica", "panama", "guatemala", "india", "australia",
)


def resolve_work_authorization(signature: str, profile: ApplicationProfile) -> str | None:
    """Honest Yes/No for a work-authorization question.

    If the question names a country, answer from ``authorized_countries``.
    If it names a country we are not authorized in -> "No". If it names no
    recognizable country ("in this country"), fall back to the generic answer
    and leave final judgement to the human review pass.
    """
    sig = signature.lower()
    authorized = [c.lower() for c in
                  profile.work_authorization.get("authorized_countries", [])]
    named = [c for c in _COUNTRY_HINTS if c in sig]
    if named:
        return "Yes" if any(c.strip() in " ".join(authorized) for c in named) else "No"
    return "Yes" if authorized else None
