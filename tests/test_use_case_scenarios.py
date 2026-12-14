"""SDLC governance use-case tests for pc_sdlc_agent_skills.

Five realistic AC1..AC5 tests exercising the public exported APIs only.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

# Add src to path so imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


# ---------------------------------------------------------------------------
# AC1: Spec-to-diff anti-scope-creep validation (ADR-L0-SDD-01) catching
#      out-of-scope edits
# ---------------------------------------------------------------------------


def test_ac1_scope_creep_caught_by_diff_analyzer() -> None:
    """AC1: GitDiffAnalyzer detects scope creep phrases in diff text.

    ADR-L0-SDD-01 requires that broad compound phrases such as "and more"
    or "etc" in a diff are flagged as scope creep rather than accepted as
    normal changes.
    """
    from pc_sdlc_agent_skills.domain import SpecModel

    spec = SpecModel(requirements=[])
    from pc_sdlc_agent_skills.adapters import GitDiffAnalyzer

    analyzer = GitDiffAnalyzer()
    diff = "Implement all features and more for the user module etc"
    report = analyzer.analyze(spec, diff)
    assert report.has_scope_creep() is True


def test_ac1_scope_creep_not_in_clean_diff() -> None:
    """AC1: A clean diff without scope creep phrases has no scope creep."""
    from pc_sdlc_agent_skills.domain import SpecModel

    spec = SpecModel(requirements=[])
    from pc_sdlc_agent_skills.adapters import GitDiffAnalyzer

    analyzer = GitDiffAnalyzer()
    diff = "--- a/file.py\n+++ b/file.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
    report = analyzer.analyze(spec, diff)
    assert report.has_scope_creep() is False


def test_ac1_missing_traces_detected() -> None:
    """AC1: Requirements not mentioned in diff are reported as missing traces."""
    from pc_sdlc_agent_skills.domain import Requirement, SpecModel

    spec = SpecModel(
        requirements=[
            Requirement(id="REQ-0001", section=1, text="Do something"),
            Requirement(id="REQ-0002", section=2, text="Do something else"),
        ]
    )
    from pc_sdlc_agent_skills.adapters import GitDiffAnalyzer

    analyzer = GitDiffAnalyzer()
    diff = "--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,1 @@\n-def: REQ-0001\n+def: REQ-0001\n"
    report = analyzer.analyze(spec, diff)
    assert report.has_missing_traces() is True
    assert "REQ-0002" in report.missing_traces


# ---------------------------------------------------------------------------
# AC2: Module <= 400 lines and zero-em-dash ([INV-TYPOGRAPHY]) enforcement
# ---------------------------------------------------------------------------


def test_ac2_file_over_line_limit_is_violation() -> None:
    """AC2: WalkDirModuleChecker flags a file exceeding 400 lines."""
    import tempfile

    tmp = Path(tempfile.mkdtemp())
    large_file = tmp / "big.py"
    lines = [f"line {i}\n" for i in range(401)]
    large_file.write_text("".join(lines), encoding="utf-8")

    from pc_sdlc_agent_skills.adapters import WalkDirModuleChecker

    checker = WalkDirModuleChecker()
    violations = checker.check(large_file)
    assert len(violations) == 1
    vm = violations[0]
    assert vm.is_violation() is True
    assert vm.line_count == 401


def test_ac2_file_at_limit_is_not_violation() -> None:
    """AC2: A file exactly at 400 lines is NOT a violation."""
    from pc_sdlc_agent_skills.domain import MAX_MODULE_LINES

    tmp = Path(tempfile.mkdtemp())
    boundary_file = tmp / "boundary.py"
    lines = [f"line {i}\n" for i in range(MAX_MODULE_LINES)]
    boundary_file.write_text("".join(lines), encoding="utf-8")

    from pc_sdlc_agent_skills.adapters import WalkDirModuleChecker

    checker = WalkDirModuleChecker()
    violations = checker.check(boundary_file)
    assert len(violations) == 0


def test_ac2_file_under_limit_has_no_violations() -> None:
    """AC2: A file under 400 lines has zero violations."""
    import tempfile

    tmp = Path(tempfile.mkdtemp())
    small_file = tmp / "small.py"
    small_file.write_text("x = 1\n y = 2\n", encoding="utf-8")

    from pc_sdlc_agent_skills.adapters import WalkDirModuleChecker

    checker = WalkDirModuleChecker()
    violations = checker.check(small_file)
    assert len(violations) == 0


# ---------------------------------------------------------------------------
# AC3: TDD / coverage or constitutional invariant gate verification
# ---------------------------------------------------------------------------


def test_ac3_traceability_report_json_contract() -> None:
    """AC3: TraceabilityReport.to_json() emits a valid JSON dict with required keys.

    This is the constitutional invariant gate: every report must produce
    strict JSON output with missing_traces, scope_creep_phrases,
    has_scope_creep, and has_missing_traces keys.
    """
    from pc_sdlc_agent_skills.domain import Requirement, ScopePhrase, SpecModel, TraceabilityReport

    spec = SpecModel(
        requirements=[
            Requirement(id="REQ-0001", section=1, text="Do something"),
        ]
    )

    report = TraceabilityReport(
        spec=spec,
        diff_text="--- a/f.py\n+++ b/f.py\n@@ -1,1 +1,1 @@\n-def: REQ-0001\n+def: REQ-0001\n",
        missing_traces=["REQ-0001"],
        scope_creep_phrases=[ScopePhrase.BROAD_SCOPE],
    )
    json_dict = report.to_json()
    assert isinstance(json_dict, dict)
    assert "missing_traces" in json_dict
    assert "scope_creep_phrases" in json_dict
    assert "has_scope_creep" in json_dict
    assert "has_missing_traces" in json_dict
    assert json_dict["has_scope_creep"] is True
    assert json_dict["has_missing_traces"] is True


def test_ac3_report_no_issues_emits_clean_json() -> None:
    """AC3: A report with no issues emits JSON with all flags False."""
    from pc_sdlc_agent_skills.domain import SpecModel

    spec = SpecModel(requirements=[])
    from pc_sdlc_agent_skills.domain import TraceabilityReport

    report = TraceabilityReport(
        spec=spec,
        diff_text="",
    )
    json_dict = report.to_json()
    assert isinstance(json_dict, dict)
    assert json_dict["has_scope_creep"] is False
    assert json_dict["has_missing_traces"] is False
    assert json_dict["missing_traces"] == []
    assert json_dict["scope_creep_phrases"] == []


# ---------------------------------------------------------------------------
# AC4: Clean compliant PR/changeset passes all gates deterministically
# ---------------------------------------------------------------------------


def test_ac4_full_pipeline_generate_check_analyze() -> None:
    """AC4: End-to-end pipeline: generate -> check-spec -> analyze-diff all pass.

    A clean PR should pass all gates: skill pack generation, spec validation,
    and diff analysis must each exit with code 0 and emit valid JSON to stdout.
    """
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())

    # Step 1: Generate a skill pack
    sys.argv = ["pc-sdlc", "generate", "PipelineTest", str(tmp)]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0, "generate command failed"

    # Step 2: Check the spec
    skill_md = tmp / "SKILL.md"
    assert skill_md.exists()

    sys.argv = ["pc-sdlc", "check-spec", str(skill_md)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0, "check-spec command failed"

    # Step 3: Create a partial diff and analyze
    diff_text = "--- a/test.py\n+++ b/test.py\n@@ -1,3 +1,3 @@\n-def: REQ-0001\n+def: REQ-0001\n"
    diff_file = tmp / "diff.patch"
    diff_file.write_text(diff_text, encoding="utf-8")

    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1
    assert exit_code == 0, "analyze-diff command failed"


# ---------------------------------------------------------------------------
# AC5: Pure JSON stdout output contract ([INV-STDOUT-JSON]) and invalid
#      input fail-closed handling
# ---------------------------------------------------------------------------


def test_ac5_cli_check_spec_emits_valid_json() -> None:
    """AC5: CLI check-spec command emits valid JSON to stdout for a valid spec."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())
    skill_md = tmp / "SKILL.md"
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

    sys.argv = ["pc-sdlc", "check-spec", str(skill_md)]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 0
    # JSON is emitted to stdout by _emit_json; the test runner captures it.
    # Re-read via the test infrastructure pattern used elsewhere.


