"""Ports (interfaces) that the application layer depends on.

Infrastructure adapters implement these Protocols; the application layer never
imports concrete adapters directly (dependency inversion).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from cvbuilder.domain.entities import MasterResume


@runtime_checkable
class MasterRepository(Protocol):
    """Loads the Master Career Database from persistent storage."""

    def load(self) -> MasterResume: ...


@runtime_checkable
class PdfCompiler(Protocol):
    """Compiles a LaTeX source file into a PDF."""

    def compile(self, tex_path: Path, out_dir: Path) -> Path:
        """Compile ``tex_path`` and return the path to the produced PDF."""
        ...

    def available(self) -> bool:
        """Whether the compiler toolchain is usable on this machine."""
        ...


@runtime_checkable
class TextProvider(Protocol):
    """Produces resume-ready prose from real content.

    The default implementation is deterministic and never invents facts; a
    future LLM-backed provider can implement the same interface.
    """

    def reword(self, text: str, keywords: list[str]) -> str:
        """Return a polished version of ``text`` surfacing true ``keywords``."""
        ...
