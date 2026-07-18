"""Fetch job postings from official public ATS APIs.

Only APIs designed for public consumption are used (Greenhouse's board API and
Lever's postings API) — no scraping, no authentication, no ToS gray areas.
Fetching is injected (``http``) so tests run on fixtures without network.
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

HttpGet = Callable[[str], Any]

_TAG_RE = re.compile(r"<[^>]+>")


def http_get_json(url: str) -> Any:
    """Default fetcher: GET a public JSON endpoint (15s timeout)."""
    request = urllib.request.Request(url, headers={"User-Agent": "cv-builder/0.1"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def strip_html(value: str) -> str:
    """HTML (possibly entity-escaped, as Greenhouse returns) -> plain text."""
    text = html.unescape(value or "")
    text = html.unescape(text)  # Greenhouse double-escapes its content field
    text = _TAG_RE.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


@dataclass
class JobPosting:
    ats: str
    company: str
    title: str
    location: str
    url: str
    description: str
    remote: bool
    salary_text: str | None = None
    match_percentage: float | None = None
    matched_count: int | None = None  # distinct master-DB keywords hit
    detail_slug: str | None = None    # aggregator ref to fetch the full JD lazily


_REMOTE_RE = re.compile(r"\b(remote|anywhere|latam|latin america)\b", re.I)


def _is_remote(location: str, workplace_type: str = "") -> bool:
    return bool(_REMOTE_RE.search(location or "")) or workplace_type.lower() == "remote"


def fetch_greenhouse(slug: str, http: HttpGet = http_get_json) -> list[JobPosting]:
    data = http(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    postings: list[JobPosting] = []
    for job in data.get("jobs", []):
        location = (job.get("location") or {}).get("name", "")
        postings.append(JobPosting(
            ats="greenhouse",
            company=slug,
            title=job.get("title", ""),
            location=location,
            url=job.get("absolute_url", ""),
            description=strip_html(job.get("content", "")),
            remote=_is_remote(location),
        ))
    return postings


def fetch_lever(slug: str, http: HttpGet = http_get_json) -> list[JobPosting]:
    data = http(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    postings: list[JobPosting] = []
    for post in data if isinstance(data, list) else []:
        categories = post.get("categories") or {}
        location = categories.get("location", "") or ""
        salary = post.get("salaryRange") or {}
        salary_text = None
        if salary.get("min") and salary.get("max"):
            salary_text = (f"{salary['min']}-{salary['max']} "
                           f"{salary.get('currency', '')}/{salary.get('interval', '')}")
        description = strip_html(
            (post.get("descriptionPlain") or "") or (post.get("description") or "")
        )
        postings.append(JobPosting(
            ats="lever",
            company=slug,
            title=post.get("text", ""),
            location=location,
            url=post.get("hostedUrl", ""),
            description=description,
            remote=_is_remote(location, post.get("workplaceType", "") or ""),
            salary_text=salary_text,
        ))
    return postings


def fetch_freehire(config: dict | str, http: HttpGet = http_get_json) -> list[JobPosting]:
    """freehire.dev — free, open-source tech-job aggregator (no API key).

    ``config`` is a search spec from job_sources.yaml, e.g.
    ``{category: qa, regions: [latam], work_mode: remote, limit: 15}``.
    Collection stays cheap: only the ~1000-char search snippet is stored, plus
    a ``detail_slug`` so :func:`hydrate_postings` can fetch the full JD for the
    final ranked results only. The ``url`` field points at the ORIGINAL ATS
    posting (often Greenhouse/Lever), so results feed straight into autofill.
    """
    import urllib.parse

    if isinstance(config, str):
        config = {"q": config}
    params: list[tuple[str, str]] = []
    for key in ("q", "work_mode", "category"):
        if config.get(key):
            params.append((key, str(config[key])))
    for key in ("regions", "seniority", "skills", "countries"):
        for value in config.get(key) or []:
            params.append((key, str(value)))
    limit = int(config.get("limit") or 20)
    params.append(("limit", str(min(limit, 100))))

    query = urllib.parse.urlencode(params)
    data = http(f"https://freehire.dev/api/v1/jobs/search?{query}")
    postings: list[JobPosting] = []
    for job in (data.get("data") or []):
        location = ", ".join(
            [*(job.get("cities") or []), *(job.get("countries") or [])]
        ) or ", ".join(job.get("regions") or []) or (job.get("location") or "")
        postings.append(JobPosting(
            ats="freehire",
            company=str(job.get("company") or ""),
            title=job.get("title", ""),
            location=location,
            url=job.get("url", ""),
            description=strip_html(job.get("description") or ""),
            remote=(job.get("work_mode") == "remote") or _is_remote(location),
            detail_slug=job.get("public_slug"),
        ))
    return postings


def hydrate_postings(postings: list[JobPosting], http: HttpGet = http_get_json) -> list[JobPosting]:
    """Upgrade snippet descriptions to the full JD (aggregator postings only).

    Called on the final ranked slice so the expensive per-job detail request
    happens for the handful of postings actually shown/saved, not for every
    collected result.
    """
    for posting in postings:
        if not posting.detail_slug:
            continue
        try:
            detail = http(f"https://freehire.dev/api/v1/jobs/{posting.detail_slug}")
            full = strip_html((detail.get("data") or {}).get("description") or "")
            if len(full) > len(posting.description):
                posting.description = full
        except Exception:  # noqa: BLE001 — snippet is an acceptable fallback
            continue
    return postings


FETCHERS: dict[str, Callable[..., list[JobPosting]]] = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "freehire": fetch_freehire,
}
