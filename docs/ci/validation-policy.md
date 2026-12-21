<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Choose PR and merge validation policies

Decide which revision must pass before merge, how branch rules identify the
required checks, and when PR authors get feedback. These choices can be made
separately. For implementation, see
[Configure a merge queue](merge-queue.md).

## Integration before merge

| Policy | Revision tested | Trade-off |
| --- | --- | --- |
| Merge queue | The latest target branch plus the queued changes. | GitHub prepares the combined revision and runs the required checks. Useful when several contributors frequently merge to the same branch. |
| Direct merges with an up-to-date requirement | The PR's merge revision against the latest target branch. | Contributors update their branches and repeat CI when the target branch changes. This can suit branches with infrequent merges. |
| Direct merges without an up-to-date requirement | The PR revision or merge revision that CI last tested, depending on the workflow. | Less waiting for branch updates. The final combination can differ from what CI tested. |

### Up-to-date requirement

The merge queue already validates against the latest target branch. A separate
up-to-date rule can still require contributors to update their branches before
queue entry. Check both legacy branch protection and rulesets when deciding
whether that extra PR-time requirement is useful.

## Required validation checks

Require either a collector per validation workflow or individual checks to enforce validation results.
Enabling a queue or an up-to-date requirement does not make checks mandatory by itself.

| Mechanism | Where required jobs are listed | Trade-off |
| --- | --- | --- |
| **Collector** | The workflow lists its dependencies; `.eclipsefdn` requires the stable collector name. | Jobs can be added or renamed within the repository, but the collector needs to handle failures and intentional skips correctly. |
| **Individual checks** | `.eclipsefdn` lists each required check. | No collector logic, and the organization configuration names the checks explicitly; adding or renaming one also requires a change there. |

Individual checks can suit a small, stable set of jobs.

Either mechanism can be combined with any merge strategy or early-check policy.
Verify that the configured required checks cover the intended jobs and handle intentional skips correctly.

### Renaming an individually required check

Branch rules match checks by their reported names. Moving a job into a reusable
workflow can change that name to `<calling job> / <called job>`.
See [GitHub's required check guidance](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).

The workflow and `.eclipsefdn` changes merge separately:

| Change merged first | Consequence |
| --- | --- |
| Branch rules | Existing workflow versions still emit the old names. PRs missing results under the new names are blocked. |
| Workflow | The workflow change itself can be blocked by the old required names unless it still emits them or an authorized maintainer bypasses protection. |

Open PRs may still report the old names after the switch. Fast
`.eclipsefdn` reviews reduce the transition time, but the workflow and
branch rules still change separately.

Temporarily removing the requirement leaves a window in which the queue can
merge a failing change. A forwarding job keeps the check enforced during the
switch at the cost of a temporary job and a cleanup change. See
[Rename a required check](merge-queue.md#rename-a-required-check) for the steps.

### What a collector changes

A stable required collector name lets each workflow version evaluate its
own jobs while open PRs continue reporting the same required check. The
constituent jobs still post results and logs as they finish. In the PR view,
GitHub marks the collector as required, so readers may need its log to see
which dependency failed. See
[Configure a collector](merge-queue.md#aggregate-results-in-collector-checks).

## Early expensive checks

PR workflows decide which checks give feedback early. A merge queue runs its
own required checks on the combined revision.

| PR-time policy | When it fits | Trade-off |
| --- | --- | --- |
| Every PR update | Early feedback is useful and affordable. | More CI runs and, for protected credentials, potentially more approvals. |
| Internal PRs automatically | Internal branches can run with credentials while fork runs need approval. | Fork authors need an on-demand run or have to wait for queue feedback. |
| On demand | Early checks help with debugging but most PRs can defer them. | A maintainer may need to apply a label or dispatch a workflow. |
| No early run | The check rarely fails and the queue enforces it. | Authors get their first result at queue time. |

### Request an early run

A PR label lets a maintainer request feedback on a fork PR where the workflow
supports it. A manual dispatch suits a branch in the upstream repository and
uses its workflow revision. A dispatch in a fork does not grant access to
upstream credentials. If a PR workflow runs fork code with credentials, an
approval must cover the revision that actually runs.

See the [QNX label recipe](../../.github/workflows/bazel-qnx-pr.md#request-early-qnx-checks-for-fork-prs-optional)
and [manual run recipe](../../.github/workflows/bazel-qnx-pr.md#start-qnx-checks-manually-optional).

## Further reading

The [QNX validation design](qnx-validation-design.md) records the requirements,
event and revision matrix, and credential and approval decisions behind the
QNX setups.
