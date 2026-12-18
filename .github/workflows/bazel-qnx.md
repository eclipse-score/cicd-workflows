# Run QNX checks with Bazel

Use the shared `bazel.yml` workflow to build, test or measure coverage with QNX.
This guide covers SDK and VM setup, PR approval, optional label filtering,
manual runs, merge queues and coverage. For general Bazel usage and the full input, secret and output reference,
see the [Bazel workflow guide](bazel.md).

## Set up QNX and virtual machines

For QNX tests in a VM, use the following inputs and secrets. All three secrets
must be available to the job; `qnx-license` contains a base64-encoded license file.

```yaml
with:
  setup-qnx-sdp: true
  setup-qemu: true
  bazel-configs: score-qnx-x86_64
  test-targets: //score/...
  cache-key: qnx-x86_64
secrets:
  qnx-license: ${{ secrets.SCORE_QNX_LICENSE }}
  qnx-user: ${{ secrets.SCORE_QNX_USER }}
  qnx-password: ${{ secrets.SCORE_QNX_PASSWORD }}
```

The setup switches are independent and default to `false`. QNX setup configures
licensing and download access. Its download helper defaults to
`.github/tools/qnx_credential_helper.py` in the checkout root. Set
`qnx-credential-helper` for a different path, or to `''` to disable it. If you use
`qnx-license-server`, a root workspace's `.bazelrc` must import `user.bazelrc`.

QEMU setup installs `qemu-system` and `qemu-utils`, including `qemu-img`, and
enables KVM access. The runner needs KVM, sudo and udev. Your Bazel targets or test
wrapper start and stop the VM. Enable QEMU setup for other platforms as needed;
QNX build-only jobs can omit it. For Linux user-mode emulation, use
`apt-packages: qemu-user`.

## Download SDP release assets from GitHub

For SDP release downloads from `eclipse-score/qnx_sdp_pkg`, pass the shared
SCORE secret `SCORE_BOT_QNX_PKG_PAT` through `github-token`. Supply it alongside
the three QNX secrets in the calling job:

```yaml
secrets:
  qnx-license: ${{ secrets.SCORE_QNX_LICENSE }}
  qnx-user: ${{ secrets.SCORE_QNX_USER }}
  qnx-password: ${{ secrets.SCORE_QNX_PASSWORD }}
  github-token: ${{ secrets.SCORE_BOT_QNX_PKG_PAT }}
```

The workflow uses this token for Git access and exports it as `GH_TOKEN` for
subsequent download commands. If you use GitHub App credentials instead, its
installation token is selected in preference to `github-token`; the App must
have read access to `qnx_sdp_pkg` as well as any other private dependencies.

## Run QNX checks on pull requests

Use this setup to run QNX checks on internal and fork PRs. Internal PRs run
automatically on `pull_request`; Dependabot PRs use `pull_request_target`,
because Dependabot receives no Actions secrets on `pull_request`. Fork PRs run
on `pull_request_target`, which provides the QNX credentials, and require
approval by a committer before their code runs. A merge queue and PR labels are
optional.

### Configure fork approval with Otterdog

Before enabling the workflow, add the following `environments` field to the
repository's Otterdog JSONnet object, using the existing `orgs` import from the
Otterdog defaults:

```jsonnet
environments+: [
  orgs.newEnvironment('workflow-approval') {
    deployment_branch_policy: 'all',
    reviewers+: ['@eclipse-score/automotive-score-committers'],
  },
],
```

