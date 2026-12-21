# Run QNX checks with Bazel

Use the shared `bazel.yml` workflow to build, test or collect coverage with
QNX. Start with the SDK and runner setup on this page. For general inputs,
secrets and outputs, use the [Bazel workflow guide](bazel.md).

* [Run QNX checks on pull requests](bazel-qnx-pr.md) with or without a merge queue.
* [Read the QNX validation design](../../docs/ci/qnx-validation-design.md) for requirements and rationale.

## Set up QNX and virtual machines

For QNX tests in a VM, use the following inputs and secrets. Replace the Bazel
configuration and targets with your module's values. All three QNX secrets
must be available to the job. `qnx-license` contains a base64-encoded license file.

```yaml
with:
  setup-qnx-sdp: true
  setup-qemu: true
  bazel-configs: x86_64-qnx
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

## Measure coverage on QNX

For PR and queue events, start with the [QNX caller setup](bazel-qnx-pr.md).
Use the module's QNX coverage configuration and set `test-command: coverage`
on the QNX call. For a separate coverage job, use the same event routing and
secret mappings as the test job, with a distinct cache key. For example,
replace the coverage job's `with:` block with:

```yaml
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

The workflow applies QNX justifications when `setup-qnx-sdp` is enabled.
See [Collect coverage](bazel.md#collect-coverage) for the reporter, threshold and
artifact. Include coverage in the required checks or collector if it must
block merging. If coverage has its own caller workflow, give it the triggers,
concurrency and event policy appropriate for its role.
