"""MiKTeX-backed LaTeX -> PDF compiler.

Auto-detects the MiKTeX ``bin/x64`` directory (overridable via settings), then
invokes the chosen engine directly with ``--enable-installer`` so missing
packages install non-interactively instead of popping a GUI dialog that would
hang an automated run. Runs two passes to resolve hyperref references.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from cvbuilder.config import LatexSettings


class LatexCompileError(RuntimeError):
    """Raised when LaTeX compilation fails or produces no PDF."""


def _candidate_bin_dirs() -> list[Path]:
    dirs: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64")
    dirs += [
        Path(r"C:\Program Files\MiKTeX\miktex\bin\x64"),
        Path(r"C:\Program Files\MiKTeX 2.9\miktex\bin\x64"),
    ]
    return dirs


class MiktexLatexCompiler:
    """Compiles ``.tex`` into ``.pdf`` using a locally installed MiKTeX."""

    def __init__(self, settings: LatexSettings) -> None:
        self._settings = settings
        self._bin_dir = self._resolve_bin_dir(settings.bin_dir)

    # ---- discovery ------------------------------------------------------
    def _resolve_bin_dir(self, override: Path | None) -> Path | None:
        if override and (override / f"{self._settings.engine}.exe").exists():
            return override
        for candidate in _candidate_bin_dirs():
            if (candidate / f"{self._settings.engine}.exe").exists():
                return candidate
        return None  # may still be on PATH

    def _engine_path(self) -> str | None:
        if self._bin_dir:
            exe = self._bin_dir / f"{self._settings.engine}.exe"
            if exe.exists():
                return str(exe)
        return shutil.which(self._settings.engine)

    def available(self) -> bool:
        return self._engine_path() is not None

    # ---- compilation ----------------------------------------------------
    def compile(self, tex_path: Path, out_dir: Path) -> Path:
        engine = self._engine_path()
        if engine is None:
            raise LatexCompileError(
                f"LaTeX engine '{self._settings.engine}' not found. "
                "Install MiKTeX or set latex.bin_dir in config/settings.yaml."
            )
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = out_dir / f"{tex_path.stem}.pdf"
        # Remove any PDF from a previous run: a failed compile must never be
        # reported as success just because a stale artifact exists.
        pdf_path.unlink(missing_ok=True)

        args = [engine]
        # --enable/disable-installer is a MiKTeX-only option; passing it to a
        # TeX Live pdflatex (e.g. on Linux/macOS via PATH) would abort the run.
        if "miktex" in engine.lower():
            args.append("--enable-installer" if self._settings.enable_installer
                        else "--disable-installer")
        args += [
            "--interaction=nonstopmode",
            "--halt-on-error",
            f"--output-directory={out_dir}",
            tex_path.name,
        ]

        last: subprocess.CompletedProcess[str] | None = None
        try:
            for _ in range(2):  # second pass resolves hyperref/labels
                last = subprocess.run(
                    args,
                    cwd=str(tex_path.parent),
                    capture_output=True,
                    text=True,
                    timeout=self._settings.timeout_seconds,
                )
                if last.returncode != 0:
                    break  # no point in a second pass after a hard failure
        except subprocess.TimeoutExpired as exc:
            raise LatexCompileError(
                f"LaTeX timed out after {self._settings.timeout_seconds}s on "
                f"{tex_path.name} (first run may download MiKTeX packages — "
                "retry or raise latex.timeout_seconds)."
            ) from exc

        if (last is None or last.returncode != 0) or not pdf_path.exists():
            log = self._read_log(out_dir, tex_path.stem) or (last.stdout if last else "")
            raise LatexCompileError(
                f"compilation failed for {tex_path.name} "
                f"(exit code {last.returncode if last else 'n/a'}).\n"
                f"--- log tail ---\n{log[-2000:]}"
            )
        return pdf_path

    @staticmethod
    def _read_log(out_dir: Path, stem: str) -> str:
        log_file = out_dir / f"{stem}.log"
        if log_file.exists():
            return log_file.read_text(encoding="utf-8", errors="ignore")
        return ""
