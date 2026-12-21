<!-- ----------------------------------------------------------------------------
  Copyright (c) 2026 Contributors to the Eclipse Foundation

  See the NOTICE file(s) distributed with this work for additional
  information regarding copyright ownership.

  This program and the accompanying materials are made available under the
  terms of the Apache License Version 2.0 which is available at
  https://www.apache.org/licenses/LICENSE-2.0

  SPDX-License-Identifier: Apache-2.0
----------------------------------------------------------------------------- -->

# Configure a merge queue

A merge queue checks whether changes that passed CI separately still work
together before they land on a shared branch. If PR A and PR B both pass on
their own, GitHub also checks B together with A and the latest target branch
when B is queued behind A. GitHub merges the checked combination once its
required checks pass.

GitHub creates that combined revision automatically. Authors can queue a ready
PR without repeatedly updating their branches and waiting for CI before they
can merge. This is especially useful on branches where several people merge
changes throughout the day. See [GitHub's overview of merge queues](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue#about-merge-queues).

## Setup checklist

1. [Run CI on merge groups](#run-ci-on-merge-groups)
2. [Choose which checks to require](#choose-which-checks-to-require)
3. [Require the queue and checks in branch protection](#require-the-queue-and-checks-in-branch-protection)
4. [Verify merge-blocking behavior](#verify-merge-blocking-behavior)
5. [Recover from a queue failure](#recover-from-a-queue-failure)

## Run CI on merge groups

Add `merge_group` with `checks_requested` to the workflows that report required
checks. Keep any existing PR triggers. In queue runs, check out the merge-group
revision (`github.sha`), which includes the combined changes the queue is testing.

Check that each required job can run with the credentials and permissions
available on `merge_group`. The branch rules determine which results the
queue waits for.

## Choose which checks to require

### Require individual checks

List each check that must pass in the branch rules. Use the full names GitHub
reports, including distinct names for required matrix entries. Make sure each
listed check actually runs on `merge_group`. Update the branch rules when
renaming a required check. If the names change across repositories, see
[Rename a required check](#rename-a-required-check).

### Aggregate results in collector checks

A collector reports one required result for a set of jobs. Add it to the
workflow that runs those jobs, and give it a stable name across PR and queue
runs. If several workflows own required validation, each can report its own
collector. See [the trade-offs of both approaches](validation-policy.md#required-validation-checks).

Add the job below under `jobs:` and replace `build` and `test` with the IDs
of the validation jobs that must pass. Require **Merge validation**, or the
name you choose for the collector, in the branch rules.

```yaml
  mergeable:
    name: Merge validation
    needs: [build, test]
    if: ${{ always() }}
    runs-on: ubuntu-24.04
    permissions: {}
    timeout-minutes: 2

    steps:
      - name: Check required job results
        if: ${{ always() }}
        shell: python
        env:
          REQUIRED_JOBS: ${{ toJSON(needs) }}
          RUN_CANCELLED: ${{ cancelled() }}
          EVENT_NAME: ${{ github.event_name }}
          ALLOW_SKIPPED_JOBS: ''
        run: |
          import json
          import os

          jobs = json.loads(os.environ["REQUIRED_JOBS"])
          # Queue runs require every listed job to succeed.
          optional = set()
          if os.environ["EVENT_NAME"] == "pull_request":
              optional.update(os.environ["ALLOW_SKIPPED_JOBS"].split())

          failed = os.environ["RUN_CANCELLED"] == "true"
          if failed:
              print("::error::Workflow cancelled.")

          for name, job in jobs.items():
              result = job["result"]
              if result == "success" or (result == "skipped" and name in optional):
                  continue
              print(f"::error::{name} returned {result}.")
              failed = True

          raise SystemExit(int(failed))
```

The job and step use `always()` so the result check can report failures or
cancellations. List only jobs the collector can evaluate through `needs`.
For a matrix job, `needs` supplies one combined result. Use individual
required checks or separate job IDs if the branch rules need a result per
matrix entry.

The example requires success for every listed job. If a job intentionally
skips on particular PRs, set `ALLOW_SKIPPED_JOBS` to its job ID for those
events. Use spaces to separate multiple IDs. The collector ignores this
setting on queue runs and checks the result of every dependency.

Two kinds of skipping need particular care:

* **Workflow filters:** event or path filters can skip an entire required workflow, leaving its check pending and blocking a merge.
* **Job conditions:** GitHub treats conditionally skipped jobs as successful. Listing a job as required does not ensure that it runs; account for intentional skips in the collector.

See [GitHub's guidance on skipped required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks#handling-skipped-but-required-checks).

## Require the queue and checks in branch protection

In the repository's ruleset in the SCORE Otterdog configuration
(`.eclipsefdn/otterdog/eclipse-score.jsonnet`):

* Configure `required_merge_queue` for the repository's default branch.
* Add the selected individual checks or collectors to `required_status_checks`
  using the names GitHub reports.
* Review existing legacy branch protections as well as rulesets.
  An additional strict up-to-date requirement affects PRs before they enter the queue.
  See [up-to-date requirements](validation-policy.md#up-to-date-requirement).

A queue without required validation checks does not enforce build or test results.
Likewise, a collector that exists in a workflow but is absent from the required-check list does not block a merge.

## Verify merge-blocking behavior

Before relying on the setup, verify that:

* A successful PR can enter the queue and merge after a successful queue run.
* Required failures and cancellations block merging.
* Every required validation job runs on the queued revision, including jobs
  that only run at merge time.

GitHub's [merge queue documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)
describes the event and required-check configuration.

## Recover from a queue failure

Open the failed merge-group check and inspect its logs. Fix the issue in the
PR and queue it again so CI validates the new combination. If the failure
came from a change ahead in the queue, check the latest group before changing
your PR.

## Rename a required check

When the workflow and branch rules change separately, keep the old check
reporting while you switch the required name:

1. Add a temporary forwarding job that reports the old check name, including
   any spaces or ` / `. Make it depend on the replacement job and use
   `if: ${{ always() }}` so it evaluates failures and cancellations.
2. Fail the forwarding job unless the replacement succeeds on events that
   require it. Preserve only deliberate skips, such as a PR check that is
   enforced in the queue. Run the forwarding job on `merge_group` if the old
   check is required there. Otherwise a conditionally skipped job can satisfy
   the requirement. See [GitHub's guidance on skipped checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks#handling-skipped-but-required-checks).
3. Once the new check reports, switch the required name in the branch rules.
   Open PRs that still have results under the old name need a fresh run using
   the updated workflow. Rerunning the previous Actions run keeps its original
   revision. Remove the forwarding job after the switch.

For a matrix job, `needs` exposes one combined result. If you forward that
result to each old matrix check name, each of those checks depends on the
whole matrix. See [why required check names matter](validation-policy.md#renaming-an-individually-required-check).

## Further reading

* [Compare alternatives](validation-policy.md) to choose a configuration for your repository.
