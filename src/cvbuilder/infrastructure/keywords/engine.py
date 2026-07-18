"""Deterministic Job-Description keyword engine.

No LLM, no network. Recognizes skills/technologies from a curated ontology
(plus the candidate's own master skills), classifies them required vs
preferred by the JD section they appear in, and matches them against the
Master Career Database to produce an honest ATS match report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from cvbuilder.domain.analysis import JobAnalysis, MatchResult, RankedItem
from cvbuilder.domain.entities import MasterResume

_PREFERRED_RE = re.compile(
    r"(preferred|nice[ -]?to[ -]?have|bonus|a plus|desired|good to have)", re.I
)
_REQUIRED_RE = re.compile(
    r"(requirement|required|must[ -]have|qualification|responsibilit|what you|"
    r"minimum|you have|we.re looking)", re.I
)
_SENIORITY = [
    ("Lead/Principal", re.compile(r"\b(lead|principal|staff|head of|architect)\b", re.I)),
    ("Senior", re.compile(r"\bsenior\b|\bsr\.?\b", re.I)),
    ("Junior", re.compile(r"\b(junior|jr\.?|entry[- ]level|graduate|intern)\b", re.I)),
    ("Mid", re.compile(r"\b(mid[- ]level|intermediate)\b", re.I)),
]
_SOFT_SKILLS = {
    "communication": "Communication",
    "teamwork": "Teamwork",
    "collaboration": "Collaboration",
    "leadership": "Leadership",
    "problem solving": "Problem solving",
    "problem-solving": "Problem solving",
    "adaptability": "Adaptability",
    "attention to detail": "Attention to detail",
    "time management": "Time management",
    "analytical": "Analytical thinking",
}
_FUZZY_THRESHOLD = 88


@dataclass
class _Term:
    canonical: str
    surface_forms: list[str]  # lowercased, includes canonical


def _boundary_search(term: str, text: str) -> bool:
    """Case-insensitive whole-token search that tolerates symbols like c#/.net.

    '-' and '&' count as word characters so short terms don't false-positive
    inside compounds: 'Go' must not match 'go-to', 'R' must not match 'R&D'.
    """
    pattern = r"(?<![a-z0-9&-])" + re.escape(term.lower()) + r"(?![a-z0-9&-])"
    return re.search(pattern, text) is not None


class KeywordEngine:
    def __init__(self, ontology_path: Path) -> None:
        self._terms = self._load_ontology(ontology_path)
        self._families = self._load_families(ontology_path.parent / "job_families.yaml")

    @staticmethod
    def _load_families(path: Path) -> dict[str, dict]:
        if not path.exists():
            return {}
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return {
            name: {
                "keywords": set(spec.get("keywords") or []),
                "title_hints": [h.strip().lower() for h in (spec.get("title_hints") or [])],
            }
            for name, spec in raw.items()
        }

    def detect_family(self, analysis: "JobAnalysis", jd_text: str = "") -> str | None:
        """Classify the posting into a job family (or None).

        Scores each family by detected-keyword overlap; an explicit title hint
        in the opening lines acts as a strong signal (worth 2 keywords).
        """
        if not self._families:
            return None
        head = jd_text[:300].lower()
        best: tuple[int, str] | None = None
        for name, spec in self._families.items():
            score = len(spec["keywords"] & set(analysis.all_keywords))
            if any(hint in head for hint in spec["title_hints"]):
                score += 2
            if score >= 2 and (best is None or score > best[0]):
                best = (score, name)
        return best[1] if best else None

    @staticmethod
    def _load_ontology(path: Path) -> list[_Term]:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        terms: list[_Term] = []
        for entry in raw:
            name = entry["name"]
            forms = {name.lower(), *(a.lower() for a in entry.get("aliases", []))}
            terms.append(_Term(canonical=name, surface_forms=sorted(forms)))
        return terms

    # ---- extraction ----------------------------------------------------
    def extract(self, jd_text: str) -> JobAnalysis:
        text = jd_text.lower()
        required: list[str] = []
        preferred: list[str] = []
        found: list[str] = []

        for term in self._terms:
            hit_form = next((f for f in term.surface_forms if _boundary_search(f, text)), None)
            if not hit_form:
                continue
            found.append(term.canonical)
            if self._in_preferred_region(hit_form, jd_text):
                preferred.append(term.canonical)
            else:
                required.append(term.canonical)

        soft = sorted({label for key, label in _SOFT_SKILLS.items()
                       if _boundary_search(key, text)})
        return JobAnalysis(
            seniority=self._detect_seniority(jd_text),
            required_keywords=required,
            preferred_keywords=preferred,
            all_keywords=found,
            soft_skills=soft,
        )

    @staticmethod
    def _in_preferred_region(surface: str, jd_text: str) -> bool:
        """A term is 'preferred' only if every occurrence sits after a
        preferred-header and no required-header reclaims it."""
        lines = jd_text.splitlines()
        bucket = "required"
        occurrences: list[str] = []
        for line in lines:
            if _PREFERRED_RE.search(line) and not _REQUIRED_RE.search(line):
                bucket = "preferred"
            elif _REQUIRED_RE.search(line):
                bucket = "required"
            if _boundary_search(surface, line.lower()):
                occurrences.append(bucket)
        return bool(occurrences) and all(b == "preferred" for b in occurrences)

    @staticmethod
    def _detect_seniority(jd_text: str) -> str | None:
        hits = [label for label, pattern in _SENIORITY if pattern.search(jd_text)]
        if not hits:
            return None
        # "Junior/entry-level" postings routinely mention senior colleagues
        # ("escalate to senior engineers") — an explicit junior marker wins.
        if "Junior" in hits:
            return "Junior"
        return hits[0]

    def surface_relevance(self, matched: list[str]) -> set[str]:
        """Expand matched canonical keywords to every surface form (aliases).

        Bullet tags and skill names are authored in natural wording
        ('Collaboration', 'user support'); expanding via the ontology lets the
        view builder recognize them as relevant without exact-name luck.
        """
        forms: set[str] = set()
        for canonical in matched:
            forms.add(canonical.lower())
            term = next((t for t in self._terms if t.canonical == canonical), None)
            if term:
                forms.update(term.surface_forms)
        return forms

    # ---- matching ------------------------------------------------------
    def match(self, analysis: JobAnalysis, master: MasterResume) -> MatchResult:
        vocab = self._candidate_vocab(master)
        matched: list[str] = []
        missing: list[str] = []
        for canonical in analysis.all_keywords:
            term = next((t for t in self._terms if t.canonical == canonical), None)
            forms = term.surface_forms if term else [canonical.lower()]
            if self._forms_in_vocab(forms, vocab):
                matched.append(canonical)
            else:
                missing.append(canonical)

        pct = self._weighted_match(analysis, set(matched))
        ranked_exp = self._rank_experiences(analysis, master)
        ranked_proj = self._rank_projects(analysis, master)
        recs = self._recommendations(matched, missing, ranked_exp)
        return MatchResult(
            match_percentage=pct,
            matched_keywords=matched,
            missing_keywords=missing,
            ranked_experiences=ranked_exp,
            ranked_projects=ranked_proj,
            recommendations=recs,
        )

    @staticmethod
    def _candidate_vocab(master: MasterResume) -> set[str]:
        vocab: set[str] = set()
        for skill in master.skills:
            vocab |= skill.surface_forms()
        for exp in master.experiences:
            vocab |= exp.all_tags()
        for proj in master.projects:
            vocab |= proj.all_tags()
        return vocab

    @staticmethod
    def _forms_in_vocab(forms: list[str], vocab: set[str]) -> bool:
        for form in forms:
            if form in vocab:
                return True
            for candidate in vocab:
                if fuzz.ratio(form, candidate) >= _FUZZY_THRESHOLD:
                    return True
        return False

    @staticmethod
    def _weighted_match(analysis: JobAnalysis, matched: set[str]) -> float:
        req = set(analysis.required_keywords)
        pref = set(analysis.preferred_keywords)
        denom = len(req) * 1.0 + len(pref) * 0.5
        if denom == 0:
            total = set(analysis.all_keywords)
            if not total:
                return 0.0
            return round(100 * len(matched & total) / len(total), 1)
        num = len(matched & req) * 1.0 + len(matched & pref) * 0.5
        return round(100 * num / denom, 1)

    def _rank_experiences(self, analysis: JobAnalysis, master: MasterResume) -> list[RankedItem]:
        items: list[RankedItem] = []
        for exp in master.experiences:
            hits = self._matched_against_tags(analysis, exp.all_tags())
            items.append(RankedItem(
                id=exp.id,
                label=f"{exp.role.get('en')} — {exp.company}",
                score=float(len(hits)),
                matched_keywords=hits,
            ))
        items.sort(key=lambda i: i.score, reverse=True)
        return items

    def _rank_projects(self, analysis: JobAnalysis, master: MasterResume) -> list[RankedItem]:
        items: list[RankedItem] = []
        for proj in master.projects:
            hits = self._matched_against_tags(analysis, proj.all_tags())
            items.append(RankedItem(
                id=proj.id, label=proj.name, score=float(len(hits)), matched_keywords=hits,
            ))
        items.sort(key=lambda i: i.score, reverse=True)
        return items

    def _matched_against_tags(self, analysis: JobAnalysis, tags: set[str]) -> list[str]:
        hits: list[str] = []
        for canonical in analysis.all_keywords:
            term = next((t for t in self._terms if t.canonical == canonical), None)
            forms = term.surface_forms if term else [canonical.lower()]
            if self._forms_in_vocab(forms, tags):
                hits.append(canonical)
        return hits

    @staticmethod
    def _recommendations(
        matched: list[str], missing: list[str], ranked_exp: list[RankedItem]
    ) -> list[str]:
        recs: list[str] = []
        if ranked_exp and ranked_exp[0].score > 0:
            recs.append(f"Lead with '{ranked_exp[0].label}' — best keyword overlap.")
        if matched:
            recs.append("Surface these matched strengths prominently: "
                        + ", ".join(matched[:8]) + ".")
        if missing:
            recs.append("Honest gaps (do not fabricate) — consider learning or, if truly "
                        "experienced, add to the master DB: " + ", ".join(missing[:8]) + ".")
        return recs
