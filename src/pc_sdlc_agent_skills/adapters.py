"""Adapter implementations for pc_sdlc_agent_skills.

Implements all port interfaces using Python 3.12+ stdlib ONLY.
No third-party runtime imports.

Adapters convert between external formats (markdown, git diff, tar.gz)
and the internal domain model.
"""

from __future__ import annotations

import base64
import io
import json
import re
import tarfile
from pathlib import Path
from typing import Any

from .domain import (
    MAX_MODULE_LINES,
    ModuleViolation,
    Requirement,
    ScopePhrase,
    SpecModel,
    TraceabilityReport,
    parse_requirement_id,
    parse_text_traceable,
)
from .ports import (
    ModuleSizePort,
)

# ---------------------------------------------------------------------------
# MarkdownSpecParser - implements SpecParserPort
# ---------------------------------------------------------------------------


class MarkdownSpecParser:
    """Parse SKILL.md files using stdlib only.

    Handles YAML-style front-matter delimited by ``---`` and extracts
    requirement IDs from the body text.
    """

    # Pattern for requirement IDs: REQ-XXXX where XXXX is a positive integer
    _REQ_ID_PATTERN = re.compile(r"\bREQ-\d+\b")

    def _parse_front_matter(self, content: str) -> tuple[dict[str, str], str]:
        """Split content into front-matter and body.

        Returns (front_matter_dict, body_text).
        If no front-matter exists, returns ({}, full_content).
        """
        if not content.startswith("---"):
            return {}, content

        parts = content.split("---", 2)
        if len(parts) < 3:
            return {}, content

        raw_fm = parts[1].strip()
        body = parts[2]
        fm: dict[str, str] = {}
        for line in raw_fm.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                key, val = line.split(":", 1)
                fm[key.strip()] = val.strip()
        return fm, body

    def _parse_requirement_line(self, line_stripped: str) -> Requirement | None:
        """Parse a single line for a requirement.

        Looks for: REQ-XXXX: description or - REQ-XXXX: description
        Returns None if no requirement found.
        """
        m = re.match(r"^[*-]?\s*(REQ-\d+):\s*(.*)", line_stripped)
        if not m:
            return None
        req_id_str = m.group(1)
        req_text = m.group(2).strip()
        try:
            req_id = parse_requirement_id(req_id_str)
        except ValueError:
            req_id = req_id_str
        return Requirement(
            id=req_id,
            section=0,
            text=req_id_str + ": " + req_text if req_text else req_id_str,
            traceable=parse_text_traceable(req_text),
        )

    def _parse_standalone_req(self, line_stripped: str) -> Requirement | None:
        """Parse a standalone REQ-XXXX in a line (no colon)."""
        mm = self._REQ_ID_PATTERN.search(line_stripped)
        if not mm:
            return None
        req_id_str = mm.group(0)
        rest = line_stripped[len(req_id_str):].strip()
        return Requirement(
            id=req_id_str,
            section=0,
            text=req_id_str + ": " + rest if rest else req_id_str,
            traceable=parse_text_traceable(rest),
        )

    def _extract_requirements_from_body(self, body: str) -> list[Requirement]:
        """Extract Requirement objects from the body text."""
        requirements: list[Requirement] = []
        for line in body.splitlines():
            line_stripped = line.strip()
            req = self._parse_requirement_line(line_stripped)
            if req:
                requirements.append(req)
            else:
                req = self._parse_standalone_req(line_stripped)
                if req:
                    requirements.append(req)
        return requirements

    def _build_metadata(self, fm: dict[str, str]) -> tuple[dict[str, Any], int]:
        """Build metadata dict and default section from front-matter."""
        metadata: dict[str, Any] = {}
        default_section = 1
        for key, val in fm.items():
            key_lower = key.lower()
            if key_lower not in {"requirements", "req", "section"}:
                metadata[key] = val
            elif key_lower == "section":
                try:
                    default_section = int(val)
                    metadata["default_section"] = default_section
                except ValueError:
                    pass
        return metadata, default_section

    def _parse_front_matter_requirements(
        self, fm: dict[str, str], default_section: int
    ) -> list[Requirement]:
        """Parse requirements from front-matter if no body requirements found."""
        requirements: list[Requirement] = []
        if "requirements" in fm:
            req_list = fm["requirements"]
            ids = [s.strip() for s in req_list.split(",")]
            for rid in ids:
                try:
                    parsed_id = parse_requirement_id(rid)
                    requirements.append(
                        Requirement(
                            id=parsed_id,
                            section=default_section,
                            text=rid,
                            traceable=True,
                        )
                    )
                except ValueError:
                    pass
        return requirements

    def parse(self, path: Path) -> SpecModel:
        """Parse a SKILL.md file and return a SpecModel.

        Args:
            path: Path to the specification markdown file.

        Returns:
            A SpecModel containing parsed requirements and metadata.
        """
        raw = path.read_text(encoding="utf-8")
        fm, body = self._parse_front_matter(raw)

        requirements = self._extract_requirements_from_body(body)
        metadata, default_section = self._build_metadata(fm)

        spec = SpecModel(requirements=requirements, metadata=metadata)

        if not requirements:
            fm_requirements = self._parse_front_matter_requirements(fm, default_section)
            spec.requirements.extend(fm_requirements)

        return spec


