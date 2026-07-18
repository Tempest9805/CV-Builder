# cv-builder — Local Career Automation Platform

**Paste a job description → get an honest, ATS-optimized, Harvard-style application package.**
Fully local. No cloud, no paid APIs, no LLM required. Your career data never leaves your machine.

![Tests](https://img.shields.io/badge/tests-79%20passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-black)
![Platform](https://img.shields.io/badge/runs-100%25%20local-crimson)

> **Honesty first.** The generator never invents experience, metrics, or certifications.
> It only *selects, reorders, and re-emphasizes* real content from your Master Career
> Database. Every rendered line carries a `source_id` traceable to an entry you wrote,
> and generation **aborts** if that invariant is ever violated — enforced by tests.

<p align="center">
  <img src="docs/assets/resume-demo.png" width="560"
       alt="Generated one-page Harvard-style resume (fictional demo profile)">
  <br><em>One-page output for the bundled demo profile — Carlito typography,
  clickable links, machine-readable for ATS parsers.</em>
</p>

## Why this exists

Job hunting punishes generic resumes: ATS filters score you against each posting's
keywords, and recruiters spend ~6 seconds on the first screen. Tailoring by hand for
every application doesn't scale — and AI resume tools happily hallucinate experience
you don't have. This project automates the tailoring **without ever lying**.

## What it does

```
find-jobs ──▶ jobs/*.txt ──▶ analyze ──▶ ATS match % ──▶ tailored resume ──▶ autofill ⚡
(16 public       │            honest gaps listed          PDF·DOCX·MD·TXT      you review
 sources)        └── or paste any JD                      JSON·LaTeX           & submit
```

- **Job discovery** *(optional)* — queries official public ATS APIs (Greenhouse
  boards, Lever postings, the open-source [freehire.dev](https://freehire.dev)
  aggregator). No scraping, no logins. Postings are deduped, filtered
  (remote / seniority band) and **ranked against your profile**.
- **Job-description analyzer** — deterministic keyword engine (~130-term ontology
  with Spanish aliases, 13 job families from data engineering to call center)
  extracts required/preferred skills, seniority, and the posting's *job family*,
  then reports an honest match % **including the keywords you're missing**.
- **Adaptive resume generation** — experiences reorder by relevance, the most
  relevant bullet leads each role, skill groups resort, and the header switches to
  the human-authored title/summary **variant** for the detected family (a support
  posting gets your support-flavored intro — written by you, selected by the tool).
- **Harvard LaTeX template** — reusable Jinja2 → LaTeX → PDF (MiKTeX/TeX Live),
  single page, no tables/images/icons, clickable contact links.
- **ATS verification built-in** — every package re-parses its own PDF the way an
  ATS would and verifies the auto-filled fields (name, email, phone, links) come
  out correct. Ships `ats_report.json` as proof.
- **Application autofill** *(Playwright)* — opens the application page in a real
  browser, detects the ATS (Greenhouse/Lever/Ashby + generic), fills your contact
  data and uploads the tailored PDF — then **stops. It never submits;** you review
  and click send yourself.
- **Local web UI** — stdlib-only server (127.0.0.1) covering the whole cycle:
  discover → compose → download → autofill → history, plus profile switching.
- **Multi-user by design** — `init-profile` scaffolds a new person's Master DB
  from their resume PDFs (contact auto-extracted, career facts left as explicit
  TODOs for the human). The bundled demo profile is fictional.

## Quickstart

```bash
git clone <this-repo> && cd cv-builder
pip install -e ".[dev]"            # + ".[autofill]" for Playwright form filling

# Try it immediately with the bundled fictional demo profile:
python generate_resume.py jobs/sample.txt --company "Demo Corp"

# Launch the web UI:
python generate_resume.py web
```

**PDF output** needs LaTeX: [MiKTeX](https://miktex.org) (Windows, auto-detected)
or TeX Live (`apt install texlive-latex-extra texlive-fonts-extra`). Without it,
every other format (DOCX/MD/TXT/JSON) still generates.

**Make it yours:**

```bash
# Scaffold your Master DB from your existing resume PDFs:
python -m cvbuilder.interface.cli init-profile --source path/to/your/pdfs --out master_resume --force
# → fill the TODOs in master_resume/*.yaml (facts are never guessed),
#   copy config/application_answers.example.yaml → application_answers.yaml,
#   then: python -m cvbuilder.interface.cli validate
```

## Architecture

Clean/hexagonal, dependency-inverted, fully typed (Pydantic v2). The domain layer
has zero I/O; adapters are swappable behind ports.

```mermaid
flowchart LR
    subgraph interface
        CLI[Typer CLI] --- WEB[Web UI<br/>stdlib http.server]
    end
    subgraph application
        UC[use cases:<br/>analyze · generate · profile]
    end
    subgraph domain
        ENT[entities + ports<br/>honesty invariant]
    end
    subgraph infrastructure
        KW[keyword engine<br/>rapidfuzz + ontology]
        TEX[Jinja2 → LaTeX → PDF]
        ATS[ATS parse simulator]
        JOBS[job providers<br/>Greenhouse · Lever · freehire]
        BROWSER[Playwright autofill]
        REPO[YAML repository]
    end
    interface --> application --> domain
    application --> infrastructure
    infrastructure --> domain
```

Key design decisions live in [`docs/adr/`](docs/adr):
deterministic engine behind a `TextProvider` port (a local LLM can plug in later
without touching the application layer), YAML as the single source of truth,
pdflatex + the `carlito` package for Calibri-faithful typography with no
system-font dependency.

### The honesty invariant

```
Master DB (your authored facts)
   └─▶ selection + reordering only  ──▶  every line carries source_id
                                              └─▶ generation FAILS if any line
                                                  lacks a traceable source
```

Rewording is limited to *selection and emphasis*. Missing skills are reported as
gaps to close — never papered over. If a posting demands 5+ keywords the profile
doesn't cover, the package warns that the match % may not be representative.

## Test suite

79 tests: schema/relationship validation, keyword extraction (EN/ES), family
detection across 13 domains, honest-fallback behavior, the honesty invariant,
real LaTeX compilation + PDF re-parsing, clickable-link verification, web API
(including path-traversal guards), and real headless-browser autofill against
HTML fixtures.

```bash
python -m pytest
```

## Tech

Python 3.11+ · Pydantic v2 · Typer · Jinja2 · LaTeX (MiKTeX/TeX Live) · PyMuPDF ·
rapidfuzz · Playwright · stdlib http.server — and zero external services.

## Limitations, honestly

- Prose polish is template-grade (deterministic by design); a local-LLM provider
  is the natural extension point.
- Autofill covers stable ATS forms well (Greenhouse/Lever/Ashby); multi-step
  portals (Workday) fill partially and leave the rest to you — by intent, a human
  reviews everything before submitting.
- The keyword ontology is curated, not learned: extending a domain means editing
  one YAML file.

## License

[MIT](LICENSE) — © Daniel Chaves Vargas

---

*Construido en Costa Rica 🇨🇷 — la interfaz web y el vocabulario del analizador
hablan español e inglés, porque el mercado LATAM publica en ambos.*
