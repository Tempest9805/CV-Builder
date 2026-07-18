"""Filter, rank, and save discovered job postings.

Pure logic on top of the providers: seniority/remote/keyword filters, ranking
against the Master Career Database (reusing the deterministic KeywordEngine),
and saving a posting as a jobs/*.txt file the normal `generate` flow consumes.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from cvbuilder.domain.entities import MasterResume
from cvbuilder.infrastructure.jobsearch.providers import FETCHERS, HttpGet, JobPosting, http_get_json
from cvbuilder.infrastructure.keywords.engine import KeywordEngine

# Titles above junior/entry/mid level (the user's target band).
# NOTE: bare "Manager" is NOT senior — Account Manager / Customer Success
# Manager are common entry-level customer-facing roles; only leadership
# manager titles are excluded.
_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|head|director|vp|chief|architect)\b"
    r"|\biii\b"
    r"|\b(engineering|development|it|technical|product|program|project) manager\b",
    re.I,
)


def load_sources(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {ats: list(slugs or []) for ats, slugs in data.items() if ats in FETCHERS}


def is_senior(title: str) -> bool:
    return bool(_SENIOR_RE.search(title))


def matches_keywords(posting: JobPosting, keywords: list[str]) -> bool:
    """Keyword filter with noise control.

    A keyword in the TITLE always qualifies. For description-only hits we
    require at least two distinct keywords (one incidental mention of e.g.
    'data' appears in almost every tech JD and says nothing about fit).
    """
    kws = [k.strip().lower() for k in keywords if k.strip()]
    if not kws:
        return True
    title = posting.title.lower()
    if any(k in title for k in kws):
        return True
    description = posting.description.lower()
    hits = sum(1 for k in kws if k in description)
    return hits >= min(2, len(kws))


def collect_postings(
    sources: dict[str, list],
    http: HttpGet = http_get_json,
    on_error=None,
) -> list[JobPosting]:
    """Fetch every configured board, skipping boards that fail.

    Deduplicates by application URL: an aggregator (freehire) and a direct
    company board can surface the same posting.
    """
    postings: list[JobPosting] = []
    seen_urls: set[str] = set()
    for ats, entries in sources.items():
        fetcher = FETCHERS[ats]
        for entry in entries:
            try:
                fetched = fetcher(entry, http)
            except Exception as exc:  # noqa: BLE001 - one bad board must not kill the run
                if on_error:
                    on_error(f"{ats}/{entry}: {exc}")
                continue
            for posting in fetched:
                # Ignore tracking params: .../jobs/123 == .../jobs/123?gh_src=x
                key = (posting.url or "").split("?")[0].rstrip("/").lower()
                if key and key in seen_urls:
                    continue
                if key:
                    seen_urls.add(key)
                postings.append(posting)
    return postings


def filter_postings(
    postings: list[JobPosting],
    *,
    keywords: list[str] | None = None,
    remote_only: bool = True,
    include_senior: bool = False,
) -> list[JobPosting]:
    keywords = keywords or []
    result = []
    for p in postings:
        if remote_only and not p.remote:
            continue
        if not include_senior and is_senior(p.title):
            continue
        if not matches_keywords(p, keywords):
            continue
        result.append(p)
    return result


def rank_postings(
    postings: list[JobPosting], master: MasterResume, engine: KeywordEngine
) -> list[JobPosting]:
    """Score each posting against the Master DB.

    Sort by matched-keyword COUNT first, then match %: a JD that only mentions
    two generic terms can hit 100% while being a poor fit, whereas a real
    data/dev role matches many master-DB keywords.
    """
    for p in postings:
        analysis = engine.extract(f"{p.title}\n{p.description}")
        match = engine.match(analysis, master)
        p.match_percentage = match.match_percentage
        p.matched_count = len(match.matched_keywords)
    return sorted(
        postings,
        key=lambda p: (p.matched_count or 0, p.match_percentage or 0.0),
        reverse=True,
    )


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:60] or "job"


def save_posting(posting: JobPosting, jobs_dir: Path) -> Path:
    """Write the posting as a jobs/*.txt ready for `generate`."""
    jobs_dir.mkdir(parents=True, exist_ok=True)
    name = f"{_slug(posting.company)}--{_slug(posting.title)}.txt"
    path = jobs_dir / name
    header = "\n".join([
        f"# {posting.title}",
        f"# Company: {posting.company}",
        f"# Location: {posting.location}" + (" (remote)" if posting.remote else ""),
        f"# Salary: {posting.salary_text or 'not published'}",
        f"# Apply: {posting.url}",
        f"# Saved: {date.today().isoformat()} via find-jobs ({posting.ats})",
        "",
    ])
    path.write_text(header + posting.description + "\n", encoding="utf-8")
    return path
