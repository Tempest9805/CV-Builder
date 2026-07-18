"""Playwright application autofill — human-confirmed, never auto-submits.

``fill_page`` is the core: given a live Playwright page, it tags every fillable
field, matches each to the profile, and fills text inputs, file uploads, and
Yes/No selects & radios. ``AutofillEngine.run`` wraps it with a persistent
browser context (so your logins persist) and pauses for you to review and
submit manually. It never clicks a submit/apply button.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cvbuilder.application.application_profile import ApplicationProfile
from cvbuilder.browser.ats_detect import detect_ats
from cvbuilder.browser.field_map import match_spec, resolve_work_authorization, value_map

_JS_COLLECT = r"""
() => {
  const els = document.querySelectorAll('input, textarea, select');
  const out = [];
  let i = 0;
  els.forEach(el => {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) return;
    el.setAttribute('data-cvb-idx', String(i));
    let label = '';
    if (el.id) {
      const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (l) label += ' ' + l.innerText;
    }
    const anc = el.closest('label');
    if (anc) label += ' ' + anc.innerText;
    const fs = el.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg) label += ' ' + lg.innerText; }
    const sig = [el.name, el.id, el.getAttribute('placeholder'),
                 el.getAttribute('aria-label'), el.getAttribute('autocomplete'), label]
                .filter(Boolean).join(' ');
    out.push({idx: i, tag: el.tagName.toLowerCase(), type: type,
              value: el.getAttribute('value') || '', sig: sig});
    i++;
  });
  return out;
}
"""


@dataclass
class FillReport:
    ats: str = "generic"
    filled: list[tuple[str, str]] = field(default_factory=list)
    resume_uploaded: bool = False
    unmatched_fields: int = 0
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"ATS: {self.ats}", f"Fields filled: {len(self.filled)}",
                 f"Resume uploaded: {self.resume_uploaded}",
                 f"Unmatched fields left blank: {self.unmatched_fields}"]
        return "\n".join(lines)


def fill_page(
    page: Any, profile: ApplicationProfile, resume_path: Path | None, ats: str = "generic"
) -> FillReport:
    """Fill every recognizable field on ``page`` from ``profile``. No submit."""
    values = value_map(profile)
    descriptors = page.evaluate(_JS_COLLECT)
    report = FillReport(ats=ats)
    failed_yesno: dict[str, int] = {}

    for d in descriptors:
        spec = match_spec(d["sig"], d["type"])
        sel = f'[data-cvb-idx="{d["idx"]}"]'
        if spec is None:
            report.unmatched_fields += 1
            continue

        if spec.kind == "file":
            if resume_path is not None:
                try:
                    page.set_input_files(sel, str(resume_path))
                    report.resume_uploaded = True
                except Exception as exc:  # noqa: BLE001
                    report.notes.append(f"resume upload failed: {exc}")
            continue

        if spec.kind == "text":
            val = values.get(spec.logical, "")
            if val:
                try:
                    page.fill(sel, val)
                    report.filled.append((spec.logical, val))
                except Exception:  # noqa: BLE001
                    report.unmatched_fields += 1
            continue

        if spec.kind == "yesno":
            if spec.logical == "work_authorized":
                # Country-aware: never claim authorization for a country the
                # profile does not list. None = leave for human review.
                desired = resolve_work_authorization(d["sig"], profile)
            else:
                desired = values.get(spec.logical, "")
            if desired and _fill_choice(page, sel, d, desired):
                report.filled.append((spec.logical, desired))
            else:
                # A radio group yields one element per option; only count the
                # group as unmatched if no element of it ever filled.
                failed_yesno[spec.logical] = failed_yesno.get(spec.logical, 0) + 1

    filled_logicals = {logical for logical, _ in report.filled}
    report.unmatched_fields += sum(
        1 for logical in failed_yesno if logical not in filled_logicals
    )
    return report


def _fill_choice(page: Any, sel: str, descriptor: dict, desired: str) -> bool:
    """Best-effort Yes/No for <select>, radio, or checkbox."""
    tag, ftype = descriptor["tag"], descriptor["type"]
    try:
        if tag == "select":
            page.select_option(sel, label=desired)
            return True
        if ftype == "radio":
            option = (descriptor.get("value") or "").lower()
            sig = descriptor["sig"].lower()
            if desired.lower() in option or desired.lower() in sig:
                page.check(sel)
                return True
        if ftype == "checkbox":
            if desired.lower() == "yes":
                page.check(sel)
            else:
                page.uncheck(sel)
            return True
    except Exception:  # noqa: BLE001
        return False
    return False


class AutofillEngine:
    """Drives a real browser to autofill an application; never submits."""

    def __init__(self, user_data_dir: Path, headless: bool = False) -> None:
        self._user_data_dir = user_data_dir
        self._headless = headless

    def run(
        self,
        url: str,
        profile: ApplicationProfile,
        resume_path: Path | None,
        wait: str = "input",
        on_filled=None,
    ) -> FillReport:
        """Open ``url``, fill it, then hold the browser for human review.

        ``wait``: "input" blocks on the terminal (CLI); "window" keeps the
        browser open until the human closes it (web UI); "none" closes right
        away (headless/tests). ``on_filled`` is called with the report as soon
        as filling finishes, before any waiting.
        """
        from playwright.sync_api import sync_playwright

        ats = detect_ats(url)
        self._user_data_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                str(self._user_data_dir), headless=self._headless
            )
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            report = fill_page(page, profile, resume_path, ats)
            report.notes.append(
                "Review every field, then submit manually. Autofill never submits."
            )
            if on_filled is not None:
                on_filled(report)
            if self._headless or wait == "none":
                pass
            elif wait == "window":
                try:  # hold until the human closes the browser window
                    context.wait_for_event("close", timeout=0)
                except Exception:  # noqa: BLE001 — browser killed externally
                    pass
            else:
                try:
                    input("\nBrowser left open. Review & submit yourself, then press Enter here to close...")
                except EOFError:
                    pass
            try:
                context.close()
            except Exception:  # noqa: BLE001 — already closed by the user
                pass
        return report
