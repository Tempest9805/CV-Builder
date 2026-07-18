"""Autofill: ATS detection and real-browser field filling against fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from cvbuilder.application.application_profile import build_application_profile, load_answers
from cvbuilder.browser.ats_detect import detect_ats
from cvbuilder.browser.field_map import match_spec, value_map

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def profile(master, settings):
    from tests.conftest import FIXTURE_ANSWERS

    return build_application_profile(master, load_answers(FIXTURE_ANSWERS), "en")


# ---- pure logic (no browser) -------------------------------------------
@pytest.mark.parametrize("url,expected", [
    ("https://boards.greenhouse.io/acme/jobs/123", "greenhouse"),
    ("https://jobs.lever.co/acme/abc", "lever"),
    ("https://jobs.ashbyhq.com/acme/xyz", "ashby"),
    ("https://acme.wd5.myworkdayjobs.com/x", "workday"),
    ("https://example.com/careers/apply", "generic"),
])
def test_detect_ats(url, expected):
    assert detect_ats(url) == expected


def test_match_spec_priority():
    assert match_spec("First Name", "text").logical == "first_name"
    assert match_spec("Email address", "text").logical == "email"
    assert match_spec("", "file").logical == "resume"
    assert match_spec("Company name", "text") is None


def test_value_map_uses_profile(profile):
    values = value_map(profile)
    assert values["email"] == profile.email
    assert "linkedin" in values["linkedin"].lower()
    assert values["work_authorized"] == "Yes"


def test_cover_letter_file_input_is_never_the_resume():
    assert match_spec("Cover Letter (optional)", "file") is None
    assert match_spec("Resume/CV *", "file").logical == "resume"


def test_work_authorization_is_country_aware(profile):
    from cvbuilder.browser.field_map import resolve_work_authorization
    # Authorized country named -> Yes.
    assert resolve_work_authorization(
        "Are you authorized to work in Costa Rica?", profile) == "Yes"
    # Non-authorized country named -> No (never claim false authorization).
    assert resolve_work_authorization(
        "Are you legally authorized to work in the United States?", profile) == "No"
    # No country named -> generic answer from profile.
    assert resolve_work_authorization(
        "Are you legally authorized to work in this country?", profile) == "Yes"


# ---- real browser (headless) against local fixtures --------------------
@pytest.fixture(scope="module")
def page_ctx():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch(headless=True)
    except Exception as exc:  # noqa: BLE001 - browser engine not installed
        pytest.skip(f"Chromium unavailable: {exc}")
    yield browser
    browser.close()
    pw.stop()


def _fill(page_ctx, fixture, profile, resume):
    from cvbuilder.browser.autofill import fill_page
    page = page_ctx.new_page()
    page.goto((FIXTURES / fixture).as_uri())
    report = fill_page(page, profile, resume)
    values = {
        "first_name": page.input_value("#first_name") if page.query_selector("#first_name") else None,
        "email": page.eval_on_selector("[name='email']", "el => el.value"),
    }
    page.close()
    return report, values


def test_greenhouse_fixture_fills_and_uploads(page_ctx, profile, tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    report, values = _fill(page_ctx, "greenhouse_form.html", profile, resume)

    logicals = {logical for logical, _ in report.filled}
    assert {"first_name", "last_name", "email", "phone", "linkedin"} <= logicals
    assert report.resume_uploaded
    assert values["first_name"] == profile.first_name
    assert values["email"] == profile.email


def test_generic_fixture_handles_radio_and_fullname(page_ctx, profile):
    from cvbuilder.browser.autofill import fill_page
    page = page_ctx.new_page()
    page.goto((FIXTURES / "generic_form.html").as_uri())
    report = fill_page(page, profile, None)
    logicals = {logical for logical, _ in report.filled}
    assert "full_name" in logicals
    assert "sponsorship" in logicals
    # The "No" radio must be the one selected.
    checked = page.eval_on_selector_all(
        "input[name='spons']", "els => els.filter(e => e.checked).map(e => e.value)"
    )
    assert checked == ["No"]
    page.close()