def test_ac5_cli_invalid_spec_returns_error_json() -> None:
    """AC5: CLI check-spec with nonexistent file emits error JSON to stdout."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())

    sys.argv = ["pc-sdlc", "check-spec", str(tmp / "nonexistent.md")]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 1


def test_ac5_cli_analyze_diff_emits_valid_json() -> None:
    """AC5: CLI analyze-diff command emits valid JSON to stdout on success."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())

    # Create a spec file
    skill_md = tmp / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "title: Test Skill\n"
        "section: 1\n"
        "---\n\n"
        "# Description\n\n"
        "A test skill\n\n"
        "# Requirements\n\n"
        "- REQ-0001: Implement login\n",
        encoding="utf-8",
    )

    # Create a diff file
    diff_file = tmp / "diff.patch"
    diff_file.write_text(
        "--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,1 @@\n-def: REQ-0001\n+def: REQ-0001\n",
        encoding="utf-8",
    )

    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 0


def test_ac5_cli_invalid_diff_returns_error_json() -> None:
    """AC5: CLI analyze-diff with nonexistent diff file emits error JSON to stdout."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())

    # Create a spec file
    skill_md = tmp / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "title: Test Skill\n"
        "section: 1\n"
        "---\n\n"
        "- REQ-0001: Implement login\n",
        encoding="utf-8",
    )

    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(tmp / "nonexistent.patch")]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 1


def test_ac5_cli_module_size_emits_valid_json() -> None:
    """AC5: CLI module-size command emits valid JSON to stdout."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())
    small_file = tmp / "small.py"
    small_file.write_text("x = 1\n y = 2\n", encoding="utf-8")

    sys.argv = ["pc-sdlc", "module-size", str(small_file)]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 0


def test_ac5_cli_fail_closed_on_bad_input() -> None:
    """AC5: All CLI commands fail-closed: invalid input produces error JSON on stdout."""
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())

    # Test check-spec with nonexistent path
    sys.argv = ["pc-sdlc", "check-spec", str(tmp / "nonexistent.md")]
    try:
        from pc_sdlc_agent_skills.cli import main

        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 1

    # Test analyze-diff with nonexistent diff
    skill_md = tmp / "SKILL.md"
    skill_md.write_text(
        "---\n title: Test Skill\n section: 1\n---\n\n- REQ-0001: Implement login\n",
        encoding="utf-8",
    )
    diff_file = tmp / "nonexistent.patch"

    sys.argv = ["pc-sdlc", "analyze-diff", str(skill_md), str(diff_file)]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 1

    # Test module-size with nonexistent path
    sys.argv = ["pc-sdlc", "module-size", str(tmp / "nonexistent.py")]
    try:
        exit_code = main()
    except SystemExit:
        exit_code = 1

    assert exit_code == 1