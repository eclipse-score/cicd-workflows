# QNX validation requirements and design rationale

QNX jobs need a licensed SDK. GitHub withholds Actions secrets from fork and
Dependabot PRs on `pull_request`. Running QNX there used to fail during setup,
and routing all such PRs to `pull_request_target` meant approving every new
fork revision. The merge queue provides a point at which to test the combined
revision before merging. Repositories can still request earlier fork feedback
when debugging a QNX issue. See the [shared workflow change](https://github.com/eclipse-score/cicd-workflows/commit/ecf4800e588704295ed06e402857f75b698537a4).

## Requirements

| Requirement | How the queue setup meets it |
| --- | --- |
| Give internal PRs automatic QNX feedback. | Run on `pull_request` with the available secrets against the PR merge revision. |
| Let fork and Dependabot PRs enter the queue without QNX credentials or per-revision approval on the PR. | The shared job skips on `pull_request` and reports the same check name as a run. Identify Dependabot by PR author, so a maintainer's action does not change routing. |
| Validate every queued change before merging. | Run on `merge_group: checks_requested` with repository credentials and test the event SHA. Require the QNX check or its collector in the branch rules. Labels and PR-time results do not affect this run. |
| Block on QNX failure or cancellation in the queue. | Require the direct QNX result, or configure a collector that accepts only success on `merge_group`. The collector can accept the intentional PR skips. |
| Make early fork feedback available on request. | A separate, informational `pull_request_target` caller selects open fork PRs with `test-qnx`. Dependabot PRs use the queue in this setup. |
| Approve the revision that will actually execute with credentials. | Require committer approval in the caller's protected environment and link the immutable event head SHA. Use the trusted default-branch workflow and check out that SHA only after approval. Keep the environment free of secrets and allow the target event for the early caller. |
| Stop stale early runs and pending approvals. | Group runs by PR. A new revision, removal of `test-qnx`, or PR closure cancels the previous run. Reopening a labeled PR requests fresh approval. Unrelated label changes neither cancel the run nor replace its check result. |
| Keep SDK files out of shared Actions caches and protect default-branch caches. | QNX setup disables repository and external cache restore and save. Bazelisk and disk cache restoration remain available on `pull_request_target`, but that event does not save either cache. |
| Reproduce the same QNX test in both callers. | Use the same pinned workflow, targets, Bazel flags, SDK credentials, and VM setup. The runner needs the three QNX secrets, access to the chosen SDK distribution, and KVM, sudo and udev for VM tests. |

## Event and revision matrix

| Event | Queue setup | Setup without a queue |
| --- | --- | --- |
| `pull_request`, internal PR | Automatic QNX on the PR merge revision. | Same. |
| `pull_request`, fork or Dependabot PR | Shared job skips. | Caller routes to `pull_request_target`. |
| `pull_request_target`, open fork PR | Optional, selected by label and approved per run. Tests the immutable PR head SHA. | Runs with approval for each revision and tests the immutable PR head SHA. |
| `pull_request_target`, same-repository Dependabot PR | No QNX run. | Runs with QNX credentials without a separate environment approval. Tests the immutable PR head SHA. |
| `merge_group` | Required QNX on the merge-group SHA, including the latest base and preceding queued changes. | No queue run. |
| Push to the default branch | Optional run on the pushed SHA, which can warm caches. | Same if configured. |
| `workflow_dispatch` | Optional run on the selected repository branch's event SHA. | Same. |
| Call from another workflow | Optional release or cache warm-up run. Uses the caller's event and SHA. | Same if configured. |

GitHub treats a skipped job as satisfying a required status check. The queue
setup uses that behavior at PR time and requires QNX again on the merge-group
revision. A direct check is sufficient when that job always runs in the queue.
A collector lets the repository require a single stable check for several jobs
and explicitly reject unexpected skips. A separate name for early runs keeps
their result independent of the required check. For the trade-offs of a stable
collector name, see [required validation checks](validation-policy.md#required-validation-checks).
GitHub describes its [required check
semantics](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks#handling-skipped-but-required-checks)
and [merge queue configuration](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).

Without a queue, testing fork PRs early requires a committer to approve each
revision. Same-repository Dependabot PRs can run with secrets on
`pull_request_target`, which treats these dependency updates like internal
changes. These runs test the head and report in the base context. A repository
that relies on them before merging must verify how branch protection sees the
result, or verify the latest PR revision's result during review. The queue
setup trades automatic early QNX feedback for forks and Dependabot for fewer
approval requests and verification of the queued integration.

## Workflow definition and checked revision

On `pull_request_target`, GitHub loads the caller from the default branch
even when the PR targets a release branch. The reusable QNX job checks out
the immutable PR head recorded on the event after approval, when approval
applies. This distinction matters for release branches because their build
settings may diverge from the default branch's workflow. Rerunning an old
run still uses the original revision. On `workflow_dispatch`, the selected
internal branch supplies the workflow and event revision. See GitHub's
references for [PR-target events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target)
and [manual dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch).

Early QNX checks on `pull_request_target` restore caches without saving them
because the runs execute unmerged code in the default branch context. The
shared workflow rejects this event when QNX SDP setup is disabled.

## SDK credentials in nested Bazel tests

A Linux-host test that launches Bazel for QNX may need the private SDP token
inside the test process. Forward the SDK download token to the shared workflow
and pass `--test_env=GH_TOKEN` to the outer Bazel test if the nested invocation
uses it. For tests that select QNX directly, set the module's `bazel-configs`
on the caller.

For configuration, see the [QNX how-to](../../.github/workflows/bazel-qnx.md).
