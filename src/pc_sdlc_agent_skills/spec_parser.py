"""Markdown specification parser adapter.

Implements SpecParserPort using stdlib only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .domain import (
    Requirement,
    SpecModel,
    parse_requirement_id,
    parse_text_traceable,
)

# ---------------------------------------------------------------------------
# MarkdownSpecParser \u2014 implements SpecParserPort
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

        # Find the closing ---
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

    def _extract_requirements_from_body(self, body: str) -> list[Requirement]:
        """Extract Requirement objects from the body text.

        Looks for lines matching: REQ-XXXX: description
        or:  - REQ-XXXX: description
        """
        requirements: list[Requirement] = []
        for line in body.splitlines():
            line_stripped = line.strip()
            # Match "REQ-XXXX: ..." at start of line (possibly with leading
            # whitespace or bullet prefix)
            m = re.match(r"^[*-]?\s*(REQ-\d+):\s*(.*)", line_stripped)
            if m:
                req_id_str = m.group(1)
                req_text = m.group(2).strip()
                try:
                    req_id = parse_requirement_id(req_id_str)
                except ValueError:
                    req_id = req_id_str
                requirements.append(
                    Requirement(
                        id=req_id,
                        section=0,
                        text=req_id_str + ": " + req_text if req_text else req_id_str,
                        traceable=parse_text_traceable(req_text),
                    )
                )
            # Also try standalone REQ-XXXX in line (no colon)
            mm = self._REQ_ID_PATTERN.search(line_stripped)
            if mm and not m:  # avoid double-matching when colon form matched
                req_id_str = mm.group(0)
                # Take the rest of the line as text
                rest = line_stripped[len(req_id_str):].strip()
                requirements.append(
                    Requirement(
                        id=req_id_str,
                        section=0,
                        text=req_id_str + ": " + rest if rest else req_id_str,
                        traceable=parse_text_traceable(rest),
                    )
                )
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

        # Build metadata from front-matter, excluding known keys
        metadata: dict[str, Any] = {}
        for key, val in fm.items():
            key_lower = key.lower()
            if key_lower not in {"requirements", "req", "section"}:
                metadata[key] = val

        # Try to parse section number from front-matter
        if "section" in fm:
            try:
                metadata["default_section"] = int(fm["section"])
            except ValueError:
                pass

        spec = SpecModel(requirements=requirements, metadata=metadata)

        # If no requirements were found via pattern, also check for
        # explicitly listed requirements in front-matter
        if not requirements and "requirements" in fm:
            req_list = fm["requirements"]
            # Try to parse as comma-separated IDs
            ids = [s.strip() for s in req_list.split(",")]
            for rid in ids:
                try:
                    parsed_id = parse_requirement_id(rid)
                    spec.add_requirement(
                        Requirement(
                            id=parsed_id,
                            section=metadata.get("default_section", 1),
                            text=rid,
                            traceable=True,
                        )
                    )
                except ValueError:
                    pass

        return spec