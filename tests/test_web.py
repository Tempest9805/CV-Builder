"""Local web UI: generate endpoint, history, safe file serving."""

from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cvbuilder.config import get_settings
from cvbuilder.interface.web import WebApp, make_handler


@pytest.fixture(scope="module")
def web_settings(tmp_path_factory):
    """Real settings but with jobs/ and output/ redirected to temp dirs (test
    runs never pollute the repository) and the master pointed at the frozen
    fixture data (tests never depend on the owner's live career data)."""
    from tests.conftest import FIXTURE_MASTER

    tmp = tmp_path_factory.mktemp("web")
    settings = get_settings().model_copy(deep=True)
    settings.paths.master_resume = FIXTURE_MASTER
    settings.paths.jobs = tmp / "jobs"
    settings.paths.output = tmp / "output"
    settings.paths.output.mkdir(parents=True)
    return settings


@pytest.fixture(scope="module")
def server_url(web_settings):
    app = WebApp(web_settings)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _post(url: str, payload: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_index_served(server_url):
    status, body = _get(server_url + "/")
    assert status == 200
    assert b"cv-builder" in body


def test_generate_full_package_via_api(server_url, sample_jd, web_settings):
    status, data = _post(server_url + "/api/generate", {
        "jd_text": sample_jd, "company": "WebTest", "pdf": False,
    })
    assert status == 200
    assert data["match_percentage"] > 0
    assert data["files"]["markdown"].startswith("/files/")

    # The advertised download link must actually serve the file.
    status, body = _get(server_url + data["files"]["markdown"])
    assert status == 200 and b"Alex Mora Castillo" in body

    # And the package must be on disk in output/ as always.
    package_dir = web_settings.paths.output / data["package"]
    assert (package_dir / "manifest.json").exists()
    # The pasted JD must be persisted for reproducibility.
    assert list(web_settings.paths.jobs.glob("web-*.txt"))

    # History must list it.
    status, listing = _get(server_url + "/api/history")
    assert status == 200
    assert any(e["package"] == data["package"] for e in json.loads(listing))


def test_generate_rejects_tiny_jd(server_url):
    status, data = _post(server_url + "/api/generate", {"jd_text": "corto"})
    assert status == 400
    assert "error" in data


def test_delete_single_package(server_url, sample_jd, web_settings):
    _, data = _post(server_url + "/api/generate",
                    {"jd_text": sample_jd, "company": "ToDelete", "pdf": False})
    package = data["package"]
    assert (web_settings.paths.output / package).exists()

    status, result = _post(server_url + "/api/history/delete", {"package": package})
    assert status == 200 and result["deleted"] == 1
    assert not (web_settings.paths.output / package).exists()

    # Deleting again -> 404, nothing crashes.
    status, _ = _post(server_url + "/api/history/delete", {"package": package})
    assert status == 404


def test_delete_all_packages(server_url, sample_jd, web_settings):
    for company in ("Uno", "Dos"):
        _post(server_url + "/api/generate",
              {"jd_text": sample_jd, "company": company, "pdf": False})
    status, result = _post(server_url + "/api/history/delete", {"all": True})
    assert status == 200 and result["deleted"] >= 2
    assert not list(web_settings.paths.output.glob("*/manifest.json"))


def test_delete_rejects_bad_package_names(server_url):
    for bad in ("../master_resume", "..", "a/b", ""):
        status, _ = _post(server_url + "/api/history/delete", {"package": bad})
        assert status == 404


def test_file_serving_blocks_traversal(server_url):
    for path in ("/files/../../master_resume/profile.yaml",
                 "/files/..%2F..%2Fpyproject.toml/x",
                 "/files/nope/../../pyproject.toml"):
        status, _ = _get(server_url + path)
        assert status == 404


def test_profile_endpoint_reports_active_person(server_url):
    status, body = _get(server_url + "/api/profile")
    data = json.loads(body)
    assert status == 200 and data["ok"]
    assert data["name"] == "Alex Mora Castillo"
    assert data["experiences"] > 0


# ---- init-profile via web (separate server: writable tmp master) ----------
@pytest.fixture()
def init_server(tmp_path):
    import base64 as b64
    import shutil as sh

    import fitz

    from tests.conftest import FIXTURE_MASTER

    settings = get_settings().model_copy(deep=True)
    settings.paths.master_resume = tmp_path / "master"
    settings.paths.originals = tmp_path / "originals"
    settings.paths.jobs = tmp_path / "jobs"
    settings.paths.output = tmp_path / "output"
    sh.copytree(FIXTURE_MASTER, settings.paths.master_resume)

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(WebApp(settings)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "MARIA PEREZ", fontsize=16)
    page.insert_text((72, 100), "Panama - maria@example.com - +507 6000 1234")
    pdf_b64 = b64.b64encode(doc.tobytes()).decode()
    doc.close()

    yield f"http://127.0.0.1:{server.server_address[1]}", pdf_b64, settings
    server.shutdown()


def test_init_profile_via_web_with_backup(init_server):
    url, pdf_b64, settings = init_server
    payload = {"files": [{"name": "maria_cv.pdf", "data": pdf_b64}]}

    # Existing profile -> asks for confirmation instead of overwriting.
    status, data = _post(url + "/api/init-profile", payload)
    assert status == 200 and data.get("needs_force")

    # With force -> scaffolds, backs up the previous master, saves the upload.
    status, data = _post(url + "/api/init-profile", {**payload, "force": True})
    assert status == 200 and data["ok"]
    assert data["name_guess"] == "MARIA PEREZ"
    assert data["backup_dir"]
    assert (settings.paths.master_resume.parent / data["backup_dir"] / "profile.yaml").exists()
    assert list(settings.paths.originals.glob("upload-*maria_cv.pdf"))

    # The active profile now reports the new person (pending TODO review).
    status, body = _get(url + "/api/profile")
    profile = json.loads(body)
    assert profile["name"] == "MARIA PEREZ"


def test_init_profile_rejects_non_pdf(init_server):
    url, _, _ = init_server
    status, data = _post(url + "/api/init-profile", {
        "files": [{"name": "cv.pdf", "data": "bm8gZXMgcGRm"}],  # "no es pdf"
    })
    assert status == 400 and "error" in data


# ---- find-jobs + autofill via web ------------------------------------------
@pytest.fixture(scope="module")
def tool_server(tmp_path_factory):
    """Server with a fake job collector (no network) and tmp browser profile."""
    from pathlib import Path

    from cvbuilder.infrastructure.jobsearch.providers import JobPosting
    from tests.conftest import FIXTURE_MASTER

    tmp = tmp_path_factory.mktemp("tools")
    settings = get_settings().model_copy(deep=True)
    settings.paths.master_resume = FIXTURE_MASTER
    settings.paths.jobs = tmp / "jobs"
    settings.paths.output = tmp / "output"
    settings.paths.output.mkdir(parents=True)

    app = WebApp(settings)
    app.browser_profile_dir = tmp / "browser_profile"
    app._collect = lambda sources, on_error=None: [
        JobPosting(ats="lever", company="acme", title="Junior Data Engineer",
                   location="Remote - LATAM", url="https://jobs.lever.co/acme/1",
                   description="SQL Python ETL pipelines REST APIs Power BI",
                   remote=True),
        JobPosting(ats="lever", company="acme", title="Senior Chef",
                   location="Onsite", url="https://jobs.lever.co/acme/2",
                   description="cooking menus kitchen", remote=False),
    ]
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_find_jobs_endpoint_filters_and_ranks(tool_server):
    status, data = _post(tool_server + "/api/find-jobs", {"keywords": "data,python"})
    assert status == 200
    assert data["total_fetched"] == 2
    results = data["results"]
    # Senior + onsite + irrelevant filtered out; the data role survives ranked.
    assert [r["title"] for r in results] == ["Junior Data Engineer"]
    assert results[0]["match"] > 0 and results[0]["kw"] > 0
    assert "SQL Python ETL" in results[0]["description"]


def test_autofill_endpoint_fills_local_fixture(tool_server):
    pytest.importorskip("playwright.sync_api")
    fixture = (Path(__file__).parent / "fixtures" / "greenhouse_form.html").as_uri()
    status, data = _post(tool_server + "/api/autofill",
                         {"url": fixture, "headless": True})
    if status == 400 and "Playwright" in str(data.get("error", "")):
        pytest.skip("chromium not installed")
    assert status == 200 and data["ok"]
    assert "first_name" in data["filled"] and "email" in data["filled"]


def test_autofill_rejects_bad_url(tool_server):
    status, data = _post(tool_server + "/api/autofill", {"url": "javascript:alert(1)"})
    assert status == 400 and "error" in data
