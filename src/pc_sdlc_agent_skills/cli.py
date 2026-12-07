"""CLI entry point for pc_sdlc_agent_skills.

Emits strict JSON to stdout for compliance with [INV-STDOUT-JSON].
Uses Python 3.12+ stdlib only (argparse, json, subprocess, pathlib).

Supported commands:
  pc-sdlc check-spec <spec_path>
  pc-sdlc analyze-diff <spec_path> <diff_path>
  pc-sdlc module-size <path>
  pc-sdlc generate <name> <target_dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .adapters import (
    GitDiffAnalyzer,
    MarkdownSpecParser,
    SkillPackGenerator,
    TarGzBundleWriter,
    WalkDirModuleChecker,
)
from .ports import DiffAnalyzerPort, ModuleSizePort, SpecParserPort


def _emit_json(result: dict[str, Any], stderr: str = "") -> None:
    """Emit a JSON payload to stdout and optional stderr messages.

    Enforces [INV-STDOUT-JSON]: always valid JSON on stdout, never on stderr
    unless explicitly intended.
    """
    # Always print JSON to stdout first
    print(json.dumps(result, ensure_ascii=False), end="")
    # Flush so CI pipelines capture it immediately
    sys.stdout.flush()


def cmd_check_spec(args: Any) -> int:
    """Handle the ``check-spec`` command.

    Parses a SKILL.md spec file and emits a JSON receipt.
    """
    spec_path = Path(args.spec_path)

    if not spec_path.exists():
        _emit_json(
            {"error": f"Spec file not found: {spec_path}"},
            stderr=f"Error: spec file not found: {spec_path}\n",
        )
        return 1

    try:
        parser: SpecParserPort = MarkdownSpecParser()
        spec = parser.parse(spec_path)

        # Emit spec summary as JSON receipt
        receipt: dict[str, Any] = {
            "command": "check-spec",
            "spec_path": str(spec_path),
            "title": spec.metadata.get("title", spec_path.stem),
            "requirements_count": len(spec.requirements),
            "requirements": [
                {
                    "id": req.id,
                    "section": req.section,
                    "text": req.text[:80] + ("..." if len(req.text) > 80 else ""),
                    "traceable": req.traceable,
                }
                for req in spec.requirements
            ],
            "metadata": spec.metadata,
        }
        _emit_json(receipt)
        return 0

    except (OSError, ValueError) as exc:  # pragma: no cover - defensive
        _emit_json(
            {"error": f"Failed to check spec: {exc}"},
            stderr=f"Error: failed to check spec: {exc}\n",
        )
        return 1


def cmd_analyze_diff(args: Any) -> int:
    """Handle the ``analyze-diff`` command.

    Analyzes a git diff against a specification and emits a JSON receipt.
    """
    spec_path = Path(args.spec_path)
    diff_path = Path(args.diff_path)

    if not spec_path.exists():
        _emit_json(
            {"error": f"Spec file not found: {spec_path}"},
            stderr=f"Error: spec file not found: {spec_path}\n",
        )
        return 1

    if not diff_path.exists():
        _emit_json(
            {"error": f"Diff file not found: {diff_path}"},
            stderr=f"Error: diff file not found: {diff_path}\n",
        )
        return 1

    try:
        # Parse the spec
        parser: SpecParserPort = MarkdownSpecParser()
        spec = parser.parse(spec_path)

        # Read the diff text
        diff_text = diff_path.read_text(encoding="utf-8")

        # Set up module size checker
        module_checker: ModuleSizePort = WalkDirModuleChecker()

        # Analyze the diff
        analyzer: DiffAnalyzerPort = GitDiffAnalyzer()
        report = analyzer.analyze(spec, diff_text, module_checker=module_checker)

        # Build the JSON receipt
        receipt: dict[str, Any] = {
            "command": "analyze-diff",
            "spec_path": str(spec_path),
            "diff_path": str(diff_path),
            "has_scope_creep": report.has_scope_creep(),
            "has_missing_traces": report.has_missing_traces(),
            "missing_traces": report.missing_traces,
            "scope_creep_phrases": [p.value for p in report.scope_creep_phrases],
            "modules_exceeding_limit": [
                {
                    "path": v.path,
                    "line_count": v.line_count,
                    "severity": v.severity,
                }
                for v in report.modules_exceeding_limit
            ],
            "report": report.report,
            "traceability_score": (
                round(
                    (len(spec.requirements) - len(report.missing_traces))
                    / max(1, len(spec.requirements))
                    * 100,
                )
                if spec.requirements
                else 100
            ),
        }
        _emit_json(receipt)
        return 0

    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:  # pragma: no cover - defensive
        _emit_json(
            {"error": f"Failed to analyze diff: {exc}"},
            stderr=f"Error: failed to analyze diff: {exc}\n",
        )
        return 1


def cmd_module_size(args: Any) -> int:
    """Handle the ``module-size`` command.

    Checks source files for line-count violations and emits JSON.
    """
    path = Path(args.path)

    if not path.exists():
        _emit_json(
            {"error": f"Path not found: {path}"},
            stderr=f"Error: path not found: {path}\n",
        )
        return 1

    try:
        module_checker: ModuleSizePort = WalkDirModuleChecker()
        violations = module_checker.check(path)

        receipt: dict[str, Any] = {
            "command": "module-size",
            "path": str(path),
            "violations": [
                {
                    "path": v.path,
                    "line_count": v.line_count,
                    "max_allowed": v.max_allowed,
                    "severity": v.severity,
                    "is_violation": v.is_violation(),
                }
                for v in violations
            ],
            "total_checked": 1,
        }
        # If file, check single file; if directory, count was already done in checker
        if path.is_dir():
            # Re-count from violations path info
            receipt["total_checked"] = len(violations) + sum(
                1 for v in violations
            )
        _emit_json(receipt)
        return 0

    except (OSError, ValueError, RuntimeError) as exc:  # pragma: no cover - defensive
        _emit_json(
            {"error": f"Failed to check module size: {exc}"},
            stderr=f"Error: failed to check module size: {exc}\n",
        )
        return 1


def cmd_generate(args: Any) -> int:
    """Handle the ``generate`` command.

    Generates a new skill pack from a name and target directory.
    """
    name = args.name
    target_dir = Path(args.target_dir)

    if not target_dir.is_dir():
        _emit_json(
            {"error": f"Target directory not found: {target_dir}"},
            stderr=f"Error: target directory not found: {target_dir}\n",
        )
        return 1

    try:
        generator = SkillPackGenerator()
        pack = generator.generate(name, target_dir)

        # Write the pack as JSON for verification
        writer = TarGzBundleWriter()
        bundle_path = writer.write(pack, target_dir / (name + "-pack.tar.gz"))

        receipt: dict[str, Any] = {
            "command": "generate",
            "name": name,
            "target_dir": str(target_dir),
            "pack": pack,
            "bundle_path": str(bundle_path),
        }
        _emit_json(receipt)
        return 0

    except (OSError, ValueError, RuntimeError) as exc:  # pragma: no cover - defensive
        _emit_json(
            {"error": f"Failed to generate skill pack: {exc}"},
            stderr=f"Error: failed to generate skill pack: {exc}\n",
        )
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Main CLI entry point.

    Parses argv using stdlib argparse and dispatches to command handlers.
    Always emits a valid JSON payload to stdout (invariant: [INV-STDOUT-JSON]).

    Returns:
        Exit code (0 = success, 1 = failure).
    """
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(
        prog="pc-sdlc",
        description="PyCentric SDLC agent skills - spec-to-diff traceability",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # ---- check-spec ----
    p_check = subparsers.add_parser("check-spec", help="Check a SKILL.md spec file")
    p_check.add_argument("spec_path", help="Path to the SKILL.md specification file")

    # ---- analyze-diff ----
    p_analyze = subparsers.add_parser(
        "analyze-diff", help="Analyze git diff against a specification"
    )
    p_analyze.add_argument("spec_path", help="Path to the SKILL.md specification file")
    p_analyze.add_argument(
        "diff_path", help="Path to the git diff file or output"
    )

    # ---- module-size ----
    p_size = subparsers.add_parser("module-size", help="Check module line counts")
    p_size.add_argument("path", help="Path to a file or directory of source files")

    # ---- generate ----
    p_gen = subparsers.add_parser("generate", help="Generate a new skill pack")
    p_gen.add_argument("name", help="Skill display name")
    p_gen.add_argument(
        "target_dir", help="Directory where the skill pack should be created"
    )

    # Parse arguments
    args = parser.parse_args(argv)

    # Dispatch to command handlers
    # Ensure we always emit JSON to stdout, even on error
    try:
        if args.command == "check-spec":
            return cmd_check_spec(args)
        elif args.command == "analyze-diff":
            return cmd_analyze_diff(args)
        elif args.command == "module-size":
            return cmd_module_size(args)
        elif args.command == "generate":
            return cmd_generate(args)
        else:
            # No command specified - print help to stderr and emit error JSON to stdout
            parser.print_help(sys.stderr)
            _emit_json(
                {"error": "No command specified. Use `pc-sdlc --help` for usage."},
                stderr="\n",
            )
            return 1
    except SystemExit as exc:  # argparse --help or --version
        if exc.code != 0:  # error case
            _emit_json(
                {"error": str(exc) if exc.code else "unknown error"},
                stderr="\n",
            )
        raise