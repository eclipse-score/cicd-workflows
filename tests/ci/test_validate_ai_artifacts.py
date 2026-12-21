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

from pathlib import Path

import validate_ai_artifacts as validator

VALID_FRONTMATTER = """\
name: {name}
description: Use when the user asks for a demo.
version: 1.0.0
owner: team-x
last_reviewed: 2026-01-15
"""


def write_skill(root: Path, name: str, frontmatter: str, body: str = "Body.\n") -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_file = skill_dir / "SKILL.md"
    skill_file.write_text(f"---\n{frontmatter}---\n{body}", encoding="utf-8")
    return skill_file


def test_valid_skill_passes(tmp_path: Path) -> None:
    skill = write_skill(tmp_path, "demo", VALID_FRONTMATTER.format(name="demo"))
    assert validator.check_skill(skill) == []


def test_name_must_match_folder(tmp_path: Path) -> None:
    skill = write_skill(tmp_path, "demo", VALID_FRONTMATTER.format(name="other"))
    errors = validator.check_skill(skill)
    assert any("must match folder name" in error for error in errors)


def test_name_longer_than_64_characters_fails(tmp_path: Path) -> None:
    long_name = "a" * 65
    skill = write_skill(tmp_path, long_name, VALID_FRONTMATTER.format(name=long_name))
    errors = validator.check_skill(skill)
    assert any("limit 64" in error for error in errors)


def test_unquoted_colon_in_description_is_reported(tmp_path: Path) -> None:
    frontmatter = (
        "name: demo\n"
        "description: Use when: the user asks for a demo\n"
        "version: 1.0.0\n"
        "owner: team-x\n"
        "last_reviewed: 2026-01-15\n"
    )
    skill = write_skill(tmp_path, "demo", frontmatter)
    errors = validator.check_skill(skill)
    assert len(errors) == 1
    assert "not valid YAML" in errors[0]


def test_missing_required_fields_are_reported(tmp_path: Path) -> None:
    frontmatter = "name: demo\ndescription: Use it.\n"
    skill = write_skill(tmp_path, "demo", frontmatter)
    errors = validator.check_skill(skill)
    for key in ("version", "owner", "last_reviewed"):
        assert any(f"'{key}' is required" in error for error in errors)


def test_required_fields_accepted_under_metadata(tmp_path: Path) -> None:
    frontmatter = (
        "name: demo\n"
        "description: Use it.\n"
        "metadata:\n"
        "  version: 1.0.0\n"
        "  owner: team-x\n"
        "  last_reviewed: 2026-01-15\n"
    )
    skill = write_skill(tmp_path, "demo", frontmatter)
    assert validator.check_skill(skill) == []


def test_last_reviewed_must_be_iso_date(tmp_path: Path) -> None:
    frontmatter = VALID_FRONTMATTER.format(name="demo").replace(
        "2026-01-15", "15/01/2026"
    )
    skill = write_skill(tmp_path, "demo", frontmatter)
    errors = validator.check_skill(skill)
    assert any("ISO date" in error for error in errors)


def test_body_over_token_limit_fails(tmp_path: Path) -> None:
    body = "x" * (validator.MAX_BODY_TOKENS * validator.CHARS_PER_TOKEN + 1)
    skill = write_skill(
        tmp_path, "demo", VALID_FRONTMATTER.format(name="demo"), body=body
    )
    errors = validator.check_skill(skill)
    assert any("limit 5000" in error for error in errors)


def test_missing_referenced_path_fails(tmp_path: Path) -> None:
    skill = write_skill(
        tmp_path,
        "demo",
        VALID_FRONTMATTER.format(name="demo"),
        body="See references/guide.md for details.\n",
    )
    errors = validator.check_skill(skill)
    assert errors == ["referenced path 'references/guide.md' does not exist"]


def test_existing_referenced_path_passes(tmp_path: Path) -> None:
    skill = write_skill(
        tmp_path,
        "demo",
        VALID_FRONTMATTER.format(name="demo"),
        body="Run scripts/run.py and read references/guide.md.\n",
    )
    (skill.parent / "scripts").mkdir()
    (skill.parent / "scripts" / "run.py").write_text("", encoding="utf-8")
    (skill.parent / "references").mkdir()
    (skill.parent / "references" / "guide.md").write_text("", encoding="utf-8")
    assert validator.check_skill(skill) == []


def test_missing_frontmatter_fails(tmp_path: Path) -> None:
    skill_dir = tmp_path / "demo"
    skill_dir.mkdir()
    skill = skill_dir / "SKILL.md"
    skill.write_text("# No frontmatter\n", encoding="utf-8")
    assert validator.check_skill(skill) == [
        "missing frontmatter block (--- ... ---) at the top of the file"
    ]


def test_valid_mcp_manifest_passes(tmp_path: Path) -> None:
    manifest = tmp_path / "mcp.yml"
    manifest.write_text(
        "name: demo\n"
        "version: 0.1.0\n"
        "tools:\n"
        "  - name: query\n"
        "    description: Query things.\n"
        "    inputSchema:\n"
        "      type: object\n",
        encoding="utf-8",
    )
    assert validator.check_mcp_manifest(manifest) == []


def test_wrapper_manifest_without_tools_passes(tmp_path: Path) -> None:
    manifest = tmp_path / "mcp.yml"
    manifest.write_text(
        "name: wrapper\n"
        "version: 0.1.0\n"
        "external_dependency:\n"
        "  tool: graphify\n",
        encoding="utf-8",
    )
    assert validator.check_mcp_manifest(manifest) == []


def test_manifest_without_tools_or_wrapper_fails(tmp_path: Path) -> None:
    manifest = tmp_path / "mcp.yml"
    manifest.write_text("name: demo\nversion: 0.1.0\n", encoding="utf-8")
    assert validator.check_mcp_manifest(manifest) == [
        "'tools' must be a non-empty list"
    ]


def test_invalid_mcp_manifest_reports_each_problem(tmp_path: Path) -> None:
    manifest = tmp_path / "mcp.yml"
    manifest.write_text(
        "name: demo\n"
        "tools:\n"
        "  - name: query\n"
        "  - name: query\n"
        "    description: Again.\n"
        "    inputSchema:\n"
        "      type: array\n",
        encoding="utf-8",
    )
    errors = validator.check_mcp_manifest(manifest)
    assert "'version' is required" in errors
    assert "tool 'query' needs a 'description'" in errors
    assert "tool name 'query' is duplicated" in errors
    assert "tool 'query' needs an 'inputSchema' with type 'object'" in errors


def test_evals_fixtures_are_not_discovered(tmp_path: Path) -> None:
    write_skill(tmp_path, "demo", VALID_FRONTMATTER.format(name="demo"))
    write_skill(
        tmp_path / "evals" / "fixtures",
        "broken",
        "name: wrong\n",
    )
    found = [path.parent.name for path in validator.find_files(tmp_path, "SKILL.md")]
    assert found == ["demo"]


def test_main_exit_codes(tmp_path: Path, capsys) -> None:
    assert validator.main([str(tmp_path)]) == 0
    assert "No AI artifacts found" in capsys.readouterr().out

    write_skill(tmp_path, "demo", "name: demo\n")
    assert validator.main([str(tmp_path)]) == 1
    assert "::error file=demo/SKILL.md::" in capsys.readouterr().out
