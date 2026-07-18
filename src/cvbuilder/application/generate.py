"""Use case: generate a complete application package from a Job Description.

Deterministic and honesty-checked: after building the targeted view, every
rendered bullet is verified to trace back to a real Master DB bullet id. If any
does not, generation aborts — the system can never emit fabricated content.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cvbuilder.application.analyze_jd import analyze_job
from cvbuilder.application.application_profile import build_application_profile
from cvbuilder.application.resume_view import ResumeView, build_targeted_view
from cvbuilder.config import GenerationSettings
from cvbuilder.domain.analysis import JobAnalysis, MatchResult
from cvbuilder.domain.entities import MasterResume
from cvbuilder.domain.ports import PdfCompiler
from cvbuilder.infrastructure.ats.parse_check import AtsParseSimulator, AtsReport
from cvbuilder.infrastructure.export.docx_exporter import export_docx
from cvbuilder.infrastructure.export.text_exporters import to_json, to_markdown, to_plain_text
from cvbuilder.infrastructure.keywords.engine import KeywordEngine
from cvbuilder.infrastructure.latex.compiler import LatexCompileError
from cvbuilder.infrastructure.latex.renderer import HarvardRenderer


class HonestyError(RuntimeError):
    """Raised if a generated resume contains content with no Master DB source."""


@dataclass
class GenerationResult:
    package_dir: Path
    analysis: JobAnalysis
    match: MatchResult
    view: ResumeView
    files: dict[str, Path] = field(default_factory=dict)
    pdf: Path | None = None
    ats_report: AtsReport | None = None
    warnings: list[str] = field(default_factory=list)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "job"


class GenerateResume:
    def __init__(
        self,
        master: MasterResume,
        engine: KeywordEngine,
        renderer: HarvardRenderer,
        generation: GenerationSettings,
        output_root: Path,
        compiler: PdfCompiler | None = None,
        answers: dict | None = None,
    ) -> None:
        self._master = master
        self._engine = engine
        self._renderer = renderer
        self._generation = generation
        self._output_root = output_root
        self._compiler = compiler
        self._answers = answers or {}
        self._valid_source_ids = self._collect_source_ids(master)

    @staticmethod
    def _collect_source_ids(master: MasterResume) -> set[str]:
        ids = {b.id for e in master.experiences for b in e.bullets}
        ids |= {b.id for p in master.projects for b in p.bullets}
        return ids

    def _assert_honest(self, view: ResumeView) -> None:
        fabricated = view.source_ids() - self._valid_source_ids
        if fabricated:
            raise HonestyError(
                f"generated resume references unknown bullet ids: {sorted(fabricated)}"
            )

    def run(
        self,
        jd_text: str,
        *,
        company: str | None = None,
        language: str = "en",
        job_source: str | None = None,
        compile_pdf: bool = True,
    ) -> GenerationResult:
        analysis, match = analyze_job(jd_text, self._master, self._engine)
        view = build_targeted_view(
            self._master, match, language, self._generation,
            family=analysis.family,
            relevance_terms=self._engine.surface_relevance(match.matched_keywords),
        )
        self._assert_honest(view)

        low_signal_warning: str | None = None
        if len(analysis.all_keywords) < 5:
            low_signal_warning = (
                f"Solo {len(analysis.all_keywords)} keyword(s) técnicas detectadas en la "
                "oferta — el % de match puede no ser representativo y la adaptación "
                "del CV es limitada. Revisa el resultado con más atención."
            )

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        label = company or analysis.company or (Path(job_source).stem if job_source else "job")
        package_dir = self._output_root / f"{stamp}-{_slugify(label)}"
        package_dir.mkdir(parents=True, exist_ok=True)

        files: dict[str, Path] = {}
        tex = self._renderer.render(view)
        files["tex"] = self._write(package_dir / "resume.tex", tex)
        files["markdown"] = self._write(package_dir / "resume.md", to_markdown(view))
        files["text"] = self._write(package_dir / "resume.txt", to_plain_text(view))
        files["json"] = self._write(package_dir / "resume.json", to_json(view))
        files["docx"] = export_docx(view, package_dir / "resume.docx")
        files["analysis"] = self._write(
            package_dir / "analysis.json",
            json.dumps(
                {"analysis": analysis.model_dump(), "match": match.model_dump()},
                indent=2, ensure_ascii=False,
            ),
        )
        # Autofill profile for this application (contact + preferences + answers).
        profile = build_application_profile(self._master, self._answers, language)
        files["application_profile"] = self._write(
            package_dir / "application_profile.json",
            json.dumps(profile.model_dump(), indent=2, ensure_ascii=False),
        )

        warnings: list[str] = []
        if low_signal_warning:
            warnings.append(low_signal_warning)
        pdf: Path | None = None
        if compile_pdf and self._compiler and self._compiler.available():
            try:
                pdf = self._compiler.compile(files["tex"], package_dir)
                files["pdf"] = pdf
            except LatexCompileError as exc:
                warnings.append(f"PDF compilation failed: {exc}")
        elif compile_pdf:
            warnings.append("LaTeX engine unavailable — skipped PDF (other exports written).")

        # Verify the resume auto-fills correctly when an ATS parses it.
        simulator = AtsParseSimulator()
        ats_report = (simulator.check_pdf(pdf, self._master) if pdf
                      else simulator.check_text(to_plain_text(view), self._master))
        files["ats_report"] = self._write(
            package_dir / "ats_report.json",
            json.dumps(ats_report.to_dict(), indent=2, ensure_ascii=False),
        )
        if not ats_report.passed:
            warnings.append("ATS parse check flagged issues — see ats_report.json.")

        self._write(
            package_dir / "manifest.json",
            json.dumps(self._manifest(
                stamp, label, language, job_source, analysis, match, view, files,
                warnings, ats_report,
            ), indent=2, ensure_ascii=False),
        )
        return GenerationResult(
            package_dir=package_dir, analysis=analysis, match=match,
            view=view, files=files, pdf=pdf, ats_report=ats_report, warnings=warnings,
        )

    @staticmethod
    def _write(path: Path, content: str) -> Path:
        path.write_text(content, encoding="utf-8")
        return path

    @staticmethod
    def _manifest(stamp, label, language, job_source, analysis, match, view, files,
                  warnings, ats_report):
        return {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "stamp": stamp,
            "target": label,
            "language": language,
            "job_source": job_source,
            "seniority": analysis.seniority,
            "job_family": analysis.family,
            "ats_match_percentage": match.match_percentage,
            "ats_parse_passed": ats_report.passed,
            "matched_keywords": match.matched_keywords,
            "missing_keywords": match.missing_keywords,
            "source_bullet_ids": sorted(view.source_ids()),
            "files": {k: str(v.name) for k, v in files.items()},
            "warnings": warnings,
        }
