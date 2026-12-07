"""Port interfaces (driver/driven) for Hexagonal Architecture.

These are abstract boundaries that the core depends on.
Implementations live in adapters.py.
All stdlib only - no third-party runtime imports.
"""

from __future__ import annotations

from abc import abstractmethod
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .domain import (
    ModuleViolation,
    SpecModel,
    TraceabilityReport,
)


@runtime_checkable
class SpecParserPort(Protocol):
    """Driver port: invoked by developer/code to parse a specification file."""

    @abstractmethod
    def parse(self, path: Path) -> SpecModel:
        """Parse a SKILL.md file and return a SpecModel.

        Args:
            path: Path to the specification markdown file.

        Returns:
            A SpecModel containing parsed requirements and metadata.
        """
        ...


@runtime_checkable
class DiffAnalyzerPort(Protocol):
    """Driver port: compute traceability between spec and git diff."""

    @abstractmethod
    def analyze(self, spec: SpecModel, diff_text: str) -> TraceabilityReport:
        """Analyze diff traceability against a specification.

        Args:
            spec: The parsed specification model.
            diff_text: Raw diff text from git diff.

        Returns:
            A TraceabilityReport with missing traces and scope creep flags.
        """
        ...


@runtime_checkable
class ModuleSizePort(Protocol):
    """Driver port: measure source file line counts."""

    @abstractmethod
    def check(self, path: Path) -> list[ModuleViolation]:
        """Check a source file or directory for module size violations.

        Args:
            path: Path to a file or directory of source files.

        Returns:
            A list of ModuleViolation for files exceeding MAX_MODULE_LINES.
        """
        ...


@runtime_checkable
class BundleWriterPort(Protocol):
    """Driven port: create an offline distribution package."""

    @abstractmethod
    def write(self, pack: dict[str, Any], output: Path) -> Path:
        """Write a skill pack to a tar.gz bundle.

        Args:
            pack: SkillPack dict with name, version, sections, etc.
            output: Output path for the .tar.gz file.

        Returns:
            The Path of the created bundle file.
        """
        ...


@runtime_checkable
class SkillPackGeneratorPort(Protocol):
    """Driver port: generate a new skill pack from a name and target dir."""

    @abstractmethod
    def generate(self, name: str, target_dir: Path) -> dict[str, Any]:
        """Generate a new SkillPack from a name and target directory.

        Args:
            name: The skill display name.
            target_dir: Directory where the skill pack should be created.

        Returns:
            A SkillPack dict ready for serialization.
        """
        ...


@runtime_checkable
class GitHookInstallerPort(Protocol):
    """Driver port: install git pre-commit hooks for traceability enforcement."""

    @abstractmethod
    def install_hooks(self, repo_root: Path) -> None:
        """Install pre-commit hooks that enforce spec-to-diff traceability.

        Args:
            repo_root: Root path of the git repository.
        """
        ...