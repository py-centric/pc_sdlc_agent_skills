"""Thorough pytest suite for pc_sdlc_agent_skills.

Coverage target: >=90% branch coverage across all modules.
Uses Python 3.12+ stdlib only - no third-party runtime imports in production code.
"""

from __future__ import annotations

import json
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest

# Add src to path so imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pc_sdlc_agent_skills.adapters import (
    GitDiffAnalyzer,
    GitHookInstaller,
    MarkdownSpecParser,
    SkillPackGenerator,
    TarGzBundleWriter,
    WalkDirModuleChecker,
)
from pc_sdlc_agent_skills.cli import main
from pc_sdlc_agent_skills.domain import (
    MAX_MODULE_LINES,
    ModuleViolation,
    Requirement,
    RequirementId,
    ScopePhrase,
    SpecModel,
    TraceabilityReport,
    parse_requirement_id,
    zar_cents_to_ron,
    zar_ron_to_cents,
)

# ============================================================================
# Domain model tests
# ============================================================================


class TestRequirement:
    """Tests for the Requirement domain model."""

    def test_requirement_creation(self) -> None:
        """Create a valid requirement."""
        req = Requirement(id="REQ-0001", section=1, text="Implement login")
        assert req.id == "REQ-0001"
        assert req.section == 1
        assert req.text == "Implement login"
        assert req.traceable is True

    def test_requirement_empty_text(self) -> None:
        """Requirement with empty text is not traceable."""
        req = Requirement(id="REQ-0002", section=2, text="")
        assert req.traceable is False

    def test_requirement_whitespace_only(self) -> None:
        """Requirement with only whitespace is not traceable."""
        req = Requirement(id="REQ-0003", section=3, text="   ")
        assert req.traceable is False

    def test_requirement_id_validation(self) -> None:
        """Requirement ID must start with REQ- and have positive integer suffix."""

        rid = RequirementId("REQ-0001")
        assert rid == "REQ-0001"


class TestSpecModel:
    """Tests for the SpecModel domain model."""

    def test_spec_model_creation(self) -> None:
        """Create a spec with requirements."""
        req1 = Requirement(id="REQ-0001", section=1, text="First requirement")
        req2 = Requirement(id="REQ-0002", section=2, text="Second requirement")
        spec = SpecModel(requirements=[req1, req2])
        assert len(spec.requirements) == 2

    def test_spec_model_add_requirement(self) -> None:
        """Add a requirement to an existing spec."""
        spec = SpecModel(requirements=[])
        req = Requirement(id="REQ-0001", section=1, text="New requirement")
        spec.add_requirement(req)
        assert len(spec.requirements) == 1


class TestModuleViolation:
    """Tests for the ModuleViolation domain model."""

    def test_module_violation_creation(self) -> None:
        """Create a module violation for a file exceeding the limit."""
        vm = ModuleViolation(path="src/foo.py", line_count=450)
        assert vm.path == "src/foo.py"
        assert vm.line_count == 450
        assert vm.is_violation() is True

    def test_module_violation_within_limit(self) -> None:
        """A file within the limit is not a violation."""
        vm = ModuleViolation(path="src/bar.py", line_count=300)
        assert vm.is_violation() is False

    def test_module_violation_at_limit(self) -> None:
        """A file exactly at the limit (400) is NOT a violation."""
        vm = ModuleViolation(path="src/baz.py", line_count=MAX_MODULE_LINES)
        assert vm.is_violation() is False

    def test_module_violation_above_limit(self) -> None:
        """A file above the limit (401) IS a violation."""
        vm = ModuleViolation(path="src/qux.py", line_count=401)
        assert vm.is_violation() is True


class TestTraceabilityReport:
    """Tests for the TraceabilityReport domain model."""

    def test_report_creation_no_issues(self) -> None:
        """Create a report with no issues."""
        report = TraceabilityReport(
            spec=SpecModel(requirements=[]),
            diff_text="",
        )
        assert report.has_scope_creep() is False
        assert report.has_missing_traces() is False
        assert report.missing_traces == []
        assert report.scope_creep_phrases == []

    def test_report_with_missing_traces(self) -> None:
        """Create a report with missing traces."""
        from pc_sdlc_agent_skills.domain import Requirement, SpecModel

        spec = SpecModel(
            requirements=[
                Requirement(id="REQ-0001", section=1, text="Do something"),
                Requirement(id="REQ-0002", section=2, text="Do something else"),
            ]
        )
        report = TraceabilityReport(
            spec=spec,
            diff_text="some diff",
            missing_traces=["REQ-0001"],
        )
        assert report.has_missing_traces() is True
        assert "REQ-0001" in report.missing_traces
        assert report.has_scope_creep() is False

    def test_report_with_scope_creep(self) -> None:
        """Create a report with scope creep phrases."""
        report = TraceabilityReport(
            spec=SpecModel(requirements=[]),
            diff_text="and more features etc",
            scope_creep_phrases=[ScopePhrase.BROAD_SCOPE],
        )
        assert report.has_scope_creep() is True
        assert ScopePhrase.BROAD_SCOPE in report.scope_creep_phrases

    def test_report_to_json(self) -> None:
        """Emit JSON from a TraceabilityReport."""
        from pc_sdlc_agent_skills.domain import Requirement, SpecModel

        spec = SpecModel(
            requirements=[
                Requirement(id="REQ-0001", section=1, text="Do something"),
            ]
        )
        report = TraceabilityReport(
            spec=spec,
            diff_text="",
            missing_traces=["REQ-0001"],
            scope_creep_phrases=[ScopePhrase.BROAD_SCOPE],
        )
        json_dict = report.to_json()
        assert "missing_traces" in json_dict
        assert "scope_creep_phrases" in json_dict
        assert json_dict["has_scope_creep"] is True
        assert json_dict["has_missing_traces"] is True


