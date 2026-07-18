"""cv-builder command-line interface.

Composition root: commands construct the concrete adapters and hand them to
application use cases. Kept thin — no business logic lives here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer

# Windows consoles default to cp1252 and crash on Unicode (•, ✓, ₡, …). Force
# UTF-8 output so every command renders safely regardless of code page.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass
from rich.console import Console
from rich.table import Table

from cvbuilder.application.analyze_jd import analyze_job
from cvbuilder.application.application_profile import build_application_profile, load_answers
from cvbuilder.application.generate import GenerateResume
from cvbuilder.application.resume_view import build_full_view
from cvbuilder.config import get_settings
from cvbuilder.infrastructure.ats.parse_check import AtsParseSimulator
from cvbuilder.infrastructure.keywords.engine import KeywordEngine
from cvbuilder.infrastructure.latex.compiler import LatexCompileError, MiktexLatexCompiler
from cvbuilder.infrastructure.latex.renderer import HarvardRenderer
from cvbuilder.infrastructure.pdf.extractor import PyMuPdfExtractor
from cvbuilder.infrastructure.repository import MasterDataError, YamlMasterRepository


def _load_master_or_exit(paths):
    repo = YamlMasterRepository(paths.master_resume)
    try:
        return repo.load()
    except MasterDataError as exc:
        console.print(f"[red]Master DB invalid:[/red]\n{exc}")
        raise typer.Exit(code=1)


def _keyword_engine(paths) -> KeywordEngine:
    return KeywordEngine(paths.master_resume / "taxonomy" / "skills_ontology.yaml")


def _answers(settings) -> dict:
    return load_answers(settings.root / "config" / "application_answers.yaml")

app = typer.Typer(
    add_completion=False,
    help="Local, deterministic Career Automation Platform.",
    no_args_is_help=True,
)
console = Console()


@app.callback()
def _root() -> None:
    """cv-builder — build honest, ATS-optimized resumes from one source of truth."""


@app.command("analyze-docs")
def analyze_docs(
    show_text: bool = typer.Option(
        False, "--show-text", help="Print the full extracted text of each document."
    ),
) -> None:
    """Extract and summarize every source resume in resumes/originals/."""
    settings = get_settings()
    originals = settings.resolved_paths().originals
    pdfs = sorted(originals.glob("*.pdf"))
    if not pdfs:
        console.print(f"[yellow]No PDFs found in {originals}[/yellow]")
        raise typer.Exit(code=1)

    extractor = PyMuPdfExtractor()
    for doc in extractor.extract_many(pdfs):
        console.rule(f"[bold]{doc.source.name}[/bold]  ({doc.page_count} page(s))")
        table = Table("Section", "Lines", show_lines=False)
        for section in doc.sections:
            table.add_row(section.heading, str(len(section.lines)))
        console.print(table)
        if show_text:
            console.print(doc.raw_text)


@app.command("validate")
def validate() -> None:
    """Load and validate the Master Career Database (schema + relationships)."""
    settings = get_settings()
    repo = YamlMasterRepository(settings.resolved_paths().master_resume)
    try:
        master = repo.load()
    except MasterDataError as exc:
        console.print(f"[red]Master DB invalid:[/red]\n{exc}")
        raise typer.Exit(code=1)

    table = Table("Entity", "Count", show_lines=False)
    table.add_row("Experiences", str(len(master.experiences)))
    table.add_row("Projects", str(len(master.projects)))
    table.add_row("Skills", str(len(master.skills)))
    table.add_row("Certifications", str(len(master.certifications)))
    table.add_row("Education", str(len(master.education)))
    table.add_row("Languages", str(len(master.languages)))
    total_bullets = sum(len(e.bullets) for e in master.experiences)
    table.add_row("Experience bullets", str(total_bullets))
    console.print(table)

    # Variant keys must match job_families.yaml — a typo silently falls back
    # to the default header, so surface it here.
    import yaml as _yaml
    families_file = settings.resolved_paths().master_resume / "taxonomy" / "job_families.yaml"
    if families_file.exists():
        families = set((_yaml.safe_load(families_file.read_text(encoding="utf-8")) or {}).keys())
        unknown = (set(master.profile.title_variants) | set(master.profile.summary_variants)) - families
        if unknown:
            console.print(f"[yellow]! Variantes sin familia correspondiente en "
                          f"job_families.yaml (nunca se aplicarán): {sorted(unknown)}[/yellow]")

    console.print(
        f"[green]Master DB valid[/green] — {master.profile.name}, "
        f"relationships resolved."
    )


@app.command("analyze-jd")
def analyze_jd(
    job_file: Path = typer.Argument(..., help="Path to a job description text file."),
) -> None:
    """Analyze a Job Description and score it against the Master Career DB."""
    if not job_file.exists():
        console.print(f"[red]Job file not found:[/red] {job_file}")
        raise typer.Exit(code=1)
    settings = get_settings()
    paths = settings.resolved_paths()
    master = _load_master_or_exit(paths)
    engine = _keyword_engine(paths)

    analysis, match = analyze_job(job_file.read_text(encoding="utf-8"), master, engine)

    console.rule("[bold]Job Description Analysis[/bold]")
    console.print(f"Seniority: [cyan]{analysis.seniority or 'n/a'}[/cyan]   "
                  f"Familia: [cyan]{analysis.family or 'general'}[/cyan] "
                  f"(variante de título/summary que se aplicará)")
    console.print(f"[bold]ATS match:[/bold] [green]{match.match_percentage}%[/green]\n")

    console.print(f"[green]Matched keywords[/green] ({len(match.matched_keywords)}): "
                  + (", ".join(match.matched_keywords) or "none"))
    console.print(f"[red]Missing keywords[/red] ({len(match.missing_keywords)}): "
                  + (", ".join(match.missing_keywords) or "none"))

    table = Table("Rank", "Experience", "Score", "Matched", show_lines=False)
    for i, item in enumerate(match.ranked_experiences, 1):
        table.add_row(str(i), item.label, str(int(item.score)),
                      ", ".join(item.matched_keywords[:6]))
    console.print(table)

    console.print("\n[bold]Recommendations[/bold]")
    for rec in match.recommendations:
        console.print(f"  • {rec}")


@app.command("profile")
def profile(
    language: str = typer.Option(None, "--lang", help="Language (en|es)."),
) -> None:
    """Show the application autofill profile (master DB + config answers)."""
    settings = get_settings()
    paths = settings.resolved_paths()
    master = _load_master_or_exit(paths)
    prof = build_application_profile(master, _answers(settings), language or settings.language)

    table = Table("Field", "Value")
    table.add_row("Full name", prof.full_name)
    table.add_row("Email", prof.email)
    table.add_row("Phone", prof.phone or "—")
    table.add_row("City / Country", f"{prof.city or '—'} / {prof.country or '—'}")
    table.add_row("Current title", prof.current_title or "—")
    table.add_row("Years experience", str(prof.years_experience or "—"))
    table.add_row("Highest education", prof.highest_education or "—")
    table.add_row("Links", ", ".join(prof.links.values()) or "—")
    table.add_row("Remote only", str(prof.preferences.get("remote_only", "—")))
    table.add_row("Salary expectation", f"{prof.preferences.get('salary_expectation_crc', '—')} "
                                        f"{prof.preferences.get('salary_currency', '')}")
    table.add_row("Work auth", str(prof.work_authorization.get("authorized_countries", "—")))
    console.print(table)
    console.print(f"[dim]{len(prof.common_answers)} saved common answers.[/dim]")


@app.command("ats-check")
def ats_check(
    pdf: Path = typer.Argument(..., help="Path to a generated resume PDF."),
) -> None:
    """Simulate ATS parsing of a resume PDF and verify auto-filled fields."""
    if not pdf.exists():
        console.print(f"[red]PDF not found:[/red] {pdf}")
        raise typer.Exit(code=1)
    settings = get_settings()
    master = _load_master_or_exit(settings.resolved_paths())
    report = AtsParseSimulator().check_pdf(pdf, master)

    console.rule("[bold]ATS parse check[/bold] — what a resume parser would auto-fill")
    table = Table("Field", "Extracted", "Expected", "OK")
    for fc in report.fields:
        mark = "[green]OK[/green]" if fc.ok else "[red]FAIL[/red]"
        note = f" [dim]({fc.note})[/dim]" if fc.note else ""
        table.add_row(fc.field, (fc.extracted or "—")[:40],
                      (fc.expected or "—")[:40], mark + note)
    console.print(table)
    console.print(f"Sections detected: {', '.join(report.sections_found) or 'none'}")
    for w in report.warnings:
        console.print(f"[yellow]! {w}[/yellow]")
    verdict = "[green]PASS[/green]" if report.passed else "[red]REVIEW NEEDED[/red]"
    console.print(f"\nATS parseability: {verdict}")
    if not report.passed:
        raise typer.Exit(code=1)


@app.command("render")
def render(
    language: str = typer.Option(None, "--lang", help="Output language (en|es)."),
    no_pdf: bool = typer.Option(False, "--no-pdf", help="Only write the .tex source."),
) -> None:
    """Render the full Master DB into a Harvard .tex (and PDF) preview."""
    settings = get_settings()
    paths = settings.resolved_paths()
    lang = language or settings.language

    repo = YamlMasterRepository(paths.master_resume)
    try:
        master = repo.load()
    except MasterDataError as exc:
        console.print(f"[red]Master DB invalid:[/red]\n{exc}")
        raise typer.Exit(code=1)

    view = build_full_view(master, lang, settings.generation)
    renderer = HarvardRenderer(paths.templates)
    tex = renderer.render(view)

    out_dir = paths.output / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_path = out_dir / "resume.tex"
    tex_path.write_text(tex, encoding="utf-8")
    console.print(f"[green]LaTeX written:[/green] {tex_path}")

    if no_pdf:
        return
    compiler = MiktexLatexCompiler(settings.latex)
    if not compiler.available():
        console.print("[yellow]LaTeX engine not found — skipping PDF.[/yellow]")
        return
    try:
        pdf = compiler.compile(tex_path, out_dir)
    except LatexCompileError as exc:
        console.print(f"[red]PDF compilation failed:[/red]\n{exc}")
        raise typer.Exit(code=1)
    console.print(f"[green]PDF compiled:[/green] {pdf}")


@app.command("generate")
def generate(
    job_file: Path = typer.Argument(..., help="Path to a job description text file."),
    company: str = typer.Option(None, "--company", help="Company/target label for the package."),
    language: str = typer.Option(None, "--lang", help="Output language (en|es)."),
    no_pdf: bool = typer.Option(False, "--no-pdf", help="Skip PDF compilation."),
) -> None:
    """Generate a full application package from a Job Description."""
    if not job_file.exists():
        console.print(f"[red]Job file not found:[/red] {job_file}")
        raise typer.Exit(code=1)
    settings = get_settings()
    paths = settings.resolved_paths()
    lang = language or settings.language

    master = _load_master_or_exit(paths)
    engine = _keyword_engine(paths)
    renderer = HarvardRenderer(paths.templates)
    compiler = MiktexLatexCompiler(settings.latex)

    use_case = GenerateResume(
        master=master, engine=engine, renderer=renderer,
        generation=settings.generation, output_root=paths.output, compiler=compiler,
        answers=_answers(settings),
    )
    result = use_case.run(
        job_file.read_text(encoding="utf-8"),
        company=company, language=lang, job_source=str(job_file),
        compile_pdf=not no_pdf,
    )

    console.rule("[bold]Application package generated[/bold]")
    console.print(f"ATS match: [green]{result.match.match_percentage}%[/green]  "
                  f"(seniority: {result.analysis.seniority or 'n/a'})")
    console.print(f"Package: [cyan]{result.package_dir}[/cyan]\n")
    table = Table("Artifact", "File")
    for kind, path in result.files.items():
        table.add_row(kind, path.name)
    console.print(table)
    for warn in result.warnings:
        console.print(f"[yellow]! {warn}[/yellow]")


@app.command("find-jobs")
def find_jobs(
    keywords: str = typer.Option("", "--keywords", "-k",
                                 help="Comma-separated filter, e.g. 'data,python,sql'."),
    limit: int = typer.Option(15, "--limit", help="Max results to show."),
    save: int = typer.Option(0, "--save", help="Save the top N postings into jobs/."),
    include_senior: bool = typer.Option(False, "--include-senior",
                                        help="Also show senior/lead/principal roles."),
    all_locations: bool = typer.Option(False, "--all",
                                       help="Include non-remote postings too."),
) -> None:
    """OPTIONAL: discover jobs via public ATS APIs (config/job_sources.yaml).

    The manual flow (paste a JD into jobs/*.txt) works without this command.
    """
    from cvbuilder.infrastructure.jobsearch.providers import hydrate_postings
    from cvbuilder.infrastructure.jobsearch.search import (
        collect_postings, filter_postings, load_sources, rank_postings, save_posting,
    )

    settings = get_settings()
    paths = settings.resolved_paths()
    sources = load_sources(settings.root / "config" / "job_sources.yaml")
    if not sources:
        console.print("[red]No boards configured in config/job_sources.yaml[/red]")
        raise typer.Exit(code=1)

    master = _load_master_or_exit(paths)
    engine = _keyword_engine(paths)
    kw = [k for k in keywords.split(",") if k.strip()] if keywords else []

    boards = sum(len(s) for s in sources.values())
    console.print(f"[dim]Querying {boards} public board(s)…[/dim]")
    postings = collect_postings(
        sources, on_error=lambda msg: console.print(f"[yellow]! skipped {msg}[/yellow]")
    )
    filtered = filter_postings(
        postings, keywords=kw,
        remote_only=not all_locations, include_senior=include_senior,
    )
    # Rank on snippets, hydrate the top slice with full JDs, then re-rank so
    # the displayed match % reflects the full description.
    top = hydrate_postings(rank_postings(filtered, master, engine)[:limit])
    ranked = rank_postings(top, master, engine)

    console.rule(f"[bold]{len(ranked)} matching job(s)[/bold] "
                 f"(of {len(postings)} fetched)")
    table = Table("#", "Match", "Kw", "Title", "Company", "Location", "Salary")
    for i, p in enumerate(ranked, 1):
        table.add_row(str(i), f"{p.match_percentage}%", str(p.matched_count or 0),
                      p.title[:45], p.company,
                      p.location[:28] or "—", p.salary_text or "n/p")
    console.print(table)

    saved = []
    for p in ranked[: max(0, save)]:
        saved.append(save_posting(p, paths.jobs))
    for path in saved:
        console.print(f"[green]Saved:[/green] jobs/{path.name}")
    if saved:
        console.print("[dim]Next: python generate_resume.py jobs/<file> "
                      "--company <name>[/dim]")
    elif ranked:
        console.print("[dim]Tip: add --save N to write the top N into jobs/. "
                      "URLs are shown in saved files.[/dim]")


@app.command("init-profile")
def init_profile(
    source: Path = typer.Option(None, "--source",
                                help="Carpeta con los PDF de CV de la persona (default: resumes/originals)."),
    out: Path = typer.Option(None, "--out",
                             help="Directorio destino del Master DB (default: master_resume/)."),
    force: bool = typer.Option(False, "--force",
                               help="Sobrescribir un profile.yaml existente."),
) -> None:
    """Crear el esqueleto del Master DB de OTRA persona desde sus PDF de CV.

    Extrae contacto y texto de referencia automáticamente; la persona revisa y
    completa los YAML (nada se inventa). Luego: `cvbuilder validate`.
    """
    from cvbuilder.application.init_profile import ScaffoldError, scaffold_profile

    settings = get_settings()
    paths = settings.resolved_paths()
    source_dir = source or paths.originals
    target_dir = out or paths.master_resume
    taxonomy = paths.master_resume / "taxonomy" / "skills_ontology.yaml"

    try:
        result = scaffold_profile(source_dir, target_dir, taxonomy_source=taxonomy,
                                  force=force)
    except ScaffoldError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)

    console.rule("[bold]Master DB scaffold creado[/bold]")
    console.print(f"Destino: [cyan]{result.target}[/cyan]")
    console.print(f"PDF fuente leídos: {len(result.sources)}"
                  + (f" — nombre detectado: [bold]{result.name_guess}[/bold]"
                     if result.name_guess else ""))
    for name in result.files_written:
        console.print(f"  • {name}")
    console.print(
        "\n[bold]Siguientes pasos:[/bold]\n"
        "  1. Edita los YAML (busca los TODO) usando EXTRACTED_SOURCES.md como referencia.\n"
        "  2. Ajusta config/application_answers.yaml (salario, ciudad, autorización).\n"
        "  3. Verifica con: [cyan]python -m cvbuilder.interface.cli validate[/cyan]\n"
        "  4. Genera: [cyan]python generate_resume.py jobs/oferta.txt[/cyan]"
    )


@app.command("web")
def web(
    port: int = typer.Option(8765, "--port", help="Puerto local."),
    no_browser: bool = typer.Option(False, "--no-browser",
                                    help="No abrir el navegador automáticamente."),
) -> None:
    """Interfaz web local: pega una oferta y descarga el paquete generado."""
    from cvbuilder.interface.web import serve

    serve(port=port, open_browser=not no_browser)


@app.command("autofill")
def autofill(
    url: str = typer.Argument(..., help="Application page URL."),
    resume: Path = typer.Option(None, "--resume", help="Resume PDF to upload (else newest generated)."),
    headless: bool = typer.Option(False, "--headless", help="Run without a visible window (no manual submit)."),
) -> None:
    """Open an application page and autofill it from your profile. Never submits."""
    from cvbuilder.browser.autofill import AutofillEngine

    settings = get_settings()
    paths = settings.resolved_paths()
    master = _load_master_or_exit(paths)
    profile = build_application_profile(master, _answers(settings), settings.language)

    resume_path = resume
    if resume_path is None:
        pdfs = sorted(paths.output.glob("*/resume.pdf"), key=lambda p: p.stat().st_mtime)
        resume_path = pdfs[-1] if pdfs else None
        if resume_path:
            console.print(
                f"[yellow]Using the most recent generated resume:[/yellow] "
                f"{resume_path.parent.name}\n"
                "[yellow]Make sure it was generated for THIS job "
                "(or pass --resume explicitly).[/yellow]"
            )
    elif resume_path:
        console.print(f"[dim]Resume to upload:[/dim] {resume_path}")
    if resume_path is None:
        console.print("[yellow]No resume PDF found — run `generate` first, or pass --resume.[/yellow]")

    console.print("[bold]Autofill starting[/bold] — I will fill fields but "
                  "[red]never submit[/red]. Review everything and submit yourself.")
    engine = AutofillEngine(
        user_data_dir=settings.root / "config" / ".browser_profile", headless=headless,
    )
    report = engine.run(url, profile, resume_path)
    console.rule("[bold]Autofill report[/bold]")
    console.print(report.summary())
    if report.filled:
        console.print("Filled: " + ", ".join(f"{k}" for k, _ in report.filled))
    for note in report.notes:
        console.print(f"[dim]{note}[/dim]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
