# ADR 0001 — Deterministic engine with a pluggable TextProvider

**Status:** Accepted

## Context
Resume rewriting, JD matching, and cover letters could be done with an LLM, but
the platform must run fully locally with no paid APIs, and must never fabricate
career facts. No local LLM (Ollama) is installed.

## Decision
The MVP uses a **deterministic** engine: rule/NLP keyword extraction, fuzzy
alias matching (rapidfuzz), and template-driven selection of real content.
Prose generation sits behind a `TextProvider` port (`domain/ports.py`) so a
future `OllamaProvider` can be added without touching the application layer.

## Consequences
- Fully offline, free, reproducible, and incapable of inventing facts.
- Resume "rewriting" is currently selection/reordering/trimming of authored
  bullets, not fluent paraphrasing — acceptable given the honesty requirement.
- The honesty invariant (every rendered bullet traces to a Master DB `source_id`)
  is enforced in `application/generate.py` and covered by tests.
