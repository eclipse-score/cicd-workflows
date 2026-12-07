# Contributing

Changes to reusable workflows affect the repositories that call them. The
[consumer compatibility guide](tests/ci/README.md) explains how we test candidate
workflow changes against pinned SCORE repositories, add consumers and maintain
their compatibility contracts and commit pins.

Python tooling is managed by the root `pyproject.toml` and `uv.lock`. Run
`uv run --locked python -m pytest` for helper tests; the guide includes setup,
linting and dependency update instructions.

## Releases

Workflows are released independently with `<component>/vMAJOR.MINOR.PATCH` tags.
[`.github/labeler.yml`](.github/labeler.yml) defines the components and their
paths for both automatic PR labels and releases. A final dot suffix of one to
three characters is dropped from the tag prefix: `bazel.yml` is released as
`bazel/v…`. The labeler reads its configuration from the base branch, so new
components take effect after merging.

The [Monorepo Release](https://github.com/eclipse-score/tools/tree/main/monorepo_release)
tool from `eclipse-score/tools` shows which components have changed since their
latest tag:

```sh
uvx --from 'git+https://github.com/eclipse-score/tools.git#subdirectory=monorepo_release' \
  monorepo-release status
```

The command fetches tags from the remote of the current branch. Run it from a
branch that tracks `eclipse-score/cicd-workflows`, or fetch its tags first.

The [Monorepo releases workflow](.github/workflows/monorepo-releases.yml) runs
`status` on pull requests against `main`, pushes to `main` and manual starts. Its
job summary shows release status and relevant commits for each component.

To release a component, start the workflow manually and enter its tag prefix,
such as `bazel`, in the `draft` field. The workflow then creates a GitHub release
draft for `main` with the next version and the release notes, and links it in the
job summary. If a draft already exists, it links that draft and leaves it
unchanged. Review the draft in GitHub and publish it to create the tag. See the
tool's documentation for the version rules. Locally, the same works with:

```sh
uvx --from 'git+https://github.com/eclipse-score/tools.git#subdirectory=monorepo_release' \
  monorepo-release draft <component> --repo eclipse-score/cicd-workflows [--dry-run]
```

The local command also counts tags that exist only in your checkout or fork, so
it can pick a different baseline. Prefer the workflow for real releases.

The workflow and the commands above all use the tool's `main` branch.