Apply this configuration first so that `workflow-approval` requires approval
from the `automotive-score-committers` team. Merely naming the environment in a
workflow does not protect it. These environment approvals are separate from PR
reviews. The configuration matches the organization's
[existing QNX environments](https://github.com/eclipse-score/.eclipsefdn/blob/main/otterdog/eclipse-score.jsonnet).

Store `SCORE_QNX_LICENSE`, `SCORE_QNX_USER` and `SCORE_QNX_PASSWORD` as repository
or organization secrets, so the caller can forward them for every event. Keep
`workflow-approval` free of secrets: approved fork builds run in this environment,
and its secrets take precedence over secrets forwarded by the caller. See
[Set up QNX and virtual machines](#set-up-qnx-and-virtual-machines) for the
license format and VM setup.

### Allow `pull_request_target` for the caller

Since December 2, 2026, GitHub blocks `pull_request_target` in public
repositories unless an Actions event policy allows it. Allow it only for the QNX
caller workflow, using workflow file targeting; see
[Control workflow execution](https://docs.github.com/actions/how-tos/administer/control-workflow-execution).
Event policies are allowlists, so keep every other event the caller uses, such
as `pull_request`, `merge_group` and `workflow_dispatch`, in the same policy.
Do not restrict the rule's actors, or include external contributors and
`dependabot[bot]`, so fork and Dependabot PRs can start their runs. Without
an applicable policy, blocked runs do not execute: fork and Dependabot PRs get
no QNX build, and every PR can show a failed `pull_request_target` run. The
policy does not replace fork approval.

### Call the workflow

Add this workflow to the repository's trusted default branch. Replace the Bazel
configuration and targets with your module's values. Replace `<SHA>` and `X.Y.Z`
with a published `bazel/` release and the commit SHA its tag resolves to.

```yaml
name: QNX checks

on:
  pull_request:
    types: [opened, synchronize, reopened]
  pull_request_target:
    types: [opened, synchronize, reopened]
  workflow_dispatch:

permissions:
  contents: read

# A new PR revision cancels pending approval or execution of the previous one.
# Each PR event has its own group so the skipped event cannot cancel the other.
# Other runs never cancel a running one; a newer run on the same branch
# replaces a pending one, so cache warm-ups build on each other.
concurrency:
  group: qnx-${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' || github.event_name == 'pull_request_target' }}

jobs:
  qnx:
    # Internal PRs run on pull_request. Fork PRs need approval and PRs opened by
    # Dependabot receive no Actions secrets on pull_request, so both run on
    # pull_request_target. The other PR event skips this job.
    if: >-
      !github.event.pull_request ||
      (github.event_name == 'pull_request_target') ==
      (github.event.pull_request.head.repo.full_name != github.repository ||
       github.event.pull_request.user.login == 'dependabot[bot]')
    uses: eclipse-score/cicd-workflows/.github/workflows/bazel.yml@<SHA> # bazel/vX.Y.Z
    with:
      setup-qnx-sdp: true
      build-targets: //...
      bazel-configs: x86_64-qnx
      cache-key: qnx-x86_64
      # For VM tests, also supply test-targets and setup-qemu: true.
    secrets:
      qnx-license: ${{ secrets.SCORE_QNX_LICENSE }}
      qnx-user: ${{ secrets.SCORE_QNX_USER }}
      qnx-password: ${{ secrets.SCORE_QNX_PASSWORD }}
      # Only for SDP release downloads from eclipse-score/qnx_sdp_pkg.
      github-token: ${{ secrets.SCORE_BOT_QNX_PKG_PAT }}
```

For a fork PR, open the pending `Bazel` job and review the linked commit,
including its Bazel rules and QNX credential helper, before approving execution.
Rejection or cancellation stops the job before it starts. Each new PR revision
needs approval again. Internal PRs run without this additional approval.

Every PR shows one skipped `qnx` check for the event that does not apply to it,
also with a matrix.
Internal PRs test the PR's merge revision on `pull_request`. Dependabot and fork
PRs test the exact head commit recorded in the `pull_request_target` event and
report in the base context; rerunning an older run still tests that older commit.
QNX fork checks require `pull_request_target`; using `pull_request` for them
fails with an explanation. `pull_request_target` is supported only with
`setup-qnx-sdp: true`.

Dependabot PRs run with QNX credentials and without approval, as with any
`pull_request_target` setup. This trusts dependency updates from Dependabot like
internal branches, although GitHub withholds Actions secrets from them on
`pull_request`. The condition routes by PR author, so maintainer pushes and
labels on a Dependabot PR also use `pull_request_target`.

GitHub reads `pull_request_target` workflows from the default branch, but
`pull_request` workflows from the PR's merge revision. When an existing caller
runs internal PRs on `pull_request_target`, add the new caller to every active
release branch before switching the default branch. Otherwise internal PRs
targeting a release branch with the old caller get no QNX check.

To also check pushes, or to call the workflow from a release or cache warm-up
workflow, add `push` or `workflow_call` to the triggers. The condition runs them
like manual dispatches; a newer run on the same branch replaces a pending one.
Calling workflows pass the QNX secrets with `secrets: inherit`. Add every
trigger to the event policy as well.

### Start QNX checks manually (optional)

The example includes `workflow_dispatch`. In Actions, select **QNX checks**,
choose an internal feature or release branch, and run the workflow. The caller
must exist on the default branch to offer manual runs, and on the selected
branch with the settings needed to build that branch.

A dispatch uses the selected branch's caller workflow and event commit, so a
release branch can retain its build settings and pinned reusable-workflow
version. By contrast, `pull_request_target` uses the default branch's workflow
even for PRs targeting a release branch. Dispatch runs without fork approval
or label filtering. It does not select code in a fork or grant a fork access to
upstream secrets; use the approved PR-target path for fork QNX checks.

Manual checks provide early feedback. If you use a merge queue, its required
checks still need to validate the final merge-group revision.

### Select fork PRs by label (optional)

Without a label filter, every fork PR waits for approval. When a merge queue
validates QNX, most fork PRs need no early QNX build. To request QNX builds
only for selected fork PRs, let label changes trigger the caller, keep runs for
other labels out of the concurrency group and the build, and add
`fork-pr-label` to the calling job's `with:` block:

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]
  pull_request_target:
    types: [opened, synchronize, reopened, labeled, unlabeled]
  workflow_dispatch:

# Runs for other labels get their own group, so they cancel nothing.
concurrency:
  group: >-
    qnx-${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.ref }}${{
    github.event.label && github.event.label.name != 'test-qnx' && format('-{0}', github.run_id) || '' }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' || github.event_name == 'pull_request_target' }}

jobs:
  qnx:
    # Route PRs as above. Then run if this is no label event (github.event.label
    # is unset, e.g. on a push, whatever labels the PR has) or test-qnx changed.
    if: >-
      !github.event.pull_request ||
      (github.event_name == 'pull_request_target') ==
      (github.event.pull_request.head.repo.full_name != github.repository ||
       github.event.pull_request.user.login == 'dependabot[bot]') &&
      (!github.event.label || github.event.label.name == 'test-qnx')
    with:
      fork-pr-label: test-qnx
      # Keep uses, the QNX settings and secrets from the example above.
```

| PR | Without a label filter | With `fork-pr-label: test-qnx` |
| --- | --- | --- |
| Internal PR | Runs automatically | Runs automatically |
| Internal PR, `test-qnx` changed | No run | Runs again |
| Fork PR without `test-qnx` | Waits for approval | Skipped |
| Fork PR with `test-qnx` | Waits for approval | Waits for approval |
| Fork PR, `test-qnx` removed | No run | Cancelled, then skipped like a fork PR without `test-qnx` |
| Any PR, other label changed | No run | Previous result stays |

Label matching in `fork-pr-label` is case-insensitive. Labels select which fork
PRs need a build; they do not replace approval. The workflow reads labels from
the event, so no additional token permission is needed. Pushes, manual
dispatches and merge groups run independently of the filter when their
triggers are configured.

GitHub starts a run for every label change, because triggers cannot filter by
label name. Label changes made with a workflow's `GITHUB_TOKEN` start no run;
automation that sets or removes the label needs a GitHub App token or a personal
access token instead. With the separate concurrency group and the label
condition on the calling job, a run for another label shows an additional
skipped `qnx` check and neither cancels nor repeats the build. A skip inside the
shared workflow would instead add a skipped `qnx / Bazel` check. GitHub uses the
latest check with a name, so that skip would satisfy a required `Bazel` check
that failed before.

With `fork-pr-label`, unselected fork PRs report a skipped `qnx / Bazel` check.
GitHub accepts skipped jobs as satisfied required checks, so requiring `Bazel`
does not enforce an early build on every PR. In a merge queue, QNX runs regardless
of labels; configure its `Bazel` check as required so the build must succeed
before merging.

### Use a merge queue (optional)

To validate queued changes with QNX, add `merge_group` to the caller's triggers:

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened]
  pull_request_target:
    types: [opened, synchronize, reopened]
  merge_group:
    types: [checks_requested]
  workflow_dispatch:
```

If you use the label filter, keep `labeled` and `unlabeled` in the PR event types.
The existing `qnx` job builds the queue's merge-group revision (`github.sha`).
Every merge group runs, regardless of PR labels, without additional fork approval.

In the repository's Otterdog `rulesets`, enable the queue with
`required_merge_queue` and configure `required_status_checks` to require the
collector from [Report one QNX result](#report-one-qnx-result-recommended), or
each QNX `Bazel` check emitted by the caller for merge groups. See the
[Otterdog ruleset fields](https://otterdog.readthedocs.io/en/latest/reference/organization/repository/ruleset/)
for these settings. A failed check blocks the queued change. Use the merge-group
check for queue validation; PR checks do not test the queue's combined revision.

### Report one QNX result (recommended)

Each QNX job and matrix entry reports its own `Bazel` check. Renaming one
changes the required check names in Otterdog, which cannot change in the same PR
as the workflow. Add a collector job that reports one stable result, and require
it instead; see
[Aggregate results in collector checks](../../docs/merge_queues.md#aggregate-results-in-collector-checks).

```yaml
jobs:
  # Keep the qnx job from the example above.
  qnx-mergeable:
    name: QNX mergeable
    needs: [qnx]
    # Repeats the qnx condition, so the collector is skipped together with it.
    # always() lets it report failures and cancellations.
    if: >-
      always() && (
      !github.event.pull_request ||
      (github.event_name == 'pull_request_target') ==
      (github.event.pull_request.head.repo.full_name != github.repository ||
       github.event.pull_request.user.login == 'dependabot[bot]'))
    runs-on: ubuntu-24.04
    permissions: {}
    timeout-minutes: 5
    steps:
      - name: Check job results
        env:
          # These jobs must succeed.
          REQUIRED: >-
            qnx=${{ needs.qnx.result }}
        run: |
          set -euo pipefail
          status=0
          for job in ${REQUIRED}; do
            if [[ "${job#*=}" != "success" ]]; then
              echo "::error::${job%%=*} must succeed, but its result is ${job#*=}."
              status=1
            fi
          done
          exit "${status}"
```

List every QNX job of the workflow in `needs` and `REQUIRED`. A matrix job
succeeds only when all its entries succeed.

Like the `qnx` job, the collector is skipped in the PR event that does not
apply, so every PR also shows a skipped `QNX mergeable` check. Until a fork PR's
run is approved and finished, only the skipped check exists, and GitHub accepts
it as satisfied. Require the collector together with a merge queue, whose merge
groups always run QNX.

This collector does not fit the [label filter](#select-fork-prs-by-label-optional):
there, the collector would also run for other labels and for unselected fork PRs.
With the label filter, require the QNX `Bazel` checks directly, or follow the
label guidance in
[Aggregate results in collector checks](../../docs/merge_queues.md#aggregate-results-in-collector-checks).

## Measure coverage on QNX

To measure coverage of tests that run in a QNX VM, add a job with
`test-command: coverage` to the caller. Give it the same condition, secrets and,
if used, `fork-pr-label` as the `qnx` job:

```yaml
  qnx-coverage:
    # Keep the condition, secrets and any fork-pr-label from the qnx job.
    uses: eclipse-score/cicd-workflows/.github/workflows/bazel.yml@<SHA> # bazel/vX.Y.Z
    with:
      setup-qnx-sdp: true
      setup-qemu: true
      test-command: coverage
      test-targets: //score/...
      bazel-configs: qnx_cov
      cache-key: qnx-coverage
      coverage-justifications: quality/coverage/coverage_justifications.yaml
      coverage-threshold: 0
```

With `setup-qnx-sdp: true`, the report applies the QNX justifications. See
[Collect coverage](bazel.md#collect-coverage) for the configuration, the
threshold and the report artifact. A report-only coverage job can stay out of
the collector; a job in its own caller workflow needs the same triggers,
concurrency and event policy as the `qnx` caller.

## Replace an existing `qnx-build.yml` call

Enable `setup-qnx-sdp: true` and translate the existing call as follows. Keep
the protected `workflow-approval` environment and explicitly forward secrets.
Add the `pull_request` trigger, the event condition and the event-scoped
concurrency group from [Call the workflow](#call-the-workflow), so internal PRs
no longer use `pull_request_target`. Without the event in the concurrency group,
the skipped run of one event can cancel the run of the other.

| Existing QNX call | Shared Bazel call |
| --- | --- |
| `bazel-target` (default `//...`) | `build-targets: //...`; no default target is selected. |
| `bazel-config` (default `x86_64-qnx`) | `bazel-configs: x86_64-qnx`; no default configuration is selected. |
| `bazel-test-target` | `test-targets`; also set `setup-qemu: true` for VM tests. |
| `extra-bazel-flags` / `extra-bazel-test-flags` | `build-args` / `test-args`; use `bazel-args` for options shared by both phases. |
| `credential-helper` | `qnx-credential-helper`; same default path, relative to the checkout root. |
| `score-qnx-license-server` | `qnx-license-server` |
| `bazel-disk-cache` | `cache-key`; choose a stable name per job or matrix variant. Existing cache names are not preserved. |
| `test-log-artifact-name` (default `qnx-testlogs`) | `artifact-name`; omitted names are generated per run. Update artifact consumers or set the old name explicitly. |
| `disk-space-level` (default `4`) | `disk-cleanup-level` (default `2`); set `4` to retain the cleanup level. |
| `fetch-attempts` / `fetch-retry-delay` | No corresponding inputs; recognized dependency-download failures are retried automatically. |
| `working-directory`, `environment-name`, `runner-labels`, `github-app-client-id` | Same input names. |
| Secrets `score-qnx-license`, `score-qnx-user`, `score-qnx-password` | Secrets `qnx-license`, `qnx-user`, `qnx-password`; the backing repository secret names can stay unchanged. |
| Secret `token` | Secret `github-token` for private GitHub dependencies. |
| Secret `github-app-private-key` | Same secret name. |
| Secret `qnx-sdp-github-token` | Pass `secrets.SCORE_BOT_QNX_PKG_PAT` as `github-token`; it is exported as `GH_TOKEN` for SDP release downloads. |
| Build check `Build QNX target` | Build check `Bazel`; update required-check entries to the full reported caller/check name. |

For SDP release downloads, follow [Download SDP release assets from GitHub](#download-sdp-release-assets-from-github).

Commands now use `--lockfile_mode=error`: update and commit the module's lockfile
before adopting the workflow. Per-phase arguments remain distinct; flags in
`build-args` are not automatically applied to tests. Argument values support
quoting but no shell expansion. The old workflow automatically installed QEMU
when tests were selected; the new workflow requires `setup-qemu: true` for VM
setup. QNX fork PRs require `pull_request_target` and execute the immutable head
commit from the event. Merge groups execute their merge-group commit.

Update any existing collector dependencies in the same change. If Otterdog
requires the old check names, keep them passing with a temporary forwarding job
that reports each old name and fails unless the new QNX job succeeds; see
[Workarounds with individual checks](../../docs/merge_queue_alternatives.md#workarounds-with-individual-checks).
After the change is merged, switch the required names in Otterdog and remove the
forwarding job. In a merge queue, require the actual QNX build to succeed.

Migrate hand-written QNX workflows that set up the SDK themselves the same way:
replace their setup, build, test and report steps with `bazel.yml` calls, and
remove separate approval jobs. `bazel.yml` selects the `workflow-approval`
environment itself for fork PRs.
