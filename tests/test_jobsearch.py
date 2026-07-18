"""Job discovery: provider parsing, filtering, ranking, saving — all offline."""

from __future__ import annotations

from cvbuilder.infrastructure.jobsearch.providers import (
    JobPosting, fetch_freehire, fetch_greenhouse, fetch_lever, hydrate_postings,
    strip_html,
)
from cvbuilder.infrastructure.jobsearch.search import (
    collect_postings, filter_postings, is_senior, rank_postings, save_posting,
)

_GH_PAYLOAD = {
    "jobs": [
        {"title": "Data Engineer", "absolute_url": "https://gh.io/1",
         "location": {"name": "Remote - LATAM"},
         "content": "&lt;p&gt;Build &lt;b&gt;ETL&lt;/b&gt; pipelines with Python and SQL&lt;/p&gt;"},
        {"title": "Senior Account Executive", "absolute_url": "https://gh.io/2",
         "location": {"name": "New York, NY"},
         "content": "&lt;p&gt;Sell things&lt;/p&gt;"},
    ]
}

_LEVER_PAYLOAD = [
    {"text": "Junior Python Developer", "hostedUrl": "https://lv.io/1",
     "categories": {"location": "Costa Rica"}, "workplaceType": "remote",
     "descriptionPlain": "Work with Python, SQL and REST APIs in an Agile team.",
     "salaryRange": {"min": 700000, "max": 900000, "currency": "CRC", "interval": "month"}},
    {"text": "Lead Architect", "hostedUrl": "https://lv.io/2",
     "categories": {"location": "Remote"}, "workplaceType": "remote",
     "description": "<p>Architecture leadership</p>"},
]


def test_greenhouse_parsing_unescapes_double_escaped_html():
    postings = fetch_greenhouse("acme", http=lambda url: _GH_PAYLOAD)
    assert postings[0].remote and not postings[1].remote
    assert "Build ETL pipelines with Python and SQL" in postings[0].description
    assert "<" not in postings[0].description


def test_lever_parsing_extracts_salary_and_remote():
    postings = fetch_lever("acme", http=lambda url: _LEVER_PAYLOAD)
    junior = postings[0]
    assert junior.remote
    assert junior.salary_text == "700000-900000 CRC/month"
    assert "REST APIs" in junior.description


def test_seniority_filter_targets_junior_mid_band():
    assert is_senior("Senior Data Engineer")
    assert is_senior("Staff Engineer III")
    assert is_senior("Engineering Manager")
    assert not is_senior("Data Engineer")
    assert not is_senior("Junior Python Developer")
    # Customer-facing "Manager" titles are common ENTRY-level roles.
    assert not is_senior("Account Manager")
    assert not is_senior("Customer Success Manager")


def test_dedup_ignores_tracking_params():
    url = "https://job-boards.greenhouse.io/acme/jobs/9"
    a = JobPosting(ats="greenhouse", company="acme", title="X", location="R",
                   url=url, remote=True, description="d")
    b = JobPosting(ats="freehire", company="acme", title="X", location="R",
                   url=url + "?gh_src=abc123", remote=True, description="d")
    from cvbuilder.infrastructure.jobsearch import providers
    original = dict(providers.FETCHERS)
    providers.FETCHERS["greenhouse"] = lambda s, http=None: [a]
    providers.FETCHERS["freehire"] = lambda s, http=None: [b]
    try:
        postings = collect_postings({"greenhouse": ["acme"], "freehire": [{"q": "x"}]})
    finally:
        providers.FETCHERS.clear()
        providers.FETCHERS.update(original)
    assert len(postings) == 1


def test_filtering_remote_seniority_and_keywords():
    gh = fetch_greenhouse("acme", http=lambda url: _GH_PAYLOAD)
    lv = fetch_lever("acme", http=lambda url: _LEVER_PAYLOAD)
    filtered = filter_postings(gh + lv, keywords=["python"], remote_only=True)
    titles = {p.title for p in filtered}
    assert titles == {"Data Engineer", "Junior Python Developer"}  # no senior, no onsite


def test_ranking_prefers_profile_relevant_posting(master, engine):
    relevant = JobPosting(ats="lever", company="a", title="Data Engineer",
                          location="Remote", url="u", remote=True,
                          description="SQL Python ETL Power BI data validation REST APIs")
    irrelevant = JobPosting(ats="lever", company="b", title="Chef",
                            location="Remote", url="u", remote=True,
                            description="Cooking pastry kitchen menus")
    ranked = rank_postings([irrelevant, relevant], master, engine)
    assert ranked[0].title == "Data Engineer"
    assert ranked[0].match_percentage > (ranked[1].match_percentage or 0)


_FREEHIRE_SEARCH = {
    "data": [{
        "title": "Junior Data Engineer",
        "company": "abinbev",
        "public_slug": "junior-data-engineer-abinbev-x1",
        "url": "https://job-boards.greenhouse.io/abinbev/jobs/1",
        "work_mode": "remote",
        "countries": ["cr"], "cities": [], "regions": ["latam"],
        "description": "<p>snippet only</p>",
    }],
    "meta": {"total": 1},
}
_FREEHIRE_DETAIL = {
    "data": {"description": "<p>Full description with SQL, Python and ETL "
                            "pipelines for LATAM remote team.</p>"},
}


def _freehire_http(url):
    if "/jobs/search" in url:
        return _FREEHIRE_SEARCH
    return _FREEHIRE_DETAIL


def test_freehire_collection_is_cheap_then_hydrates_top_results():
    postings = fetch_freehire({"category": "qa", "regions": ["latam"]},
                              http=_freehire_http)
    job = postings[0]
    assert job.remote and job.ats == "freehire"
    assert job.description == "snippet only"          # no detail calls on collect
    assert job.detail_slug == "junior-data-engineer-abinbev-x1"
    assert job.url.startswith("https://job-boards.greenhouse.io/")  # autofill-ready
    assert job.location == "cr"

    hydrate_postings(postings, http=_freehire_http)   # only for the shown slice
    assert "Full description with SQL" in job.description


def test_collect_postings_dedupes_by_url():
    dup_url = "https://job-boards.greenhouse.io/abinbev/jobs/1"
    def fake_greenhouse(slug, http=None):
        return [JobPosting(ats="greenhouse", company="abinbev", title="Junior Data Engineer",
                           location="Remote", url=dup_url + "/", remote=True, description="x")]
    from cvbuilder.infrastructure.jobsearch import providers
    original = dict(providers.FETCHERS)
    providers.FETCHERS["greenhouse"] = fake_greenhouse
    providers.FETCHERS["freehire"] = lambda cfg, http=None: fetch_freehire(cfg, http=_freehire_http)
    try:
        postings = collect_postings({"greenhouse": ["abinbev"],
                                     "freehire": [{"q": "data"}]})
    finally:
        providers.FETCHERS.clear()
        providers.FETCHERS.update(original)
    # Same posting via direct board and aggregator -> only one survives.
    assert len(postings) == 1


def test_save_posting_produces_generate_ready_file(tmp_path):
    posting = JobPosting(ats="greenhouse", company="Acme Corp", title="Data Engineer",
                         location="Remote - LATAM", url="https://gh.io/1", remote=True,
                         description="Python and SQL pipelines.",
                         salary_text=None)
    path = save_posting(posting, tmp_path)
    text = path.read_text(encoding="utf-8")
    assert path.name == "acme-corp--data-engineer.txt"
    assert "# Apply: https://gh.io/1" in text
    assert "# Salary: not published" in text
    assert "Python and SQL pipelines." in text