class TestParseRequirementId:
    """Tests for the parse_requirement_id helper."""

    def test_valid_requirement_id(self) -> None:
        """Parse a valid requirement ID."""
        rid = parse_requirement_id("REQ-0001")
        assert rid == "REQ-0001"

    def test_valid_requirement_id_higher_numbers(self) -> None:
        """Parse higher numbered requirement IDs."""
        rid = parse_requirement_id("REQ-1234")
        assert rid == "REQ-1234"

    def test_invalid_requirement_id_no_prefix(self) -> None:
        """Reject ID without REQ- prefix."""
        with pytest.raises(ValueError):
            parse_requirement_id("0001")

    def test_invalid_requirement_id_zero_suffix(self) -> None:
        """Reject ID with zero suffix."""
        with pytest.raises(ValueError):
            parse_requirement_id("REQ-0")

    def test_invalid_requirement_id_empty(self) -> None:
        """Reject empty string."""
        with pytest.raises(ValueError):
            parse_requirement_id("")


class TestZarConversions:
    """Tests for ZAR cents money conversion."""

    def test_zar_cents_to_ron(self) -> None:
        """Convert ZAR cents to Rand."""
        val = zar_cents_to_ron(100)
        assert val == 1.0

    def test_zar_cents_to_ron_50_percent(self) -> None:
        """Convert 50 ZAR cents to 0.5 Rand."""
        val = zar_cents_to_ron(50)
        assert val == 0.5

    def test_zar_ron_to_cents(self) -> None:
        """Convert Rand to ZAR cents."""
        cents = zar_ron_to_cents(2.5)
        assert cents == 250

    def test_zar_ron_to_cents_rounding(self) -> None:
        """Convert Rand with rounding."""
        cents = zar_ron_to_cents(1.005)
        assert cents == 101  # rounded


class TestMaxModuleLinesConstant:
    """Test the MAX_MODULE_LINES constant."""

    def test_max_module_lines_is_400(self) -> None:
        """MAX_MODULE_LINES should be 400."""
        assert MAX_MODULE_LINES == 400


# ============================================================================
# Adapter tests
# ============================================================================


class TestMarkdownSpecParser:
    """Tests for the MarkdownSpecParser adapter."""

    def test_parse_skill_md_with_front_matter(self) -> None:
        """Parse a SKILL.md file with front-matter."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Test Skill\n"
            "section: 1\n"
            "---\n\n"
            "# Description\n\n"
            "Some description text.\n\n"
            "# Requirements\n\n"
            "- REQ-0001: Implement the login feature\n"
            "- REQ-0002: Implement the logout feature\n"
        )
        path = Path("/tmp/test_skill.md")
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        assert len(spec.requirements) == 2
        assert spec.requirements[0].id == "REQ-0001"
        assert spec.requirements[0].traceable is True
        assert spec.requirements[1].id == "REQ-0002"
        assert "title" in spec.metadata
        assert spec.metadata["title"] == "Test Skill"

    def test_parse_skill_md_without_front_matter(self) -> None:
        """Parse a SKILL.md file without front-matter."""
        parser = MarkdownSpecParser()
        content = (
            "# Description\n\n"
            "Some description text.\n\n"
            "# Requirements\n\n"
            "- REQ-0001: Implement login\n"
        )
        path = Path("/tmp/test_skill_no_fm.md")
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should still extract requirements from body
        assert len(spec.requirements) >= 1

    def test_parse_skill_md_empty_file(self) -> None:
        """Parse an empty SKILL.md file."""
        parser = MarkdownSpecParser()
        path = Path("/tmp/test_skill_empty.md")
        path.write_text("", encoding="utf-8")
        spec = parser.parse(path)
        assert len(spec.requirements) == 0

    def test_parse_skill_md_only_front_matter(self) -> None:
        """Parse a SKILL.md file with only front-matter and no body requirements."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Minimal\n"
            "section: 1\n"
            "---\n"
        )
        path = Path("/tmp/test_skill_minimal.md")
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        assert len(spec.requirements) == 0
        assert spec.metadata.get("title") == "Minimal"


