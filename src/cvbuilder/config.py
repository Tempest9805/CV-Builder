"""Application configuration.

Layered resolution (highest priority last):
1. Defaults baked into the models below.
2. ``config/settings.yaml`` at the project root.
3. Environment variables prefixed ``CVB_`` (nested keys use ``__``).

Paths declared relative in the YAML are resolved against the project root so
nothing in the codebase hardcodes an absolute filesystem location.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)


def project_root() -> Path:
    """Return the repository root (three levels up from this file)."""
    return Path(__file__).resolve().parents[2]


class Paths(BaseModel):
    master_resume: Path = Path("master_resume")
    templates: Path = Path("templates")
    jobs: Path = Path("jobs")
    output: Path = Path("output")
    originals: Path = Path("resumes/originals")
    generated: Path = Path("resumes/generated")

    def resolved(self, root: Path) -> "Paths":
        """Return a copy with every path made absolute against ``root``."""
        data = {name: (root / value) if not value.is_absolute() else value
                for name, value in self.model_dump().items()}
        return Paths(**data)


class LatexSettings(BaseModel):
    engine: str = "pdflatex"
    bin_dir: Path | None = None
    enable_installer: bool = True
    timeout_seconds: int = 240


class GenerationSettings(BaseModel):
    max_bullets_per_experience: int = 4
    max_experiences: int = 4
    single_page: bool = True


class Settings(BaseSettings):
    """Root settings object, populated from YAML + environment."""

    language: str = "en"
    paths: Paths = Field(default_factory=Paths)
    latex: LatexSettings = Field(default_factory=LatexSettings)
    generation: GenerationSettings = Field(default_factory=GenerationSettings)

    model_config = SettingsConfigDict(
        env_prefix="CVB_",
        env_nested_delimiter="__",
        extra="ignore",
        yaml_file=project_root() / "config" / "settings.yaml",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Priority (first wins): explicit init args > CVB_ env vars > YAML file
        # > model defaults. This keeps the documented contract that environment
        # variables override config/settings.yaml.
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls),
            file_secret_settings,
        )

    @property
    def root(self) -> Path:
        return project_root()

    def resolved_paths(self) -> Paths:
        return self.paths.resolved(self.root)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build the singleton Settings (env overrides YAML, YAML overrides defaults)."""
    return Settings()
