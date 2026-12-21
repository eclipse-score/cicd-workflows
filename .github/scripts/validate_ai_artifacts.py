# *******************************************************************************
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Apache License Version 2.0 which is available at
# https://www.apache.org/licenses/LICENSE-2.0
#
# SPDX-License-Identifier: Apache-2.0
# *******************************************************************************

"""Validate AI artifacts (SKILL.md skills and MCP manifests) in a checkout.

Usage: validate_ai_artifacts.py [ROOT]

Exits 1 when any artifact fails a check. Failures are also printed as GitHub
error annotations so they appear on the pull request.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

MAX_NAME_LENGTH = 64
MAX_BODY_TOKENS = 5000
CHARS_PER_TOKEN = 4
REQUIRED_SKILL_FIELDS = ("version", "owner", "last_reviewed")
# Fixture directories and vendored or build output are never treated as artifacts.
SKIPPED_DIR_NAMES = {
    ".git",
    ".venv",
    ".cicd-workflows",
    "node_modules",
    "_build",
    "evals",
}
RELATIVE_PATH_RE = re.compile(r"(?<![\w./-])((?:scripts|references)/[\w./-]*[\w])")


def _is_skipped(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts[:-1]
    return any(
        part in SKIPPED_DIR_NAMES or part.startswith("bazel-") for part in parts
    )


def find_files(root: Path, file_name: str) -> Iterator[Path]:
    for path in sorted(root.rglob(file_name)):
        if path.is_file() and not _is_skipped(path, root):
            yield path


def split_frontmatter(text: str) -> tuple[str | None, str]:
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 3)
    if end == -1:
        return None, text
    rest = text[end + len("\n---") :]
    body = rest[1:] if rest.startswith("\n") else rest
    return text[4:end], body


def _lookup(meta: dict[str, Any], key: str) -> Any:
    if key in meta:
        return meta[key]
    nested = meta.get("metadata")
    if isinstance(nested, dict):
        return nested.get(key)
    return None


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _check_last_reviewed(value: Any) -> str | None:
    if isinstance(value, dt.date):
        return None
    if isinstance(value, str):
        try:
            dt.date.fromisoformat(value)
        except ValueError:
            return f"'last_reviewed' must be an ISO date (YYYY-MM-DD), got {value!r}"
        return None
    return "'last_reviewed' must be an ISO date (YYYY-MM-DD)"


def check_skill(skill_file: Path) -> list[str]:
    skill_dir = skill_file.parent
    text = skill_file.read_text(encoding="utf-8").replace("\r\n", "\n")
    raw, body = split_frontmatter(text)
    if raw is None:
        return ["missing frontmatter block (--- ... ---) at the top of the file"]

    try:
        meta = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        detail = " ".join(str(exc).split())
        return [
            "frontmatter is not valid YAML; quote values that contain ': ' "
            f"(for example description): {detail}"
        ]
    if not isinstance(meta, dict):
        return ["frontmatter must be a YAML mapping"]

    errors: list[str] = []

    name = meta.get("name")
    if _is_blank(name):
        errors.append("'name' is required")
    elif not isinstance(name, str) or name != skill_dir.name:
        errors.append(f"'name' ({name!r}) must match folder name ({skill_dir.name!r})")
    elif len(name) > MAX_NAME_LENGTH:
        errors.append(f"'name' is {len(name)} characters (limit {MAX_NAME_LENGTH})")

    if _is_blank(meta.get("description")):
        errors.append("'description' is required")

    for key in REQUIRED_SKILL_FIELDS:
        value = _lookup(meta, key)
        if _is_blank(value):
            errors.append(f"'{key}' is required (top level or under 'metadata')")
    last_reviewed = _lookup(meta, "last_reviewed")
    if not _is_blank(last_reviewed):
        date_error = _check_last_reviewed(last_reviewed)
        if date_error:
            errors.append(date_error)

    estimated_tokens = math.ceil(len(body) / CHARS_PER_TOKEN)
    if estimated_tokens > MAX_BODY_TOKENS:
        errors.append(
            f"body is about {estimated_tokens} tokens (limit {MAX_BODY_TOKENS}); "
            "move detail into references/"
        )

    referenced = sorted(set(RELATIVE_PATH_RE.findall(body)))
    for relative in referenced:
        if not (skill_dir / relative).exists():
            errors.append(f"referenced path '{relative}' does not exist")

    return errors


def check_mcp_manifest(manifest: Path) -> list[str]:
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return [f"not valid YAML: {' '.join(str(exc).split())}"]
    if not isinstance(data, dict):
        return ["manifest must be a YAML mapping"]

    errors: list[str] = []
    for key in ("name", "version"):
        if _is_blank(data.get(key)):
            errors.append(f"'{key}' is required")

    tools = data.get("tools")
    if not isinstance(tools, list) or not tools:
        # A wrapper whose tools come from an external_dependency may declare none.
        if "external_dependency" in data and tools in (None, []):
            return errors
        return [*errors, "'tools' must be a non-empty list"]

    seen: set[str] = set()
    for index, tool in enumerate(tools):
        label = f"tools[{index}]"
        if not isinstance(tool, dict):
            errors.append(f"{label} must be a mapping")
            continue
        tool_name = tool.get("name")
        if _is_blank(tool_name):
            errors.append(f"{label} needs a 'name'")
        elif tool_name in seen:
            errors.append(f"tool name '{tool_name}' is duplicated")
        else:
            seen.add(tool_name)
            label = f"tool '{tool_name}'"
        if _is_blank(tool.get("description")):
            errors.append(f"{label} needs a 'description'")
        schema = tool.get("inputSchema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            errors.append(f"{label} needs an 'inputSchema' with type 'object'")
    return errors


def _emit(root: Path, path: Path, errors: list[str]) -> None:
    relative = path.relative_to(root).as_posix()
    for error in errors:
        print(f"::error file={relative}::{error}")
        print(f"  {relative}: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", default=".", type=Path)
    args = parser.parse_args(argv)
    root = args.root.resolve()

    skills = list(find_files(root, "SKILL.md"))
    manifests = list(find_files(root, "mcp.yml"))
    if not skills and not manifests:
        print("No AI artifacts found; nothing to validate.")
        return 0

    problems = 0
    for skill in skills:
        errors = check_skill(skill)
        _emit(root, skill, errors)
        problems += len(errors)
    for manifest in manifests:
        errors = check_mcp_manifest(manifest)
        _emit(root, manifest, errors)
        problems += len(errors)

    print(
        f"Checked {len(skills)} skill(s) and {len(manifests)} MCP manifest(s): "
        f"{problems} problem(s)."
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