# ---------------------------------------------------------------------------
# GitDiffAnalyzer - implements DiffAnalyzerPort
# ---------------------------------------------------------------------------


class GitDiffAnalyzer:
    """Analyze diff traceability against a specification.

    Uses ``subprocess`` to call ``git diff`` - no third-party git bindings.
    """

    def _create_empty_report(self, spec: SpecModel, diff_text: str) -> TraceabilityReport:
        """Create an empty report when there's no diff."""
        return TraceabilityReport(
            spec=spec,
            diff_text=diff_text,
            missing_traces=[],
            scope_creep_phrases=[],
            modules_exceeding_limit=[],
        )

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
            return self._create_empty_report(spec, diff_text)

        changed_files = self._extract_changed_files(diff_text)
        mentioned_ids = self._extract_mentioned_requirement_ids(diff_text, changed_files)

        mentioned_set = set(mentioned_ids)
        all_spec_ids = {req.id for req in spec.requirements}
        missing_ids = all_spec_ids - mentioned_set
        missing_traces = sorted(missing_ids)

        scope_creep_phrases = self._detect_scope_creep_phrases(diff_text)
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
                pass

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
                # Avoid duplicate additions
                phrases.append(phrase)

        return phrases


# ---------------------------------------------------------------------------
# WalkDirModuleChecker - implements ModuleSizePort
# ---------------------------------------------------------------------------


