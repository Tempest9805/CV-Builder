"""Local web UI — paste a Job Description, download the tailored package.

Stdlib-only (http.server): no new dependencies, binds to 127.0.0.1 only.
The browser page POSTs the JD to /api/generate, which runs the exact same
GenerateResume use case as the CLI; packages land in output/ as always and
every artifact is downloadable from the page.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import shutil
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cvbuilder.application.application_profile import build_application_profile, load_answers
from cvbuilder.application.generate import GenerateResume
from cvbuilder.config import Settings, get_settings
from cvbuilder.infrastructure.keywords.engine import KeywordEngine
from cvbuilder.infrastructure.latex.compiler import MiktexLatexCompiler
from cvbuilder.infrastructure.latex.renderer import HarvardRenderer
from cvbuilder.infrastructure.repository import MasterDataError, YamlMasterRepository

_SAFE_NAME = re.compile(r"^[\w.\- ()]+$")


class WebApp:
    """Request-independent core so handlers stay thin and testable."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._paths = settings.resolved_paths()
        self.page_path = self._paths.templates / "web" / "index.html"
        # Injectable seams (tests replace these to avoid network/real profile).
        from cvbuilder.infrastructure.jobsearch.search import collect_postings
        self._collect = collect_postings
        self.browser_profile_dir = settings.root / "config" / ".browser_profile"

    # ---- use case wiring -------------------------------------------------
    def _use_case(self) -> GenerateResume:
        master = YamlMasterRepository(self._paths.master_resume).load()
        engine = KeywordEngine(
            self._paths.master_resume / "taxonomy" / "skills_ontology.yaml"
        )
        return GenerateResume(
            master=master,
            engine=engine,
            renderer=HarvardRenderer(self._paths.templates),
            generation=self._settings.generation,
            output_root=self._paths.output,
            compiler=MiktexLatexCompiler(self._settings.latex),
            answers=load_answers(self._settings.root / "config" / "application_answers.yaml"),
        )

    # ---- API operations ---------------------------------------------------
    def generate(self, payload: dict) -> dict:
        jd_text = (payload.get("jd_text") or "").strip()
        if len(jd_text) < 40:
            raise ValueError("La descripción del puesto es demasiado corta.")
        company = (payload.get("company") or "").strip() or None
        language = payload.get("language") or self._settings.language
        compile_pdf = payload.get("pdf", True)

        # Persist the pasted JD so the run is reproducible from jobs/.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        jd_file = self._paths.jobs / f"web-{stamp}.txt"
        jd_file.parent.mkdir(parents=True, exist_ok=True)
        jd_file.write_text(jd_text, encoding="utf-8")

        result = self._use_case().run(
            jd_text, company=company, language=language,
            job_source=str(jd_file), compile_pdf=compile_pdf,
        )
        package = result.package_dir.name
        return {
            "package": package,
            "match_percentage": result.match.match_percentage,
            "seniority": result.analysis.seniority,
            "family": result.analysis.family,
            "matched_keywords": result.match.matched_keywords,
            "missing_keywords": result.match.missing_keywords,
            "ats_passed": result.ats_report.passed if result.ats_report else None,
            "warnings": result.warnings,
            "files": {kind: f"/files/{package}/{path.name}"
                      for kind, path in result.files.items()},
        }

    def history(self) -> list[dict]:
        entries: list[dict] = []
        for manifest_path in sorted(self._paths.output.glob("*/manifest.json"),
                                    reverse=True):
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            package = manifest_path.parent.name
            entries.append({
                "package": package,
                "target": data.get("target"),
                "generated_at": data.get("generated_at"),
                "match_percentage": data.get("ats_match_percentage"),
                "ats_passed": data.get("ats_parse_passed"),
                "files": {kind: f"/files/{package}/{name}"
                          for kind, name in (data.get("files") or {}).items()},
            })
        return entries

    def profile_summary(self) -> dict:
        """Who the active Master DB belongs to (for display in the UI)."""
        try:
            master = YamlMasterRepository(self._paths.master_resume).load()
        except MasterDataError as exc:
            return {"ok": False, "error": str(exc)}
        return {
            "ok": True,
            "name": master.profile.name,
            "title": master.profile.title.get(self._settings.language),
            "email": master.profile.email,
            "experiences": len(master.experiences),
            "skills": len(master.skills),
            "needs_review": master.profile.name.startswith("TODO"),
        }

    def init_profile(self, payload: dict) -> dict:
        """Scaffold a new person's Master DB from uploaded resume PDFs."""
        from cvbuilder.application.init_profile import ScaffoldError, scaffold_profile

        files = payload.get("files") or []
        if not files:
            raise ValueError("Sube al menos un PDF de CV.")

        # Persist uploads as read-only source material in resumes/originals/.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        originals = self._paths.originals
        originals.mkdir(parents=True, exist_ok=True)
        saved: list[Path] = []
        for i, item in enumerate(files):
            raw_name = str(item.get("name") or f"cv-{i}.pdf")
            safe = re.sub(r"[^\w.\- ]", "_", raw_name)
            if not safe.lower().endswith(".pdf"):
                raise ValueError(f"Solo se aceptan PDF: {raw_name}")
            try:
                data = base64.b64decode(item.get("data") or "", validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError(f"Archivo inválido: {raw_name}") from exc
            if not data.startswith(b"%PDF"):
                raise ValueError(f"{raw_name} no parece un PDF válido.")
            path = originals / f"upload-{stamp}-{safe}"
            path.write_bytes(data)
            saved.append(path)

        taxonomy = self._paths.master_resume / "taxonomy" / "skills_ontology.yaml"
        try:
            result = scaffold_profile(
                source_dir=originals,
                target_dir=self._paths.master_resume,
                taxonomy_source=taxonomy if taxonomy.exists() else None,
                force=bool(payload.get("force")),
                pdfs=saved,
            )
        except ScaffoldError as exc:
            return {"needs_force": True, "error": str(exc)}

        return {
            "ok": True,
            "name_guess": result.name_guess,
            "email_guess": result.email_guess,
            "files_written": result.files_written,
            "backup_dir": result.backup_dir.name if result.backup_dir else None,
            "uploaded": [p.name for p in saved],
            "master_dir": str(result.target),
        }

    def find_jobs(self, payload: dict) -> dict:
        """Discover postings via public ATS APIs and rank them vs the master."""
        from cvbuilder.infrastructure.jobsearch.providers import hydrate_postings
        from cvbuilder.infrastructure.jobsearch.search import (
            filter_postings, load_sources, rank_postings,
        )

        sources = load_sources(self._settings.root / "config" / "job_sources.yaml")
        if not sources:
            raise ValueError("No hay bolsas configuradas en config/job_sources.yaml")
        master = YamlMasterRepository(self._paths.master_resume).load()
        engine = KeywordEngine(
            self._paths.master_resume / "taxonomy" / "skills_ontology.yaml"
        )
        keywords = [k for k in str(payload.get("keywords") or "").split(",") if k.strip()]
        errors: list[str] = []
        postings = self._collect(sources, on_error=lambda m: errors.append(m))
        filtered = filter_postings(
            postings,
            keywords=keywords,
            remote_only=not payload.get("all_locations"),
            include_senior=bool(payload.get("include_senior")),
        )
        limit = int(payload.get("limit") or 15)
        # Rank on snippets, hydrate the top slice, re-rank on full JDs.
        top = hydrate_postings(rank_postings(filtered, master, engine)[:limit])
        ranked = rank_postings(top, master, engine)
        return {
            "total_fetched": len(postings),
            "skipped_boards": errors,
            "results": [{
                "title": p.title, "company": p.company, "location": p.location,
                "url": p.url, "remote": p.remote,
                "salary": p.salary_text,
                "match": p.match_percentage, "kw": p.matched_count,
                "description": p.description,
            } for p in ranked],
        }

    def autofill(self, payload: dict) -> dict:
        """Open the application URL in a real browser and fill it (no submit).

        Filling happens in a worker thread; the HTTP response returns as soon
        as the fields are filled while the browser stays open for the human to
        review and submit. The thread cleans up when the window is closed.
        """
        import queue
        import threading

        url = str(payload.get("url") or "").strip()
        if not url.startswith(("http://", "https://", "file://")):
            raise ValueError("URL inválida — debe empezar con http(s)://")

        try:
            from cvbuilder.browser.autofill import AutofillEngine
        except ImportError as exc:
            raise ValueError(
                "Playwright no está instalado: pip install -e '.[autofill]' "
                "&& python -m playwright install chromium"
            ) from exc

        master = YamlMasterRepository(self._paths.master_resume).load()
        answers = load_answers(self._settings.root / "config" / "application_answers.yaml")
        profile = build_application_profile(master, answers, self._settings.language)

        resume_path: Path | None = None
        package = str(payload.get("package") or "")
        if package:
            candidate = self.resolve_file(package, "resume.pdf")
            resume_path = candidate
        if resume_path is None:
            pdfs = sorted(self._paths.output.glob("*/resume.pdf"),
                          key=lambda p: p.stat().st_mtime)
            resume_path = pdfs[-1] if pdfs else None

        headless = bool(payload.get("headless"))
        engine = AutofillEngine(
            user_data_dir=self.browser_profile_dir, headless=headless,
        )
        outcome: queue.Queue = queue.Queue()

        def worker() -> None:
            try:
                engine.run(url, profile, resume_path,
                           wait="none" if headless else "window",
                           on_filled=lambda rep: outcome.put(rep))
            except Exception as exc:  # noqa: BLE001 — surface to the UI
                outcome.put(exc)

        threading.Thread(target=worker, daemon=True).start()
        try:
            result = outcome.get(timeout=120)
        except queue.Empty as exc:
            raise ValueError("La página tardó demasiado en cargar/llenarse.") from exc
        if isinstance(result, Exception):
            raise ValueError(f"Autofill falló: {result}")
        return {
            "ok": True,
            "ats": result.ats,
            "filled": [logical for logical, _ in result.filled],
            "resume_uploaded": result.resume_uploaded,
            "unmatched_fields": result.unmatched_fields,
            "resume_used": resume_path.parent.name if resume_path else None,
            "note": "El navegador quedó abierto: revisa cada campo y envía tú. "
                    "Nunca se envía automáticamente.",
        }

    def _package_dir(self, package: str) -> Path | None:
        """Validated package directory inside output/ (or None)."""
        if not _SAFE_NAME.match(package):
            return None
        candidate = (self._paths.output / package).resolve()
        output_root = self._paths.output.resolve()
        if candidate.parent != output_root or not candidate.is_dir():
            return None
        # Only treat real generated packages (with a manifest) as deletable.
        if not (candidate / "manifest.json").exists():
            return None
        return candidate

    def delete_package(self, package: str) -> bool:
        """Delete one generated package from output/. Scoped and validated."""
        target = self._package_dir(package)
        if target is None:
            return False
        shutil.rmtree(target)
        return True

    def delete_all_packages(self) -> int:
        """Delete every generated package (manifest-bearing dirs) in output/."""
        count = 0
        for manifest in list(self._paths.output.glob("*/manifest.json")):
            if self.delete_package(manifest.parent.name):
                count += 1
        return count

    def resolve_file(self, package: str, name: str) -> Path | None:
        """Safe path resolution for downloads (no traversal outside output/)."""
        if not (_SAFE_NAME.match(package) and _SAFE_NAME.match(name)):
            return None
        candidate = (self._paths.output / package / name).resolve()
        output_root = self._paths.output.resolve()
        if output_root not in candidate.parents or not candidate.is_file():
            return None
        return candidate


_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".tex": "text/plain; charset=utf-8",
    ".docx": ("application/vnd.openxmlformats-officedocument"
              ".wordprocessingml.document"),
}


