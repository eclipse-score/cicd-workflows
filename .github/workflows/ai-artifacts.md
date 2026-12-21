# AI Artifacts (`ai-artifacts.yml`)

`ai-artifacts.yml` validates AI artifacts in a repository: agent skills
(`SKILL.md`) and MCP package manifests (`mcp.yml`). It runs as a single job and
is meant to be called from a pull-request workflow.

## Usage

Create `.github/workflows/ai-artifacts.yml` in your repository:

```yaml
name: AI Artifacts CI

on:
  pull_request:
    paths:
      - "**/SKILL.md"
      - "**/mcp.yml"

jobs:
  validate:
    uses: eclipse-score/cicd-workflows/.github/workflows/ai-artifacts.yml@<40-char-SHA> # ai-artifacts/v0.1.0
    permissions:
      contents: read
```

Pin the reusable workflow to a full commit SHA and keep the release tag in the
comment so Renovate can update both together.

## What it checks

### Skills (`SKILL.md`)

| Rule | Detail |
| ---- | ------ |
| Frontmatter present | File starts with a `--- ... ---` block |
| Valid YAML | Parsed with a YAML parser. Unquoted `: ` inside a value (for example `description: Use when: ...`) is reported |
| `name` | Required, equal to the folder name, at most 64 characters |
| `description` | Required and non-empty |
| `version`, `owner`, `last_reviewed` | Required, at top level or under `metadata` |
| `last_reviewed` | ISO date (`YYYY-MM-DD`) |
| Body size | At most 5,000 estimated tokens (characters / 4) |
| Relative paths | `scripts/...` and `references/...` mentioned in the body must exist next to `SKILL.md` |

### MCP manifests (`mcp.yml`)

| Rule | Detail |
| ---- | ------ |
| `name`, `version` | Required |
| `tools` | Non-empty list; each tool has a unique `name`, a `description`, and an `inputSchema` with `type: object`. A wrapper that declares `external_dependency` may omit `tools` |

### Not scanned

Directories named `evals`, `.git`, `.venv`, `node_modules`, `_build`, and
`bazel-*` are skipped. Put trigger-eval fixtures in `evals/` so they are not
treated as installable skills.

## Inputs

| Input | Default | Meaning |
| ----- | ------- | ------- |
| `root` | `.` | Directory to scan, relative to the repository root |
| `runner-labels` | `""` | JSON-encoded runner label(s); see [Runner selection](#runner-selection) |

## Runner selection

`ai-artifacts` uses the same runner resolution as `on-pr.yml`:
`runner-labels` input → `runner_labels_ghub24_standard_x64` →
`REPO_RUNNER_LABELS` → `ubuntu-24.04`.

## Permissions

`contents: read` is sufficient. The workflow does not write to the repository.

## Not yet covered

These checks are planned but not part of this version: an MCP startup smoke
test, tier-1 trigger evals, and unit tests for scripts bundled inside skills.
