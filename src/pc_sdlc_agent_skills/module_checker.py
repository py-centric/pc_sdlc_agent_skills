"""Module size checker adapter.

Implements ModuleSizePort using stdlib only (os.walk via pathlib).
"""

from __future__ import annotations

from pathlib import Path

from .domain import MAX_MODULE_LINES, ModuleViolation

# ---------------------------------------------------------------------------
# WalkDirModuleChecker \u2014 implements ModuleSizePort
# ---------------------------------------------------------------------------


class WalkDirModuleChecker:
    """Check source files for line-count violations.

    Uses ``os.walk`` (via pathlib) \u2014 stdlib only.
    """

    def check(self, path: Path) -> list[ModuleViolation]:
        """Check a source file or directory for module size violations.

        Args:
            path: Path to a file or directory of source files.

        Returns:
            A list of ModuleViolation for files exceeding MAX_MODULE_LINES.
        """
        violations: list[ModuleViolation] = []

        # Determine if path is a file or directory
        if path.is_file():
            files_to_check = [path]
        else:
            # Walk directory for .py files
            try:
                files_to_check = list(path.rglob("*.py"))
            except OSError:
                files_to_check = []

        for file_path in files_to_check:
            try:
                line_count = self._count_lines(file_path)
                if line_count > MAX_MODULE_LINES:
                    violations.append(
                        ModuleViolation(
                            path=str(file_path),
                            line_count=line_count,
                            max_allowed=MAX_MODULE_LINES,
                        )
                    )
            except OSError:
                continue

        return violations

    @staticmethod
    def _count_lines(file_path: Path) -> int:
        """Count the number of lines in a file.

        Uses stdlib only \u2014 reads file line by line.
        """
        count = 0
        try:
            with open(file_path, "rb") as f:
                for _ in f:
                    count += 1
        except OSError:
            count = 0
        return count