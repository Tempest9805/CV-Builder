"""YAML-backed Master Career Database repository.

Loads the per-entity YAML files under ``master_resume/`` and assembles them
into a single validated :class:`MasterResume` aggregate. Pydantic enforces the
schema; :meth:`MasterResume.relationship_errors` catches dangling cross-refs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from cvbuilder.domain.entities import MasterResume


class MasterDataError(RuntimeError):
    """Raised when the Master DB is missing files or fails validation."""


# YAML filename (without extension) -> MasterResume field name.
_FILE_MAP = {
    "profile": "profile",
    "experiences": "experiences",
    "projects": "projects",
    "skills": "skills",
    "certifications": "certifications",
    "awards": "awards",
    "education": "education",
    "languages": "languages",
}


class YamlMasterRepository:
    """Reads the Master Career Database from a directory of YAML files."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir

    def load(self) -> MasterResume:
        if not self._base_dir.exists():
            raise MasterDataError(f"master_resume directory not found: {self._base_dir}")

        payload: dict[str, Any] = {}
        for stem, field in _FILE_MAP.items():
            path = self._base_dir / f"{stem}.yaml"
            if not path.exists():
                if stem == "profile":
                    raise MasterDataError(f"required file missing: {path}")
                continue  # optional collections default to empty
            with path.open("r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
            if data is None and stem != "profile":
                continue  # an emptied file means "no entries", not an error
            payload[field] = data

        try:
            master = MasterResume.model_validate(payload)
        except ValidationError as exc:
            raise MasterDataError(f"schema validation failed:\n{exc}") from exc

        errors = master.relationship_errors()
        if errors:
            joined = "\n  - ".join(errors)
            raise MasterDataError(f"relationship validation failed:\n  - {joined}")
        return master
