# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-10

### Fixed
- Resolved all type checker (ty) errors:
  - Fixed `ModuleSizePort.check` calls with incorrect `str` argument (used `Path` instead)
  - Fixed `return report` bug in `diff_analyzer.py` (was returning string instead of TraceabilityReport)
  - Fixed test to handle `tar.extractfile()` returning `None`
- Fixed all complexity violations (ruff C901, radon, xenon) by refactoring:
  - Split `GitDiffAnalyzer.analyze` (was C/15) into `_create_empty_report`, `_check_module_sizes`, `_build_report_lines`
  - Split `MarkdownSpecParser.parse` (was B/10) into `_parse_requirement_line`, `_parse_standalone_req`, `_extract_requirements_from_body`, `_build_metadata`, `_parse_front_matter_requirements`
  - All functions now have complexity A or B (≤10)

### Changed
- Bumped version to 1.0.0 for GA release
- Removed invalid `spec.__class__.__module__` calls to module checker

### Compliance
- Zero ruff C901 complexity violations
- Zero radon cyclomatic complexity violations (max B)
- Zero xenon complexity violations
- Zero ty type errors
- Zero bandit security issues
- Zero gitleaks secrets
- Zero Unicode em-dash/en-dash violations