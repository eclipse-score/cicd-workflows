# Run QNX checks on pull requests

First [configure the QNX SDK and runner](bazel-qnx.md). Then choose the
setup that matches your branch rules.

- [With a merge queue](#with-a-merge-queue), require QNX on the queued revision.
  Fork PRs can [request an early run](#request-early-qnx-checks-for-fork-prs-optional).
- [Without a merge queue](#without-a-merge-queue), run QNX for every PR.

For queue triggers, required checks and branch rules, see
[Configure a merge queue](../../docs/ci/merge-queue.md).

Use one of the following templates as `.github/workflows/qnx-validation.yml`
and replace the Bazel targets and configuration with your module's values.
For `<SHA>`, use a reviewed commit that supports both QNX PR routing and
skipping fork and Dependabot QNX jobs on `pull_request`, such as
[ecf4800](https://github.com/eclipse-score/cicd-workflows/commit/ecf4800e588704295ed06e402857f75b698537a4).
When using a published `bazel/` release with this behavior, pin its commit SHA
and add the release tag as a comment.

## With a merge queue

This caller runs QNX on internal PRs and every merge group.

```yaml
name: QNX queue validation

on:
  pull_request:
    types: [opened, synchronize, reopened]
  merge_group:
    types: [checks_requested]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: qnx-validation-${{ github.event_name }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  qnx:
    name: QNX validation
    uses: eclipse-score/cicd-workflows/.github/workflows/bazel.yml@<SHA>
    with:
      setup-qnx-sdp: true
      setup-qemu: true
      test-targets: //score/...
      bazel-configs: x86_64-qnx
      cache-key: qnx-x86_64
    secrets:
      qnx-license: ${{ secrets.SCORE_QNX_LICENSE }}
      qnx-user: ${{ secrets.SCORE_QNX_USER }}
      qnx-password: ${{ secrets.SCORE_QNX_PASSWORD }}
      # Uncomment for SDP release downloads from eclipse-score/qnx_sdp_pkg.
      # github-token: ${{ secrets.SCORE_BOT_QNX_PKG_PAT }}
```

The example runs QNX on internal PRs and every merge group. Fork and Dependabot
PRs get a skipped check on `pull_request`. Keep that trigger and let the shared
workflow perform the skip so it still reports the full check name. The manual
trigger is optional. For private SDP assets, also forward the
[download token](bazel-qnx.md#download-sdp-release-assets-from-github).

Choose the check to require below, then follow
[Require the queue and checks in branch protection](../../docs/ci/merge-queue.md#require-the-queue-and-checks-in-branch-protection).

### Without a collector job

Require **QNX validation / Bazel**, the check emitted by the caller above.
Use the full name GitHub reports for your repository. For a matrix, require
each QNX check that must run, with distinct and stable names.

### With a collector job

Use the [collector setup in the merge queue guide](../../docs/ci/merge-queue.md#aggregate-results-in-collector-checks).
Add `qnx` to its `needs` list and require the collector's reported name in
Otterdog. If you already have a collector, apply the same QNX result rule there.

The queue caller skips QNX for fork and Dependabot PRs because they receive
no credentials on `pull_request`. In the collector step's `env`, set
`ALLOW_SKIPPED_JOBS` to `qnx` for exactly those PRs:

```yaml
ALLOW_SKIPPED_JOBS: >-
  ${{ github.event_name == 'pull_request' &&
      github.event.pull_request.head.repo.full_name != '' &&
      (github.event.pull_request.head.repo.full_name != github.repository ||
       github.event.pull_request.user.login == 'dependabot[bot]') && 'qnx' || '' }}
```

If several QNX jobs use the same routing, list their job IDs separated by
spaces in place of `qnx`. Leave other required jobs out of this list.

### Verify the required check

Verify that an internal PR runs QNX and that a fork or Dependabot PR can enter
the queue with the expected PR skip. On the merge group, confirm that QNX runs
without a label and checks the merge-group SHA. Verify that success allows
merging and that failure or cancellation blocks it. If you use a collector,
also verify that it fails when QNX is skipped on `merge_group`.

## Without a merge queue

Run QNX for every PR. Internal PRs use `pull_request`. Forks use
`pull_request_target` with committer approval, and same-repository Dependabot
PRs use `pull_request_target` without that approval. Configure the
[approval environment and event policy](#configure-fork-approval-with-otterdog)
first.

Add this workflow to the repository's trusted default branch.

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
    uses: eclipse-score/cicd-workflows/.github/workflows/bazel.yml@<SHA>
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
      # Uncomment for SDP release downloads from eclipse-score/qnx_sdp_pkg.
      # github-token: ${{ secrets.SCORE_BOT_QNX_PKG_PAT }}
```

For a fork PR, open the pending `Bazel` job and review the linked commit,
including its Bazel rules and QNX credential helper, before approving execution.
Rejection or cancellation stops the job before it starts. Each new PR revision
needs approval again. Internal PRs run without this additional approval.

Keep the caller's routing condition so each PR uses the event that provides
its QNX credentials. The other event skips the calling job. Fork and
Dependabot runs on `pull_request_target` test the event's PR head SHA.

GitHub reads `pull_request_target` workflows from the default branch, but
`pull_request` workflows from the PR's merge revision. When an existing caller
runs internal PRs on `pull_request_target`, add the new caller to every active
release branch before switching the default branch. Otherwise internal PRs
targeting a release branch with the old caller get no QNX check.

Before relying on a required check in this setup, verify on actual internal,
fork and Dependabot PRs that GitHub uses the QNX result for the revision it
requires and that a failed, rejected or missing run blocks merging. In
particular, `pull_request_target` reports in the base context even though it
tests the PR head. If the branch rule cannot enforce that result, maintainers
must verify QNX success for the latest PR revision before merging, or enable
the [merge queue setup](#with-a-merge-queue) for an automated gate.

## Request early QNX checks for fork PRs (optional)

Add a separate caller on the default branch. Configure the
[approval environment and event policy](#configure-fork-approval-with-otterdog)
for this caller. Keep the early check out of the required-check list and use
a different job name, such as **QNX early run**. A pending approval or failure there leaves
the required queue check independent. Copy the QNX inputs and secrets
from the queue caller and keep both calls in sync.

```yaml
name: QNX checks on request

on:
  pull_request_target:
    types: [labeled, unlabeled, synchronize, reopened, closed]

permissions:
  contents: read

concurrency:
  group: >-
    qnx-on-request-${{ github.event.pull_request.number }}${{
    github.event.label && github.event.label.name != 'test-qnx' && format('-{0}', github.run_id) || '' }}
  cancel-in-progress: true

jobs:
  qnx:
    name: QNX early run
    if: >-
      ${{ github.event.pull_request.state == 'open' &&
          github.event.pull_request.head.repo.full_name != '' &&
          github.event.pull_request.head.repo.full_name != github.repository &&
          github.event.pull_request.user.login != 'dependabot[bot]' &&
          contains(github.event.pull_request.labels.*.name, 'test-qnx') &&
          (github.event.action == 'synchronize' || github.event.action == 'reopened' ||
           (github.event.action == 'labeled' && github.event.label.name == 'test-qnx')) }}
    uses: eclipse-score/cicd-workflows/.github/workflows/bazel.yml@<SHA>
    # Copy the with and secrets blocks from qnx-validation.yml.
```

Apply `test-qnx` to an open fork PR to request an early run. A committer reviews
the linked commit and approves each run. A new revision cancels the previous
run and requests fresh approval. Removing the label or closing the PR cancels
the run, including pending approval. Changes to other labels leave it alone.
Reopening a labeled PR requests a new run. Dependabot uses the queue in this
setup.

This caller filters events in its own job condition. For the shared input,
see [Select fork PRs by label](bazel.md#select-fork-prs-by-label).
Label changes made with a workflow's `GITHUB_TOKEN` do not start a run.
Use a GitHub App token or PAT if automation needs to trigger this caller by
changing a label.

## Configure fork approval with Otterdog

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
reviews.

Store `SCORE_QNX_LICENSE`, `SCORE_QNX_USER` and `SCORE_QNX_PASSWORD` as repository
or organization secrets, so the caller can forward them for every event. Keep
`workflow-approval` free of secrets: approved fork builds run in this environment,
and its secrets take precedence over secrets forwarded by the caller. See
[Set up QNX and virtual machines](bazel-qnx.md#set-up-qnx-and-virtual-machines) for the
license format and VM setup.

### Allow `pull_request_target` for the caller

Public repositories need an applicable Actions event policy that allows
`pull_request_target`. Target the caller file that uses the event and include
the other triggers used by that file. Make sure the policy covers the actors
that need to start it, including fork contributors and, when they use this
caller, Dependabot. Configure the approval environment separately.
See [GitHub's event policy instructions](https://docs.github.com/actions/how-tos/administer/control-workflow-execution).

## Start QNX checks manually (optional)

Both templates include `workflow_dispatch`. In Actions, select **QNX queue
validation** or **QNX checks**, choose an internal feature or release branch,
and run the workflow. Keep the caller on the default branch to offer manual
runs and on the selected branch with its build settings.

A dispatch uses the selected branch's workflow and revision. For a fork PR,
use the [approved early-run setup](#request-early-qnx-checks-for-fork-prs-optional).

## Run QNX on pushes or from another workflow

Add a `push` trigger with the appropriate branch or tag filters to either
setup for post-merge runs or cache warm-up. Keep cancellation of in-progress
runs limited to PR events. GitHub
can replace a pending run in the same concurrency group while the current run
finishes.

To reuse the module's QNX caller from a release or cache warm-up workflow,
add `workflow_call:` to its `on:` block. In the release or cache workflow,
call it as a job and pass its QNX secrets. For example, in the same repository:

```yaml
jobs:
  qnx:
    uses: ./.github/workflows/qnx-validation.yml
    secrets: inherit
```

The module's caller still forwards the required QNX secrets by name to
`bazel.yml`. Use a different concurrency group in the outer workflow to keep
it separate from the called workflow. If an Actions event policy applies,
allow all the triggers used by the relevant workflow files. For repositories
that already use the shared cache-maintenance workflow, follow its
[cache-warming caller setup](cache-maintenance.md#2-make-cache-warming-workflows-callable).