def make_handler(app: WebApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        # ---- helpers -----------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str,
                  download_name: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if download_name:
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{download_name}"')
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, data: object) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def log_message(self, fmt: str, *args: object) -> None:  # quiet console
            pass

        # ---- routes ------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802 (http.server API)
            if self.path in ("/", "/index.html"):
                try:
                    body = app.page_path.read_bytes()
                except OSError:
                    self._send_json(500, {"error": "index.html no encontrado"})
                    return
                self._send(200, body, "text/html; charset=utf-8")
            elif self.path == "/api/history":
                self._send_json(200, app.history())
            elif self.path == "/api/profile":
                self._send_json(200, app.profile_summary())
            elif self.path.startswith("/files/"):
                parts = self.path.split("/", 3)[1:]  # ['files', pkg, name]
                if len(parts) != 3:
                    self._send_json(404, {"error": "no encontrado"})
                    return
                resolved = app.resolve_file(parts[1], parts[2])
                if resolved is None:
                    self._send_json(404, {"error": "no encontrado"})
                    return
                media = _MEDIA_TYPES.get(resolved.suffix.lower(),
                                         "application/octet-stream")
                inline = resolved.suffix.lower() in (".pdf", ".json")
                self._send(200, resolved.read_bytes(), media,
                           download_name=None if inline else resolved.name)
            else:
                self._send_json(404, {"error": "no encontrado"})

        def _read_payload(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length) or b"{}")

        def do_POST(self) -> None:  # noqa: N802
            try:
                if self.path == "/api/generate":
                    self._send_json(200, app.generate(self._read_payload()))
                elif self.path == "/api/init-profile":
                    self._send_json(200, app.init_profile(self._read_payload()))
                elif self.path == "/api/find-jobs":
                    self._send_json(200, app.find_jobs(self._read_payload()))
                elif self.path == "/api/autofill":
                    self._send_json(200, app.autofill(self._read_payload()))
                elif self.path == "/api/history/delete":
                    payload = self._read_payload()
                    if payload.get("all"):
                        deleted = app.delete_all_packages()
                        self._send_json(200, {"deleted": deleted})
                    else:
                        package = str(payload.get("package") or "")
                        if app.delete_package(package):
                            self._send_json(200, {"deleted": 1})
                        else:
                            self._send_json(404, {"error": "paquete no encontrado"})
                else:
                    self._send_json(404, {"error": "no encontrado"})
            except (ValueError, MasterDataError) as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001 — surface to the UI
                self._send_json(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8765,
          open_browser: bool = True) -> None:
    """Start the local web UI (blocks until Ctrl+C)."""
    app = WebApp(get_settings())
    server = ThreadingHTTPServer((host, port), make_handler(app))
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"cv-builder web: {url}  (Ctrl+C para salir)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
