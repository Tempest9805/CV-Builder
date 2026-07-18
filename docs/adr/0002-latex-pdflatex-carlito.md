# ADR 0002 — PDF via MiKTeX pdflatex + Carlito

**Status:** Accepted (supersedes the initial Tectonic proposal)

## Context
The Harvard template must be recreated in LaTeX with high visual fidelity to the
Word original (Calibri font). The user installed **MiKTeX + TeXStudio**.
XeLaTeX would allow system fonts, but on Windows XeTeX resolves fonts through the
OS font list, and Carlito is shipped only inside MiKTeX's texmf tree — so
`\setmainfont{Carlito}` fails unless the font is installed at the OS level.

## Decision
Default to **`pdflatex`** with the **`carlito`** package, which bundles the
Carlito font (a metric-compatible Calibri clone). Identical visual result, no
system-font dependency. The compiler adapter auto-detects the MiKTeX `bin/x64`
directory and passes `--enable-installer` so missing packages install
non-interactively. `xelatex`/`lualatex` remain selectable via config.

Python-supplied typographic Unicode (`•`, `·`, `–`) is normalized to LaTeX
macros in the renderer so output compiles under pdflatex as well as xelatex.

## Consequences
- Reliable single-command PDF builds on the user's machine (verified).
- The generated `.tex` stays clean and editable/previewable in TeXStudio.
- Reproducible without depending on OS-installed fonts.