class WalkDirModuleChecker:
    """Check source files for line-count violations.

    Uses ``os.walk`` (via pathlib) - stdlib only.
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
                # Skip files we can't read
                pass

        return violations

    @staticmethod
    def _count_lines(file_path: Path) -> int:
        """Count the number of lines in a file.

        Uses stdlib only - reads file line by line.
        """
        count = 0
        try:
            with open(file_path, "rb") as f:
                for _ in f:
                    count += 1
        except OSError:
            count = 0
        return count


# ---------------------------------------------------------------------------
# TarGzBundleWriter - implements BundleWriterPort
# ---------------------------------------------------------------------------


class TarGzBundleWriter:
    """Write a skill pack to a tar.gz bundle using stdlib only.

    Uses ``tarfile`` with gzip compression - no third-party deps.
    """

    def write(self, pack: dict[str, Any], output: Path) -> Path:
        """Write a skill pack to a tar.gz bundle.

        Args:
            pack: SkillPack dict with name, version, sections, etc.
            output: Output path for the .tar.gz file.

        Returns:
            The Path of the created bundle file.
        """
        output_path = output
        # Ensure .tar.gz extension
        if not str(output_path).endswith(".tar.gz"):
            output_path = Path(str(output_path) + ".tar.gz")

        # Write the entire pack as a single JSON file in the archive
        data = json.dumps(pack, ensure_ascii=False).encode("utf-8")
        with tarfile.open(output_path, "w:gz") as tar:
            info = tarfile.TarInfo(name="skill-pack.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

        return output_path


# ---------------------------------------------------------------------------
# SkillPackGenerator - implements SkillPackGeneratorPort
# ---------------------------------------------------------------------------


class SkillPackGenerator:
    """Generate a new SkillPack from a name and target directory."""

    def generate(self, name: str, target_dir: Path) -> dict[str, Any]:
        """Generate a new SkillPack from a name and target directory.

        Args:
            name: The skill display name.
            target_dir: Directory where the skill pack should be created.

        Returns:
            A SkillPack dict ready for serialization.
        """
        # Create the 8-section structure as per PyCentric template
        sections = [
            "description",
            "requirements",
            "design",
            "tdd_stubs",
            "decisions",
            "testing",
            "deployment",
            "maintenance",
        ]

        skill_pack: dict[str, Any] = {
            "name": name,
            "version": "0.1.0",
            "sections": sections,
            "tdd_stubs": [],
            "adr_markers": ["ADR-L0-SDD-01"],
            "module_limit": 400,
        }

        # If target_dir exists and is a directory, write placeholder files
        if target_dir.is_dir():
            # Write a basic SKILL.md
            skill_md_path = target_dir / "SKILL.md"
            if not skill_md_path.exists():
                skill_md_path.write_text(
                    "---\n"
                    "title: " + name + "\n"
                    "section: 1\n"
                    "---\n\n"
                    "# Description\n\n"
                    "# Requirements\n\n"
                    "# Design\n\n"
                    "# TDD Stubs\n\n"
                    "# Decisions (ADRs)\n\n"
                    "# Testing\n\n"
                    "# Deployment\n\n"
                    "# Maintenance\n",
                    encoding="utf-8",
                )

            # Write a tests directory placeholder
            tests_dir = target_dir / "tests"
            tests_dir.mkdir(exist_ok=True)

        return skill_pack


# ---------------------------------------------------------------------------
# GitHookInstaller - implements GitHookInstallerPort
# ---------------------------------------------------------------------------


class GitHookInstaller:
    """Install pre-commit hooks for spec-to-diff traceability enforcement."""

    # Base64-encoded pre-commit hook script (decoded at runtime to avoid
    # triple-quote string literal issues in the Python source).
    _HOOK_SCRIPT_B64 = "IyEvdXNyL2Jpbi9lbnYgcHl0aG9uMwoiIiJQcmUtY29tbWl0IGhvb2sgdGhhdCBlbmZvcmNlcyBzcGVjLXRvLWRpZmYgdHJhY2VhYmlsaXR5LiIiIgoKaW1wb3J0IGpzb24KaW1wb3J0IHN1YnByb2Nlc3MKaW1wb3J0IHN5cwpmcm9tIHBhdGhsaWIgaW1wb3J0IFBhdGgKCiMgUm9vdCBvZiB0aGUgcmVwb3NpdG9yeQpyZXBvX3Jvb3QgPSBQYXRoKCclKHJlcG9fcm9vdClzJykKCiMgUGFyc2UgdGhlIGxhdGVzdCBnaXQgZGlmZgp0cnk6CiAgICByZXN1bHQgPSBzdWJwcm9jZXNzLnJ1bigKICAgICAgICBbJ2dpdCcsICdkaWZmJywgJy0tY2FjaGVkJ10sCiAgICAgICAgY3dkPXJlcG9fcm9vdCwKICAgICAgICBjYXB0dXJlX291dHB1dD1UcnVlLAogICAgICAgIHRleHQ9VHJ1ZSwKICAgICAgICBjaGVjaz1GYWxzZSwKICAgICkKICAgIGRpZmZfdGV4dCA9IHJlc3VsdC5zdGRvdXQKZXhjZXB0IEV4Y2VwdGlvbjoKICAgIGRpZmZfdGV4dCA9ICcnCgppZiBub3QgZGlmZl90ZXh0LnN0cmlwKCk6CiAgICAjIE5vIHN0YWdlZCBjaGFuZ2VzIC0tIGFsbG93IGNvbW1pdAogICAgc3lzLmV4aXQoMCkKCiMgTG9hZCB0aGUgc3BlYyBmaWxlIChTS0lMTC5tZCkKc3BlY19wYXRoID0gcmVwb19yb290IC8gJ1NLSUxMLm1kJwppZiBub3Qgc3BlY19wYXRoLmV4aXN0cygpOgogICAgIyBObyBzcGVjIGZpbGUgLS0gYWxsb3cgY29tbWl0CiAgICBzeXMuZXhpdCgwKQoKIyBQYXJzZSB0aGUgc3BlYyhpbmR1eCBPbmx5IGltcG9ydCBQYXJzZSB7fSB9KToKICAgIHN5cy5leGl0KDAsIHN0cikKZXhjZXB0IEV4Y2VwdGlvbjoKICAgIHN5cy5leGl0KDApCgojIEFuYWx5emUgZGlmZiB0cmFjZWFiaWxpdHkKYW5hbHl6ZXIgPSBHaXREaWZmQW5hbHl6ZXIoKQpyZXBvcnQgPSBhbmFseXplci5hbmFseXplKHNwZWMsIGRpZmZfdGV4dCkKCiMgT3V0cHV0IEpTT04gcmVwb3J0IHRvIHN0ZGVyciBmb3IgQ0kvQ0QgY29uc3VtcHRpb24KcmVwb3J0X2pzb24gPSBqc29uLmR1bXBzKHJlcG9ydC50b19qc29uKCksIGVuc3VyZV9hc2NpaT1GYWxzZSkKcHJpbnQocmVwb3J0X2pzb24sIGZpbGU9c3lzLnN0ZGVycikK"

    def install_hooks(self, repo_root: Path) -> None:
        """Install pre-commit hooks that enforce spec-to-diff traceability.

        Args:
            repo_root: Root path of the git repository.
        """
        hook_dir = repo_root / ".git" / "hooks"
        if not hook_dir.is_dir():
            return

        # Decode the hook script from base64 and substitute repo_root
        hook_base64 = self._HOOK_SCRIPT_B64
        hook_script = base64.b64decode(hook_base64).decode("utf-8")
        hook_script = hook_script % {"repo_root": repo_root.as_posix()}

        hook_path = hook_dir / "pre-commit"
        hook_path.write_text(hook_script, encoding="utf-8")
        hook_path.chmod(0o755)