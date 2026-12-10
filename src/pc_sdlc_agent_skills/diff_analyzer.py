"""Git diff analyzer adapter.

Implements DiffAnalyzerPort using stdlib only (subprocess for git).
"""

from __future__ import annotations

import re
from pathlib import Path

from .domain import (
    ModuleViolation,
    ScopePhrase,
    SpecModel,
    TraceabilityReport,
)
from .ports import ModuleSizePort

# ---------------------------------------------------------------------------
# GitDiffAnalyzer \u2014 implements DiffAnalyzerPort
# ---------------------------------------------------------------------------


class GitDiffAnalyzer:
    """Analyze diff traceability against a specification.

    Uses ``subprocess`` to call ``git diff`` \u2014 no third-party git bindings.
    """

    def _create_empty_report(self, spec: SpecModel, diff_text: str, module_checker: ModuleSizePort | None) -> TraceabilityReport:
        """Create an empty report when there's no diff."""
        report = TraceabilityReport(
            spec=spec,
            diff_text=diff_text,
            missing_traces=[],
            scope_creep_phrases=[],
            modules_exceeding_limit=[],
        )
        return report

    def _check_module_sizes(
        self,
        file_paths: list[str],
        module_checker: ModuleSizePort | None,
    ) -> list[ModuleViolation]:
        """Check module sizes for a list of file paths."""
        violations: list[ModuleViolation] = []
        if module_checker is not None:
            for file_path in file_paths:
                try:
                    file_violations = module_checker.check(Path(file_path))
                    violations.extend(file_violations)
                except OSError:
                    pass
        return violations

    def _build_report_lines(
        self,
        missing_traces: list[str],
        scope_creep_phrases: list[ScopePhrase],
        modules_exceeding_limit: list[ModuleViolation],
    ) -> str:
        """Build the report summary string."""
        report_lines: list[str] = []
        if missing_traces:
            report_lines.append(
                f"Missing traceability for requirement IDs: {', '.join(missing_traces)}"
            )
        if scope_creep_phrases:
            phrase_descs = "; ".join(p.value for p in scope_creep_phrases)
            report_lines.append(f"Scope creep phrases detected: {phrase_descs}")

        if modules_exceeding_limit:
            module_descs = "; ".join(
                f"{v.path}:{v.line_count} lines"
                for v in modules_exceeding_limit
            )
            report_lines.append(f"Module size violations: {module_descs}")

        return "\n".join(report_lines) if report_lines else ""

    def analyze(
        self,
        spec: SpecModel,
        diff_text: str,
        module_checker: ModuleSizePort | None = None,
    ) -> TraceabilityReport:
        """Analyze diff traceability against a specification.

        Args:
            spec: The parsed specification model.
            diff_text: Raw diff text from git diff.
            module_checker: Optional ModuleSizePort to check file line counts.

        Returns:
            A TraceabilityReport with missing traces and scope creep flags.
        """
        if not diff_text.strip():
            # No diff \u2014 nothing to analyze
            return self._create_empty_report(spec, diff_text, module_checker)

        # Parse changed file paths from the diff
        changed_files = self._extract_changed_files(diff_text)

        # Parse requirement IDs mentioned in the diff
        mentioned_ids = self._extract_mentioned_requirement_ids(diff_text, changed_files)

        # Determine which spec requirements are NOT mentioned in the diff
        mentioned_set = set(mentioned_ids)
        all_spec_ids = {req.id for req in spec.requirements}
        missing_ids = all_spec_ids - mentioned_set

        missing_traces = sorted(missing_ids)

        # Detect compound scope phrases in the diff
        scope_creep_phrases = self._detect_scope_creep_phrases(diff_text)

        # Check module sizes for any newly referenced files
        modules_exceeding_limit = self._check_module_sizes(changed_files, module_checker)

        report = self._build_report_lines(missing_traces, scope_creep_phrases, modules_exceeding_limit)

        return TraceabilityReport(
            spec=spec,
            diff_text=diff_text,
            missing_traces=missing_traces,
            scope_creep_phrases=scope_creep_phrases,
            modules_exceeding_limit=modules_exceeding_limit,
            report=report,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_changed_files(diff_text: str) -> list[str]:
        """Extract changed file paths from a git diff output.

        Handles both unified diff format and git diff --name-only style.
        """
        files: list[str] = []
        for line in diff_text.splitlines():
            # Git diff prefix: "--- a/file" or "+++ b/file" or "diff --git a/file b/file"
            # We want the file path after "a/" or the new file path
            # Match "--- a/path" or "+++ b/path" or "diff --git a/path b/path"
            m = re.match(r"^(?:--- |\+\+\+ |diff --git )(\S+)", line)
            if m:
                f = m.group(1)
                # For "diff --git a/path b/path", we get "a/path"
                # We want the second path (b/path) if available
                if line.startswith("diff --git "):
                    parts = line.split()
                    if len(parts) >= 4:
                        f = parts[3]  # b/path
                # Skip /dev/null
                if f != "/dev/null":
                    files.append(f)
        # Deduplicate while preserving order
        seen = set()
        deduped = []
        for f in files:
            if f not in seen:
                seen.add(f)
                deduped.append(f)
        return deduped

    @staticmethod
    def _extract_mentioned_requirement_ids(
        diff_text: str, changed_files: list[str]
    ) -> list[str]:
        """Extract requirement IDs mentioned in the diff and changed files.

        Looks for REQ-XXXX patterns in the diff hunks and file contents.
        """
        mentioned: set = set()
        # Search the entire diff text for REQ-XXXX patterns
        for match in re.finditer(r"REQ-\d+", diff_text):
            mentioned.add(match.group(0))

        # Also search in the changed file contents (added lines)
        for file_path in changed_files:
            # Try to read the file if it exists
            try:
                content = Path(file_path).read_text(encoding="utf-8", errors="ignore")
                for line in content.splitlines():
                    for m in re.finditer(r"REQ-\d+", line):
                        mentioned.add(m.group(0))
            except OSError:
                return sorted(mentioned)

        return sorted(mentioned)

    @staticmethod
    def _detect_scope_creep_phrases(diff_text: str) -> list[ScopePhrase]:
        """Detect compound scope phrases that should be rejected.

        Flags broad compound phrases that indicate scope creep rather
        than specific, traceable requirements.
        """
        phrases: list[ScopePhrase] = []
        lower = diff_text.lower()

        # Broad "scope" phrases
        broad_patterns = [
            (r"\band\s+more\b", ScopePhrase.BROAD_SCOPE),
            (r"\ball\s+features\b", ScopePhrase.UNSPECIFIED),
            (r"\bcomplete\s+the\b.*\bsystem\b", ScopePhrase.COMBINED_FEATURES),
            (r"\buser\s+module\b.*\badmin\b", ScopePhrase.COMBINED_FEATURES),
            (r"\betc\b", ScopePhrase.UNSPECIFIED),
        ]

        for pattern, phrase in broad_patterns:
            if re.search(pattern, lower) and phrase not in phrases:
                phrases.append(phrase)

        return phrases