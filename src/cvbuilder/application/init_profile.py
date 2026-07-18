"""Scaffold a new person's Master Career Database from their resume PDFs.

Honest by design: automatic extraction drafts the contact fields and dumps the
full text of every source resume for reference, but the structured career data
(experiences, bullets, skills) must be reviewed and completed by the human —
the tool never guesses facts into the database.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cvbuilder.infrastructure.pdf.extractor import PyMuPdfExtractor

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\w)(\+?\d[\d\s\-().]{6,}\d)(?!\w)")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/[^\s•|,]+", re.I)
_URL_RE = re.compile(
    r"(?:https?://)?[a-z0-9][a-z0-9.-]*\.(?:com|net|io|org|app|dev|me)(?:/[^\s•|,]*)?", re.I
)


class ScaffoldError(RuntimeError):
    """Raised when the target already holds a profile and force is not set."""


@dataclass
class ScaffoldResult:
    target: Path
    sources: list[Path] = field(default_factory=list)
    name_guess: str | None = None
    email_guess: str | None = None
    files_written: list[str] = field(default_factory=list)
    backup_dir: Path | None = None  # where the previous master was preserved


def _guess_contact(texts: list[str]) -> dict[str, str | None]:
    joined = "\n".join(texts)
    first_lines = [ln.strip() for t in texts for ln in t.splitlines()[:3] if ln.strip()]
    email = _EMAIL_RE.search(joined)
    phone = _PHONE_RE.search(joined)
    linkedin = _LINKEDIN_RE.search(joined)
    urls = [u for u in _URL_RE.findall(joined) if "linkedin.com" not in u.lower()]
    return {
        "name": first_lines[0] if first_lines else None,
        "email": email.group(0) if email else None,
        "phone": phone.group(0).strip() if phone else None,
        "linkedin": linkedin.group(0) if linkedin else None,
        "website": urls[0] if urls else None,
    }


def scaffold_profile(
    source_dir: Path,
    target_dir: Path,
    taxonomy_source: Path | None = None,
    force: bool = False,
    pdfs: list[Path] | None = None,
) -> ScaffoldResult:
    """Create a Master DB skeleton in ``target_dir``.

    Sources come from ``pdfs`` when given (e.g. web uploads), otherwise every
    PDF in ``source_dir``. When ``force`` replaces an existing profile, the
    previous master is preserved in a timestamped sibling backup directory —
    authored career data must never be destroyed silently.
    """
    backup_dir: Path | None = None
    if (target_dir / "profile.yaml").exists():
        if not force:
            raise ScaffoldError(
                f"{target_dir} ya contiene un profile.yaml — usa --force para "
                "sobrescribir o apunta --out a un directorio nuevo."
            )
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = target_dir.with_name(f"{target_dir.name}-backup-{stamp}")
        shutil.copytree(target_dir, backup_dir)
    if pdfs is None:
        pdfs = sorted(source_dir.glob("*.pdf")) if source_dir.exists() else []

    extractor = PyMuPdfExtractor()
    texts: list[str] = []
    extracted_dump: list[str] = []
    for pdf in pdfs:
        doc = extractor.extract(pdf)
        texts.append(doc.raw_text)
        extracted_dump.append(f"\n\n{'=' * 70}\nFUENTE: {pdf.name}\n{'=' * 70}\n{doc.raw_text}")

    guess = _guess_contact(texts) if texts else {
        "name": None, "email": None, "phone": None, "linkedin": None, "website": None,
    }

    target_dir.mkdir(parents=True, exist_ok=True)
    result = ScaffoldResult(target=target_dir, sources=pdfs,
                            name_guess=guess["name"], email_guess=guess["email"],
                            backup_dir=backup_dir)

    def write(name: str, content: str) -> None:
        (target_dir / name).write_text(content, encoding="utf-8")
        result.files_written.append(name)

    links = []
    if guess["linkedin"]:
        links.append(f"  LinkedIn: {guess['linkedin']}")
    if guess["website"]:
        links.append(f"  Portfolio: {guess['website']}")
    links_block = "links:\n" + "\n".join(links) if links else "links: {}"

    write("profile.yaml", f"""# Perfil personal — REVISA cada campo extraído automáticamente.
name: {guess['name'] or 'TODO Nombre Completo'}
title:
  en: TODO Professional Title
  es: TODO Título profesional
location: TODO País/Ciudad
email: {guess['email'] or 'TODO@email.com'}
phone: "{guess['phone'] or 'TODO'}"
{links_block}
summary:
  en: >-
    TODO: Write a 3-4 line professional summary in English. Use only true
    facts from your career. See EXTRACTED_SOURCES.md for your resume text.
""")

    write("experiences.yaml", """# Experiencia laboral — una entrada por puesto. Cada bullet DEBE ser verdad.
# Copia el texto real desde EXTRACTED_SOURCES.md y estructúralo así:
- id: exp-example            # id único, minúsculas con guiones
  company: TODO Empresa
  role:
    en: TODO Role in English
  industry: TODO
  start_date: "2022-01"      # AAAA-MM
  end_date: Present          # AAAA-MM o Present
  location: TODO Ciudad, País
  job_families: [software-development]
  related_projects: []
  bullets:
    - id: exp-example-b1
      text:
        en: TODO real achievement or responsibility, ideally with a true metric.
      skills: [TODO Skill]
      technologies: [TODO Tech]
      keywords: [todo keyword]
""")

    write("projects.yaml", "# Proyectos (opcional) — misma estructura que experiences.bullets.\n[]\n")
    write("skills.yaml", """# Habilidades — los aliases mejoran el match con las ofertas (ATS).
- id: skill-example
  name: TODO Skill
  category: Languages          # agrupa como quieras: Languages, Tools, Practices…
  aliases: []
  proficiency: Intermediate
""")
    write("certifications.yaml", """# Certificaciones — status: obtained | in_progress | in_preparation
[]
""")
    write("awards.yaml", "[]\n")
    write("education.yaml", """- id: edu-example
  degree:
    en: TODO Degree name
  institution: TODO University
  start_date: "2018-01"
  end_date: "2022-12"
  status: completed            # completed | in_progress
""")
    write("languages.yaml", """- name: Spanish
  proficiency: Native
- name: English
  proficiency: TODO
""")

    if extracted_dump:
        write("EXTRACTED_SOURCES.md",
              "# Texto extraído de tus CV originales (material de referencia "
              "para completar los YAML — bórralo cuando termines)\n"
              + "".join(extracted_dump))

    # The skills ontology is generic vocabulary (not personal data): reuse it.
    taxonomy_dir = target_dir / "taxonomy"
    taxonomy_dir.mkdir(exist_ok=True)
    destination = taxonomy_dir / "skills_ontology.yaml"
    if taxonomy_source and taxonomy_source.exists():
        # Re-profiling in place: source and destination may be the same file.
        if taxonomy_source.resolve() != destination.resolve():
            shutil.copyfile(taxonomy_source, destination)
        result.files_written.append("taxonomy/skills_ontology.yaml")

    return result
