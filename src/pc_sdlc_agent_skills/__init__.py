"""pc_sdlc_agent_skills - Zero-dependency CLI for spec-to-diff traceability."""

from .adapters import (  # noqa: F401
    GitDiffAnalyzer,
    GitHookInstaller,
    MarkdownSpecParser,
    SkillPackGenerator,
    TarGzBundleWriter,
    WalkDirModuleChecker,
)
from .cli import main  # noqa: F401
from .domain import ModuleViolation, MoneyZar, Requirement, SpecModel  # noqa: F401
from .ports import (  # noqa: F401
    BundleWriterPort,
    DiffAnalyzerPort,
    GitHookInstallerPort,
    ModuleSizePort,
    SkillPackGeneratorPort,
    SpecParserPort,
)

__version__ = "0.1.0"
__author__ = "PyCentric (Pty) Ltd"