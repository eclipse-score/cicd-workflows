# Renovate config tests

`test_extract.py` runs the Renovate Docker image with the central
[configuration](../../../.github/renovate.json5) against the fixtures in
[`fixtures/`](fixtures). It uses `platform=local` and `dryRun=extract`: Renovate
reads the files exactly like a consumer checkout, but looks nothing up, runs
without network access and writes nothing. The image is the one the scheduled
Renovate job in [`_local_daily.yml`](../../../.github/workflows/_local_daily.yml)
runs: the test reads the default `renovate-version` from the `action.yml` of
the pinned `renovatebot/github-action`. That default is a floating major tag
such as `44`. Releases within the major reach production and the test without a
PR; a Dependabot update of the action that raises the major runs the test with
the new major first.

Each fixture file starts with a short introduction. Each case is a description,
an expectation and the line under test; a blank line separates cases:

```yaml
# Step-level action in a subdirectory of the repository.
# EXPECT: eclipse-score/cicd-actions/setup-bazel-cache setup-bazel-cache/v0.1.0
- uses: eclipse-score/cicd-actions/setup-bazel-cache@<sha> # setup-bazel-cache/v0.1.0

# SHA without a version comment.
# EXPECT: none
- uses: eclipse-score/cicd-actions/bare@<sha>
```

`fixtures/.github/workflows/extracted.yml` and `ignored.yml` cover the line format; the
other files cover which files Renovate scans. The description becomes the test
name in the pytest output.

The test checks the extracted name, version, SHA, tag repository and dependency
type of every case, and that no line without a case produces a dependency.
Every fixture file needs at least one case and every `uses:` line must be a
complete case; `test_fixture_format` checks this without Docker. Add a case when changing
`customManagers`.

The extracted versioning is evaluated with Renovate's own code in the same
image ([`versioning.mjs`](versioning.mjs)), so the regex is
compiled by the production engine. It must read every fixture version with all
three numbers, accept only `component/[v]MAJOR.MINOR.PATCH` tags and treat only
tags of the same component as update candidates.

The fixtures are excluded from yamlfmt to keep their deliberately irregular
spacing, and from production Renovate runs by `config:recommended`, which
ignores `tests/` directories.

The extraction tests need Docker and access to GitHub to read the action's
`action.yml`; they are skipped locally without them and fail in CI. They carry the `renovate` marker: the on-pr workflow runs them once per
PR, while the consumer test and pin refresh workflows deselect them with
`-m "not renovate"`.

The test does not cover `packageRules`, version lookup, grouping or PR titles;
those need a lookup against live tags.
