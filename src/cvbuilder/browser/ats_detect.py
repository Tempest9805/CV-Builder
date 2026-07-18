"""Detect which ATS an application URL belongs to."""

from __future__ import annotations

_SIGNATURES = {
    "greenhouse": ["greenhouse.io", "grnh.se"],
    "lever": ["lever.co"],
    "ashby": ["ashbyhq.com"],
    "workday": ["myworkdayjobs.com", "workday.com"],
    "smartrecruiters": ["smartrecruiters.com"],
    "icims": ["icims.com"],
}


def detect_ats(url: str) -> str:
    """Return the ATS slug for ``url`` (``"generic"`` if unknown)."""
    low = url.lower()
    for ats, needles in _SIGNATURES.items():
        if any(n in low for n in needles):
            return ats
    return "generic"