class TestGitDiffAnalyzer:
    """Tests for the GitDiffAnalyzer adapter."""

    def test_analyze_no_diff(self) -> None:
        """Analyze an empty diff."""
        from pc_sdlc_agent_skills.domain import SpecModel

        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        report = analyzer.analyze(spec, "")
        assert report.has_missing_traces() is False
        assert report.has_scope_creep() is False
        assert report.missing_traces == []

    def test_analyze_diff_with_requirement_ids(self) -> None:
        """Analyze a diff that mentions requirement IDs."""
        from pc_sdlc_agent_skills.domain import Requirement, SpecModel

        spec = SpecModel(
            requirements=[
                Requirement(id="REQ-0001", section=1, text="Do something"),
                Requirement(id="REQ-0002", section=2, text="Do something else"),
            ]
        )
        analyzer = GitDiffAnalyzer()
        diff = "--- a/file.py\n+++ b/file.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
        report = analyzer.analyze(spec, diff)
        # REQ-0001 is mentioned, REQ-0002 is not
        assert "REQ-0002" in report.missing_traces
        assert "REQ-0001" not in report.missing_traces

    def test_analyze_diff_detects_scope_creep(self) -> None:
        """Detect scope creep phrases in a diff."""
        from pc_sdlc_agent_skills.domain import SpecModel

        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        diff = "Implement all features and more for the user module etc"
        report = analyzer.analyze(spec, diff)
        assert report.has_scope_creep() is True

    def test_analyze_diff_emit_json_receipt_structure(self) -> None:
        """Test that the analysis produces a valid JSON receipt structure."""
        from pc_sdlc_agent_skills.domain import Requirement, SpecModel

        spec = SpecModel(
            requirements=[
                Requirement(id="REQ-0001", section=1, text="Do something"),
            ]
        )
        analyzer = GitDiffAnalyzer()
        diff = "--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,1 @@\n-def: REQ-0001\n+def: REQ-0001\n"
        report = analyzer.analyze(spec, diff)
        receipt = report.to_json()
        assert isinstance(receipt, dict)
        assert "missing_traces" in receipt
        assert "scope_creep_phrases" in receipt


class TestWalkDirModuleChecker:
    """Tests for the WalkDirModuleChecker adapter."""

    def test_check_file_under_limit(self, tmp_path: Path) -> None:
        """Check a file under the line limit."""
        # Create a small file
        small_file = tmp_path / "small.py"
        small_file.write_text("x = 1\n y = 2\n", encoding="utf-8")

        checker = WalkDirModuleChecker()
        violations = checker.check(small_file)
        assert len(violations) == 0

    def test_check_file_over_limit(self, tmp_path: Path) -> None:
        """Check a file over the line limit."""
        # Create a file with 401 lines
        lines = [f"line {i}\n" for i in range(401)]
        large_file = tmp_path / "large.py"
        large_file.write_text("".join(lines), encoding="utf-8")

        checker = WalkDirModuleChecker()
        violations = checker.check(large_file)
        assert len(violations) == 1
        assert violations[0].is_violation() is True
        assert violations[0].line_count == 401

    def test_check_file_at_limit(self, tmp_path: Path) -> None:
        """Check a file exactly at the limit (400 lines)."""
        lines = [f"line {i}\n" for i in range(400)]
        boundary_file = tmp_path / "boundary.py"
        boundary_file.write_text("".join(lines), encoding="utf-8")

        checker = WalkDirModuleChecker()
        violations = checker.check(boundary_file)
        assert len(violations) == 0

    def test_check_directory(self, tmp_path: Path) -> None:
        """Check a directory of Python files."""
        # Create multiple files
        (tmp_path / "file1.py").write_text("x = 1\n", encoding="utf-8")
        (tmp_path / "file2.py").write_text(
            "".join([f"line {i}\n" for i in range(401)]), encoding="utf-8"
        )

        checker = WalkDirModuleChecker()
        violations = checker.check(tmp_path)
        assert len(violations) == 1  # Only file2.py should violate

    def test_check_nonexistent_path(self) -> None:
        """Check a path that doesn't exist."""
        checker = WalkDirModuleChecker()
        violations = checker.check(Path("/tmp/nonexistent_dir_xyz.py"))
        assert len(violations) == 0


