#!/usr/bin/env python
"""One-command entrypoint:  python generate_resume.py <job.txt> [--company X] [--lang en]

Thin wrapper around the cvbuilder `generate` command so the documented
workflow works without installing the package. Adds ``src`` to the path when
run from a source checkout.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if _SRC.exists() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from cvbuilder.interface.cli import app  # noqa: E402


def main() -> None:
    # Default subcommand to `generate` so `python generate_resume.py job.txt` works.
    known = {cmd.name for cmd in app.registered_commands if cmd.name}
    argv = sys.argv[1:]
    if argv and not argv[0].startswith("-") and argv[0] not in known:
        argv = ["generate", *argv]
    app(args=argv)


if __name__ == "__main__":
    main()
