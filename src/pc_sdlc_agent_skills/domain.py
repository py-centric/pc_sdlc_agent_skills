"""Domain models for pc_sdlc_agent_skills.

All money values are integer ZAR cents to avoid floating-point issues.
No third-party runtime imports - stdlib only (Python 3.12+).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

MAX_MODULE_LINES = 400


class ScopePhrase(Enum):
    """Detected compound scope phrases that should be rejected."""

    BROAD_SCOPE = "broad_scope"
    UNSPECIFIED = "unspecified"
    COMBINED_FEATURES = "combined_features"


@dataclass(frozen=True)
class Requirement:
    """A single requirement extracted from a spec."""

    id: RequirementId
    section: int
    text: str
    traceable: bool = True

    def __post_init__(self) -> None:
        """Validate requirement after init."""
        object.__setattr__(self, "id", RequirementId(self.id))
        if not self.text.strip():
            object.__setattr__(self, "traceable", False)


RequirementId = str


@dataclass
class SpecModel:
    """Parsed specification model with requirements and metadata."""

    requirements: list[Requirement]
    metadata: dict[str, Any] = field(default_factory=dict)

    def add_requirement(self, req: Requirement) -> None:
        """Add a requirement to the spec."""
        self.requirements.append(req)


@dataclass
class ModuleViolation:
    """A module that exceeds the maximum allowed line count."""

    path: str
    line_count: int
    max_allowed: int = MAX_MODULE_LINES
    severity: str = "error"

    def is_violation(self) -> bool:
        """Return True if the module exceeds the limit."""
        return self.line_count > self.max_allowed


@dataclass
class TraceabilityReport:
    """Result of analyzing diff traceability against a spec."""

    spec: SpecModel
    diff_text: str
    missing_traces: list[str] = field(default_factory=list)
    scope_creep_phrases: list[ScopePhrase] = field(default_factory=list)
    modules_exceeding_limit: list[ModuleViolation] = field(default_factory=list)
    report: str = ""

    def has_scope_creep(self) -> bool:
        """Return True if scope creep phrases were detected."""
        return bool(self.scope_creep_phrases)

    def has_missing_traces(self) -> bool:
        """Return True if some diff lines are not traceable to requirements."""
        return bool(self.missing_traces)

    def to_json(self) -> dict[str, Any]:
        """Emit a strict JSON-serializable representation."""
        return {
            "spec_name": getattr(self.spec, "metadata", {}).get("title", "unknown"),
            "missing_traces": self.missing_traces,
            "scope_creep_phrases": [
                phrase.value for phrase in self.scope_creep_phrases
            ],
            "modules_exceeding_limit": [
                {
                    "path": v.path,
                    "line_count": v.line_count,
                    "severity": v.severity,
                }
                for v in self.modules_exceeding_limit
            ],
            "has_scope_creep": self.has_scope_creep(),
            "has_missing_traces": self.has_missing_traces(),
        }


MoneyZar = int


def parse_requirement_id(raw: str) -> RequirementId:
    """Normalize and validate a requirement ID string.

    Must match the pattern REQ-XXXX where XXXX is a positive integer.
    """
    rid = raw.strip()
    if not rid.startswith("REQ-"):
        raise ValueError(f"Invalid requirement ID: {raw!r}")
    numeric_part = rid[4:]
    if not numeric_part.isdigit() or int(numeric_part) == 0:
        raise ValueError(f"Requirement ID must have a positive integer suffix: {raw!r}")
    return rid


def parse_text_traceable(text: str) -> bool:
    """Determine if a requirement text is traceable.

    A requirement is not traceable if its text is empty or only whitespace.
    """
    return bool(text.strip())


def zar_cents_to_ron(value_cents: MoneyZar) -> float:
    """Convert ZAR cents to Rand (1 Rand = 100 cents).

    Returns a float for display purposes only.
    """
    if value_cents < 0:
        raise ValueError("Money cannot be negative")
    return value_cents / 100.0


def zar_ron_to_cents(value_ron: float) -> MoneyZar:
    """Convert Rand to ZAR cents, rounded to nearest integer (half-up)."""
    if value_ron < 0:
        raise ValueError("Money cannot be negative")
    # Use Decimal for precise rounding to avoid binary floating-point issues
    from decimal import ROUND_HALF_UP, Decimal
    d = Decimal(str(value_ron)) * Decimal(100)
    cents = int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return cents