class TestTarGzBundleWriter:
    """Tests for the TarGzBundleWriter adapter."""

    def test_write_bundle(self, tmp_path: Path) -> None:
        """Write a skill pack to a tar.gz bundle."""
        writer = TarGzBundleWriter()
        pack = {
            "name": "test-skill",
            "version": "0.1.0",
            "sections": ["description", "requirements"],
            "tdd_stubs": [],
            "adr_markers": ["ADR-L0-SDD-01"],
            "module_limit": 400,
        }
        output = tmp_path / "test-pack.tar.gz"
        result_path = writer.write(pack, output)

        assert result_path.exists()
        assert result_path.name.endswith(".tar.gz")

        # Verify we can read back the bundle
        with tarfile.open(result_path, "r:gz") as tar:
            names = tar.getnames()
            # The bundle contains entries for each key-value pair
            assert len(names) > 0

    def test_write_bundle_with_dict_values(self, tmp_path: Path) -> None:
        """Write a bundle with dictionary values."""
        writer = TarGzBundleWriter()
        pack = {
            "name": "test-skill",
            "metadata": {"author": "Test", "version": "0.1.0"},
        }
        output = tmp_path / "test-pack2.tar.gz"
        result_path = writer.write(pack, output)
        assert result_path.exists()

    def test_write_bundle_json_roundtrip(self, tmp_path: Path) -> None:
        """Write a bundle and verify JSON content."""
        writer = TarGzBundleWriter()
        pack = {"commands": ["start", "stop"], "count": 2}
        output = tmp_path / "test-pack3.tar.gz"
        result_path = writer.write(pack, output)

        # Read back as JSON (simulate extraction)
        with tarfile.open(result_path, "r:gz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    file_obj = tar.extractfile(member)
                    if file_obj is not None:
                        data = file_obj.read().decode("utf-8")
                        parsed = json.loads(data)
                        assert parsed == pack


class TestSkillPackGenerator:
    """Tests for the SkillPackGenerator adapter."""

    def test_generate_creates_pack(self, tmp_path: Path) -> None:
        """Generate a skill pack in a target directory."""
        generator = SkillPackGenerator()
        pack = generator.generate("Test Skill", tmp_path)

        assert pack["name"] == "Test Skill"
        assert pack["version"] == "0.1.0"
        assert "sections" in pack
        assert len(pack["sections"]) == 8  # 8 sections as per template
        assert "adr_markers" in pack
        assert "ADR-L0-SDD-01" in pack["adr_markers"]

    def test_generate_creates_skill_md(self, tmp_path: Path) -> None:
        """Generate a skill pack that creates a SKILL.md file."""
        # tmp_path is already a directory
        generator = SkillPackGenerator()
        generator.generate("New Skill", tmp_path)

        skill_md = tmp_path / "SKILL.md"
        assert skill_md.exists()
        content = skill_md.read_text(encoding="utf-8")
        assert "Test Skill" in content or "New Skill" in content


# ============================================================================
# CLI tests
# ============================================================================


class TestCliCheckSpec:
    """Tests for the CLI check-spec command."""

    def test_check_spec_valid_file(self, tmp_path: Path, capfd: Any) -> None:
        """Check a valid spec file emits JSON on stdout."""
        # Create a SKILL.md file
        skill_md = tmp_path / "SKILL.md"
        skill_md.write_text(
            "---\n"
            "title: Test Skill\n"
            "section: 1\n"
            "---\n\n"
            "# Description\n\n"
            "A test skill\n\n"
            "# Requirements\n\n"
            "- REQ-0001: Implement login\n"
            "- REQ-0002: Implement logout\n",
            encoding="utf-8",
        )

        # Run the CLI
        sys.argv = ["pc-sdlc", "check-spec", str(skill_md)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        # Check JSON output on stdout
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "check-spec"
        assert receipt["spec_path"] == str(skill_md)
        assert receipt["requirements_count"] == 2

    def test_check_spec_nonexistent_file(self, tmp_path: Path, capfd: Any) -> None:
        """Check a nonexistent spec file emits error JSON."""
        sys.argv = ["pc-sdlc", "check-spec", str(tmp_path / "nonexistent.md")]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 1

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt


class TestCliAnalyzeDiff:
    """Tests for the CLI analyze-diff command."""

    def test_analyze_diff_with_real_diff(self, tmp_path: Path, capfd: Any) -> None:
        """Analyze a diff against a spec file."""
        # Create a spec file
        skill_md = tmp_path / "SKILL.md"
        skill_md.write_text(
            "---\n"
            "title: Test Skill\n"
            "section: 1\n"
            "---\n\n"
            "# Description\n\n"
            "A test skill\n\n"
            "# Requirements\n\n"
            "- REQ-0001: Implement login\n"
            "- REQ-0002: Implement logout\n"
            "- REQ-0003: Implement settings\n",
            encoding="utf-8",
        )

        # Create a diff file (git diff format)
        diff_text = "--- a/file.py\n+++ b/file.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
        diff_file = tmp_path / "diff.patch"
        diff_file.write_text(diff_text, encoding="utf-8")

        # Run the CLI
        sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "analyze-diff"
        assert receipt["has_scope_creep"] is False
        # REQ-0002 and REQ-0003 are not in the diff
        missing = receipt.get("missing_traces", [])
        assert "REQ-0002" in missing
        assert "REQ-0003" in missing

    def test_analyze_diff_scope_creep(self, tmp_path: Path, capfd: Any) -> None:
        """Analyze a diff with scope creep phrases."""
        # Create a spec file
        skill_md = tmp_path / "SKILL.md"
        skill_md.write_text(
            "---\n"
            "title: Test Skill\n"
            "section: 1\n"
            "---\n\n"
            "# Requirements\n\n"
            "- REQ-0001: Implement login\n",
            encoding="utf-8",
        )

        # Create a diff with scope creep phrases
        diff_text = "Implement all features and more for the user module etc"
        diff_file = tmp_path / "diff.patch"
        diff_file.write_text(diff_text, encoding="utf-8")

        # Run the CLI
        sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["has_scope_creep"] is True


class TestCliModuleSize:
    """Tests for the CLI module-size command."""

    def test_module_size_file_under_limit(self, tmp_path: Path, capfd: Any) -> None:
        """Check a file under the line limit."""
        # Create a small file
        small_file = tmp_path / "small.py"
        small_file.write_text("x = 1\n y = 2\n", encoding="utf-8")

        sys.argv = ["pc-sdlc", "module-size", str(small_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "module-size"
        # No violations expected
        assert receipt["violations"] == [] or len(receipt["violations"]) == 0

    def test_module_size_file_over_limit(self, tmp_path: Path, capfd: Any) -> None:
        """Check a file over the line limit."""
        # Create a file with 401 lines
        lines = [f"line {i}\n" for i in range(401)]
        large_file = tmp_path / "large.py"
        large_file.write_text("".join(lines), encoding="utf-8")

        sys.argv = ["pc-sdlc", "module-size", str(large_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "module-size"
        violations = receipt.get("violations", [])
        assert len(violations) >= 1
        assert violations[0]["is_violation"] is True


class TestCliGenerate:
    """Tests for the CLI generate command."""

    def test_generate_skill_pack(self, tmp_path: Path, capfd: Any) -> None:
        """Generate a skill pack."""
        sys.argv = ["pc-sdlc", "generate", "TestSkill", str(tmp_path)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 0

        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "generate"
        assert receipt["name"] == "TestSkill"
        assert "bundle_path" in receipt


class TestCliErrorHandling:
    """Tests for CLI error handling."""

    def test_no_command_emits_json_error(self, capfd: Any, monkeypatch: Any) -> None:
        """Running with no command emits JSON error to stdout."""
        # Monkeypatch argv
        monkeypatch.setattr("sys.argv", ["pc-sdlc"])
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1

        assert exit_code == 1

        stdout = capfd.readouterr().out
        # Should be valid JSON even on error (INV-STDOUT-JSON)
        receipt = json.loads(stdout)
        assert "error" in receipt


def test_end_to_end_analyze_diff(capfd: Any, tmp_path: Path) -> None:
    """End-to-end test: spec -> diff -> traceability report."""
    # Create a spec with 3 requirements
    skill_md = tmp_path / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "title: PyCentric Skill\n"
        "section: 1\n"
        "---\n\n"
        "# Description\n\n"
        "A test PyCentric skill\n\n"
        "# Requirements\n\n"
        "- REQ-0001: User authentication\n"
        "- REQ-0002: Session management\n"
        "- REQ-0003: Password policy\n"
        "- REQ-0004: Account recovery\n",
        encoding="utf-8",
    )

    # Create a diff that only mentions 1 of the 4 requirements
    diff_text = "--- a/auth.py\n+++ b/auth.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
    diff_file = tmp_path / "diff.patch"
    diff_file.write_text(diff_text, encoding="utf-8")

    # Run analyze-diff
    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 0

    stdout = capfd.readouterr().out
    receipt = json.loads(stdout)

    # 1 requirement traced (REQ-0001), 3 missing
    assert receipt["has_missing_traces"] is True
    missing = receipt.get("missing_traces", [])
    # 4 requirements - 1 mentioned = 3 missing
    assert len(missing) == 3
    # Check traceability score
    score = receipt.get("traceability_score", 0)
    # 1 of 4 = 25%
    assert score == 25 or score == round(25.0)


def test_full_pipeline_generate_check_analyze(tmp_path: Path, capfd: Any) -> None:
    """Test the full pipeline: generate -> check spec -> analyze diff."""
    # Step 1: Generate a skill pack
    sys.argv = ["pc-sdlc", "generate", "PipelineTest", str(tmp_path)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0

    # Step 2: Check the spec
    skill_md = tmp_path / "SKILL.md"
    assert skill_md.exists()

    sys.argv = ["pc-sdlc", "check-spec", str(skill_md)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0

    # Step 3: Create a partial diff and analyze
    diff_text = "--- a/test.py\n+++ b/test.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
    diff_file = tmp_path / "diff.patch"
    diff_file.write_text(diff_text, encoding="utf-8")

    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0


# ============================================================================
# Additional coverage tests for missing branches
# ============================================================================


class TestZarConversionsExtended:
    """Extended tests for ZAR money conversions."""

    def test_zar_cents_to_ron_negative_raises(self) -> None:
        """Negative cents should raise ValueError."""
        with pytest.raises(ValueError, match="Money cannot be negative"):
            zar_cents_to_ron(-1)

    def test_zar_ron_to_cents_negative_raises(self) -> None:
        """Negative rand should raise ValueError."""
        with pytest.raises(ValueError, match="Money cannot be negative"):
            zar_ron_to_cents(-1.0)

    def test_zar_ron_to_cents_zero(self) -> None:
        """Zero rand should convert to zero cents."""
        cents = zar_ron_to_cents(0.0)
        assert cents == 0


class TestMarkdownSpecParserExtended:
    """Extended tests for MarkdownSpecParser edge cases."""

    def test_parse_malformed_front_matter(self, tmp_path: Path) -> None:
        """Parse front-matter that doesn't have closing ---."""
        parser = MarkdownSpecParser()
        content = "---\ntitle: Test\nNo closing delimiter"
        path = tmp_path / "malformed.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should treat entire content as body
        assert len(spec.requirements) == 0

    def test_parse_front_matter_with_comments(self, tmp_path: Path) -> None:
        """Parse front-matter with comment lines."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Test\n"
            "# This is a comment\n"
            "author: Me\n"
            "---\n\n"
            "- REQ-0001: Do something\n"
        )
        path = tmp_path / "with_comments.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        assert spec.metadata.get("title") == "Test"
        assert spec.metadata.get("author") == "Me"
        assert len(spec.requirements) == 1

    def test_extract_requirements_invalid_id(self, tmp_path: Path) -> None:
        """Extract requirement with invalid ID (REQ-0000) falls back to raw ID."""
        parser = MarkdownSpecParser()
        # REQ-0000 is invalid (zero suffix) but matches the regex
        content = "- REQ-0000: Some description\n"
        path = tmp_path / "invalid_id.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should still create requirement with raw ID
        assert len(spec.requirements) == 1
        assert spec.requirements[0].id == "REQ-0000"

    def test_extract_standalone_req_id(self, tmp_path: Path) -> None:
        """Extract standalone REQ-XXXX without colon."""
        parser = MarkdownSpecParser()
        content = "REQ-0001 Some description text\n"
        path = tmp_path / "standalone.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        assert len(spec.requirements) == 1
        assert spec.requirements[0].id == "REQ-0001"

    def test_parse_invalid_section_in_front_matter(self, tmp_path: Path) -> None:
        """Parse front-matter with non-integer section."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Test\n"
            "section: not-a-number\n"
            "---\n\n"
            "- REQ-0001: Do something\n"
        )
        path = tmp_path / "invalid_section.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should not crash, section just not added to metadata
        assert "default_section" not in spec.metadata

    def test_parse_requirements_in_front_matter(self, tmp_path: Path) -> None:
        """Parse requirements listed in front-matter."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Test\n"
            "requirements: REQ-0001, REQ-0002, REQ-0003\n"
            "---\n\n"
            "# Description\n\n"
            "No requirements in body\n"
        )
        path = tmp_path / "front_matter_reqs.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should extract requirements from front-matter
        assert len(spec.requirements) == 3
        ids = [r.id for r in spec.requirements]
        assert "REQ-0001" in ids
        assert "REQ-0002" in ids
        assert "REQ-0003" in ids

    def test_parse_requirements_in_front_matter_invalid_ids(self, tmp_path: Path) -> None:
        """Parse front-matter with some invalid requirement IDs."""
        parser = MarkdownSpecParser()
        content = (
            "---\n"
            "title: Test\n"
            "requirements: REQ-0001, INVALID, REQ-0002\n"
            "---\n\n"
        )
        path = tmp_path / "front_matter_invalid.md"
        path.write_text(content, encoding="utf-8")
        spec = parser.parse(path)
        # Should skip invalid IDs
        assert len(spec.requirements) == 2
        ids = [r.id for r in spec.requirements]
        assert "REQ-0001" in ids
        assert "REQ-0002" in ids


class TestGitDiffAnalyzerExtended:
    """Extended tests for GitDiffAnalyzer edge cases."""

    def test_analyze_empty_diff_with_module_checker(self, tmp_path: Path, monkeypatch: Any) -> None:
        """Analyze empty diff with module checker."""
        from pc_sdlc_agent_skills.domain import SpecModel
        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        checker = WalkDirModuleChecker()
        # Create a file that exceeds limit in the temp directory
        large_file = tmp_path / "large.py"
        large_file.write_text("\n".join([f"line {i}" for i in range(401)]) + "\n", encoding="utf-8")
        # Change to temp directory so relative paths work
        monkeypatch.chdir(tmp_path)
        # Pass the spec module path (which won't match)
        report = analyzer.analyze(spec, "", module_checker=checker)
        # Should not crash
        assert report is not None

    def test_analyze_diff_with_module_violations(self, tmp_path: Path, monkeypatch: Any) -> None:
        """Analyze diff with module size violations in changed files."""
        from pc_sdlc_agent_skills.domain import SpecModel
        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        checker = WalkDirModuleChecker()
        # Change to temp directory so relative paths work
        monkeypatch.chdir(tmp_path)
        # Create a large file in a subdirectory matching the diff path
        large_file = tmp_path / "b" / "large.py"
        large_file.parent.mkdir(parents=True)
        large_file.write_text("\n".join([f"line {i}" for i in range(401)]) + "\n", encoding="utf-8")
        # Diff that references the file (using b/ prefix as extracted by _extract_changed_files)
        diff_text = "--- a/large.py\n+++ b/large.py\n@@ -1,1 +1,1 @@\n-old\n+new\n"
        report = analyzer.analyze(spec, diff_text, module_checker=checker)
        # Should detect module violation
        assert len(report.modules_exceeding_limit) >= 1

    def test_analyze_diff_with_missing_traces_report(self, tmp_path: Path) -> None:
        """Analyze diff produces report text for missing traces."""
        from pc_sdlc_agent_skills.domain import Requirement, SpecModel
        spec = SpecModel(requirements=[Requirement(id="REQ-0001", section=1, text="Do it")])
        analyzer = GitDiffAnalyzer()
        diff_text = "--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,1 @@\n-old\n+new\n"
        report = analyzer.analyze(spec, diff_text)
        assert "Missing traceability" in report.report
        assert "REQ-0001" in report.report

    def test_analyze_diff_with_scope_creep_report(self, tmp_path: Path) -> None:
        """Analyze diff produces report text for scope creep."""
        from pc_sdlc_agent_skills.domain import SpecModel
        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        diff_text = "Implement all features and more"
        report = analyzer.analyze(spec, diff_text)
        assert "Scope creep phrases detected" in report.report

    def test_analyze_diff_with_module_violations_report(self, tmp_path: Path, monkeypatch: Any) -> None:
        """Analyze diff produces report text for module violations."""
        from pc_sdlc_agent_skills.domain import SpecModel
        spec = SpecModel(requirements=[])
        analyzer = GitDiffAnalyzer()
        checker = WalkDirModuleChecker()
        # Change to temp directory so relative paths work
        monkeypatch.chdir(tmp_path)
        large_file = tmp_path / "b" / "large.py"
        large_file.parent.mkdir(parents=True)
        large_file.write_text("\n".join([f"line {i}" for i in range(401)]) + "\n", encoding="utf-8")
        diff_text = "--- a/large.py\n+++ b/large.py\n@@ -1,1 +1,1 @@\n-old\n+new\n"
        report = analyzer.analyze(spec, diff_text, module_checker=checker)
        assert "Module size violations" in report.report

    def test_extract_changed_files_various_formats(self) -> None:
        """Extract changed files from various diff formats."""
        analyzer = GitDiffAnalyzer()
        # Unified diff format (--- a/... +++ b/...)
        diff1 = "--- a/file1.py\n+++ b/file1.py\n@@ -1,1 +1,1 @@\n-old\n+new\n"
        files1 = analyzer._extract_changed_files(diff1)
        assert "b/file1.py" in files1

        # diff --git format
        diff2 = "diff --git a/file2.py b/file2.py\n--- a/file2.py\n+++ b/file2.py\n"
        files2 = analyzer._extract_changed_files(diff2)
        assert "b/file2.py" in files2

        # Skip /dev/null
        diff3 = "--- /dev/null\n+++ b/new_file.py\n@@ -0,0 +1,1 @@\n+new\n"
        files3 = analyzer._extract_changed_files(diff3)
        assert "/dev/null" not in files3
        assert "b/new_file.py" in files3

    def test_extract_mentioned_requirement_ids_file_read_error(self, tmp_path: Path) -> None:
        """Extract requirement IDs handles file read errors gracefully."""
        analyzer = GitDiffAnalyzer()
        # File that doesn't exist
        diff_text = "--- a/missing.py\n+++ b/missing.py\n@@ -1,1 +1,1 @@\n-REQ-0001\n+REQ-0002\n"
        changed_files = ["missing.py"]
        mentioned = analyzer._extract_mentioned_requirement_ids(diff_text, changed_files)
        # Should still find IDs from diff text
        assert "REQ-0001" in mentioned
        assert "REQ-0002" in mentioned


class TestWalkDirModuleCheckerExtended:
    """Extended tests for WalkDirModuleChecker edge cases."""

    def test_check_file_read_error(self, tmp_path: Path, monkeypatch: Any) -> None:
        """Check handles file read errors gracefully."""
        checker = WalkDirModuleChecker()
        test_file = tmp_path / "test.py"
        test_file.write_text("x = 1\n", encoding="utf-8")

        # Monkeypatch _count_lines to raise exception
        def failing_count_lines(file_path):
            raise OSError("Permission denied")

        monkeypatch.setattr(checker, "_count_lines", failing_count_lines)
        violations = checker.check(test_file)
        assert violations == []

    def test_count_lines_read_error(self, tmp_path: Path) -> None:
        """Count lines handles read errors."""
        checker = WalkDirModuleChecker()
        # Non-existent file
        count = checker._count_lines(tmp_path / "nonexistent.py")
        assert count == 0


class TestTarGzBundleWriterExtended:
    """Extended tests for TarGzBundleWriter edge cases."""

    def test_write_bundle_without_tar_gz_extension(self, tmp_path: Path) -> None:
        """Write bundle adds .tar.gz extension if missing."""
        writer = TarGzBundleWriter()
        pack = {"name": "test", "version": "0.1.0"}
        output = tmp_path / "test-pack"  # No extension
        result_path = writer.write(pack, output)
        assert result_path.name.endswith(".tar.gz")
        assert result_path.exists()


class TestSkillPackGeneratorExtended:
    """Extended tests for SkillPackGenerator edge cases."""

    def test_generate_creates_files_in_existing_dir(self, tmp_path: Path) -> None:
        """Generate creates SKILL.md and tests dir in existing target."""
        generator = SkillPackGenerator()
        # Create target dir first
        target = tmp_path / "existing"
        target.mkdir()

        generator.generate("My Skill", target)

        # Should create SKILL.md
        skill_md = target / "SKILL.md"
        assert skill_md.exists()
        content = skill_md.read_text(encoding="utf-8")
        assert "My Skill" in content

        # Should create tests dir
        tests_dir = target / "tests"
        assert tests_dir.is_dir()

    def test_generate_does_not_overwrite_existing_skill_md(self, tmp_path: Path) -> None:
        """Generate does not overwrite existing SKILL.md."""
        generator = SkillPackGenerator()
        target = tmp_path / "existing"
        target.mkdir()
        # Pre-create SKILL.md
        existing = target / "SKILL.md"
        existing.write_text("---\ntitle: Existing\n---\n", encoding="utf-8")

        generator.generate("New Skill", target)

        # Should keep existing content
        content = existing.read_text(encoding="utf-8")
        assert "Existing" in content
        assert "New Skill" not in content


class TestGitHookInstallerExtended:
    """Extended tests for GitHookInstaller edge cases."""

    def test_install_hooks_no_git_dir(self, tmp_path: Path) -> None:
        """Install hooks does nothing if .git/hooks doesn't exist."""
        installer = GitHookInstaller()
        # No .git directory
        installer.install_hooks(tmp_path)
        # Should not crash

    def test_install_hooks_creates_hook(self, tmp_path: Path) -> None:
        """Install hooks creates pre-commit hook."""
        installer = GitHookInstaller()
        # Create .git/hooks directory
        hook_dir = tmp_path / ".git" / "hooks"
        hook_dir.mkdir(parents=True)

        installer.install_hooks(tmp_path)

        hook_path = hook_dir / "pre-commit"
        assert hook_path.exists()
        assert hook_path.stat().st_mode & 0o111  # executable
        content = hook_path.read_text(encoding="utf-8")
        assert "spec-to-diff traceability" in content


class TestCliCheckSpecExtended:
    """Extended tests for CLI check-spec command."""

    def test_check_spec_nonexistent_file(self, tmp_path: Path, capfd: Any) -> None:
        """Check nonexistent spec file returns error."""
        sys.argv = ["pc-sdlc", "check-spec", str(tmp_path / "nonexistent.md")]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt
        assert "not found" in receipt["error"]


class TestCliAnalyzeDiffExtended:
    """Extended tests for CLI analyze-diff command."""

    def test_analyze_diff_nonexistent_spec(self, tmp_path: Path, capfd: Any) -> None:
        """Analyze diff with nonexistent spec returns error."""
        diff_file = tmp_path / "diff.patch"
        diff_file.write_text("some diff", encoding="utf-8")
        sys.argv = ["pc-sdlc", "analyze-diff", str(tmp_path / "nonexistent.md"), str(diff_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt

    def test_analyze_diff_nonexistent_diff(self, tmp_path: Path, capfd: Any) -> None:
        """Analyze diff with nonexistent diff returns error."""
        skill_md = tmp_path / "SKILL.md"
        skill_md.write_text("---\ntitle: Test\n---\n\n- REQ-0001: Do it\n", encoding="utf-8")
        sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(tmp_path / "nonexistent.patch")]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt

    def test_analyze_diff_exception_handling(self, tmp_path: Path, capfd: Any, monkeypatch: Any) -> None:
        """Analyze diff handles exceptions during analysis."""
        skill_md = tmp_path / "SKILL.md"
        skill_md.write_text("---\ntitle: Test\n---\n\n- REQ-0001: Do it\n", encoding="utf-8")
        diff_file = tmp_path / "diff.patch"
        diff_file.write_text("some diff", encoding="utf-8")

        # Monkeypatch parser to raise exception
        def failing_parse(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("Parse failed")

        monkeypatch.setattr("pc_sdlc_agent_skills.adapters.MarkdownSpecParser.parse", failing_parse)

        sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt
        assert "Parse failed" in receipt["error"]


class TestCliModuleSizeExtended:
    """Extended tests for CLI module-size command."""

    def test_module_size_nonexistent_path(self, tmp_path: Path, capfd: Any) -> None:
        """Module size check with nonexistent path returns error."""
        sys.argv = ["pc-sdlc", "module-size", str(tmp_path / "nonexistent.py")]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt

    def test_module_size_directory_path(self, tmp_path: Path, capfd: Any) -> None:
        """Module size check on directory counts all Python files."""
        (tmp_path / "file1.py").write_text("x = 1\n", encoding="utf-8")
        (tmp_path / "file2.py").write_text("\n".join([f"line {i}" for i in range(401)]) + "\n", encoding="utf-8")
        sys.argv = ["pc-sdlc", "module-size", str(tmp_path)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 0
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert receipt["command"] == "module-size"
        violations = receipt.get("violations", [])
        assert len(violations) >= 1

    def test_module_size_exception_handling(self, tmp_path: Path, capfd: Any, monkeypatch: Any) -> None:
        """Module size check handles exceptions."""
        test_file = tmp_path / "test.py"
        test_file.write_text("x = 1\n", encoding="utf-8")

        # Monkeypatch checker to raise exception
        def failing_check(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("Check failed")

        monkeypatch.setattr("pc_sdlc_agent_skills.adapters.WalkDirModuleChecker.check", failing_check)

        sys.argv = ["pc-sdlc", "module-size", str(test_file)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt
        assert "Check failed" in receipt["error"]


class TestCliGenerateExtended:
    """Extended tests for CLI generate command."""

    def test_generate_nonexistent_target_dir(self, tmp_path: Path, capfd: Any) -> None:
        """Generate with nonexistent target dir returns error."""
        sys.argv = ["pc-sdlc", "generate", "TestSkill", str(tmp_path / "nonexistent")]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt
        assert "not found" in receipt["error"]

    def test_generate_exception_handling(self, tmp_path: Path, capfd: Any, monkeypatch: Any) -> None:
        """Generate handles exceptions."""
        # Monkeypatch generator to raise exception
        def failing_generate(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("Generate failed")

        monkeypatch.setattr("pc_sdlc_agent_skills.adapters.SkillPackGenerator.generate", failing_generate)

        sys.argv = ["pc-sdlc", "generate", "TestSkill", str(tmp_path)]
        try:
            exit_code = main()
        except SystemExit:
            exit_code = 1
        assert exit_code == 1
        stdout = capfd.readouterr().out
        receipt = json.loads(stdout)
        assert "error" in receipt
        assert "Generate failed" in receipt["error"]


class TestCliMainExtended:
    """Extended tests for CLI main function."""

    def test_main_help_exits_zero(self, capfd: Any) -> None:
        """Main with --help exits cleanly."""
        sys.argv = ["pc-sdlc", "--help"]
        try:
            exit_code = main()
        except SystemExit as exc:
            assert exc.code == 0
            exit_code = exc.code
        assert exit_code == 0

    def test_main_invalid_command(self, capfd: Any) -> None:
        """Main with invalid command emits JSON error."""
        sys.argv = ["pc-sdlc", "invalid-command"]
        try:
            exit_code = main()
        except SystemExit as exc:
            exit_code = exc.code if exc.code else 1
        # argparse will print help and exit with 2
        # Our handler catches SystemExit and emits JSON
        assert exit_code != 0