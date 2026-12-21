# Copyright (c) 2026 Contributors to the Eclipse Foundation
# SPDX-License-Identifier: Apache-2.0
"""Check inline workflow preparation, report selection and the action boundary."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
import yaml


WORKFLOW = Path(__file__).resolve().parents[2] / '.github/workflows/bazel.yml'
JOBS = yaml.safe_load(WORKFLOW.read_text())['jobs']
STEPS = JOBS['bazel']['steps']
EXECUTE = WORKFLOW.parents[1] / 'actions/_bazel-execute/execute.py'
DEFAULTS = dict(BUILD_TARGETS='', TEST_TARGETS='', BAZEL_ARGS='', BUILD_ARGS='', TEST_ARGS='',
                EVENT_NAME='pull_request', EVENT_SHA='a' * 40, REPOSITORY='score/module',
                PR_HEAD_SHA='b' * 40, PR_HEAD_REPOSITORY='contributor/module',
                FORK_PR_LABEL='', APPROVAL_ENVIRONMENT='workflow-approval',
                WORKING_DIRECTORY='.', ARTIFACT_NAME='', EXTRA_ARTIFACT_PATHS='', BAZEL_CONFIGS='',
                TEST_COMMAND='test', COVERAGE_JUSTIFICATIONS='', COVERAGE_THRESHOLD='100',
                SETUP_QNX_SDP='false', QNX_CREDENTIALS_PRESENT='false', QNX_BAZELRC='')


def run_step(name, root, *, job='bazel', **values):
    """Run one inline workflow step with local paths replacing GitHub's runner environment."""
    # GitHub provides a separate output file for each step. Remove earlier step
    # outputs so failed steps cannot accidentally reuse a previous decision.
    (root / 'output').unlink(missing_ok=True)
    environment = {**os.environ, **DEFAULTS, 'GITHUB_WORKSPACE': str(root),
                   'GITHUB_OUTPUT': str(root / 'output'),
                   'COVERAGE_REPORT_DIRECTORY': str(root / 'coverage-report'), **values}
    steps = JOBS[job]['steps']
    step = next(step for step in steps if step.get('name') == name)
    command = [sys.executable, '-c', step['run']]
    return subprocess.run(command, cwd=root, env=environment,
                          text=True, capture_output=True)


@pytest.fixture
def bazel(tmp_path):
    """Record the composite wrapper's command and directory without a Bazel installation."""
    executable = tmp_path / 'bazel'
    executable.write_text('#!' + sys.executable + '\n' +
                          'import json, os, sys\n'
                          'with open(os.environ["COMMAND_LOG"], "a") as output:\n'
                          '    output.write(json.dumps([os.getcwd(), sys.argv[1:]]) + "\\n")\n')
    executable.chmod(0o755)
    return {'PATH': str(tmp_path) + os.pathsep + os.environ['PATH'],
            'COMMAND_LOG': str(tmp_path / 'commands')}


def test_internal_action_launches_its_script_in_the_selected_workspace(tmp_path, bazel):
    """The helper comes from the action revision while Bazel runs in the module workspace."""
    step = next(step for step in STEPS if step.get('name') == 'Execute Bazel commands')
    assert step['uses'] == '$/.github/actions/_bazel-execute'
    assert step['with']['working-directory'] == '${{ inputs.working-directory }}'
    action = yaml.safe_load(EXECUTE.with_name('action.yml').read_text())
    launch = action['runs']['steps'][0]
    assert launch['working-directory'] == '${{ inputs.working-directory }}'
    assert launch['env']['ACTION_DIRECTORY'] == '${{ github.action_path }}'
    workspace = tmp_path / 'examples/integration'
    workspace.mkdir(parents=True)
    action_directory = tmp_path / 'downloaded action'
    action_directory.mkdir()
    (action_directory / 'execute.py').symlink_to(EXECUTE)
    environment = {**os.environ, **DEFAULTS, **bazel, 'TEST_TARGETS': '//...',
                   'ACTION_DIRECTORY': str(action_directory)}
    result = subprocess.run([launch['shell'], '-c', launch['run']], cwd=workspace,
                            env=environment, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert [json.loads(line) for line in (tmp_path / 'commands').read_text().splitlines()] == [
        [str(workspace), ['test', '--lockfile_mode=error', '--', '//...']],
    ]


def test_harden_runner_audits_egress_from_the_first_step_for_every_caller():
    """Harden Runner observes only steps that start after it, so it must run first.

    The step has no condition because every caller gets the egress audit, and
    audit mode records connections without blocking them.
    """
    first = STEPS[0]
    assert re.fullmatch(r'step-security/harden-runner@[0-9a-f]{40}', first['uses'])
    assert first['with'] == {'egress-policy': 'audit'}
    assert 'if' not in first


@pytest.mark.parametrize('action', ['setup-bazel-cache', 'unblock-user-namespace-for-linux-sandbox'])
def test_bazel_setup_uses_the_selected_workspace(action):
    """Cache and sandbox setup must use the module workspace's Bazel version."""
    step = next(step for step in STEPS
                if step.get('uses', '').startswith(f'eclipse-score/cicd-actions/{action}@'))
    assert step['with']['working-directory'] == '${{ inputs.working-directory }}'


@pytest.mark.parametrize('values', [
    {}, {'BUILD_TARGETS': '  ', 'TEST_TARGETS': '  '},
    {'TEST_TARGETS': '//...', 'EVENT_NAME': 'pull_request_target'},
    {'TEST_TARGETS': '//...', 'TEST_ARGS': '"unterminated'},
])
def test_invalid_requests_fail_before_setup(tmp_path, values):
    assert run_step('Validate request', tmp_path, **values).returncode != 0


def test_netrc_is_available_to_cache_setup_and_cleaned_after_its_post_step():
    """Post actions run in reverse order; credentials must outlive cache finalization."""
    setup = next(step for step in STEPS if step.get('name') == 'Configure Netrc for dependency downloads')
    cache = next(step for step in STEPS if step.get('name') == 'Setup Bazel with shared caching')
    assert setup['uses'] == '$/.github/actions/_setup-netrc'
    assert setup['with']['content'] == '${{ secrets.netrc }}'
    assert STEPS.index(setup) < STEPS.index(cache)
    action = yaml.safe_load((WORKFLOW.parents[1] / 'actions/_setup-netrc/action.yml').read_text())
    assert action['runs']['post'] == 'cleanup.cjs'
    assert action['runs']['post-if'] == 'always()'


def test_build_only_validation_disables_report_upload(tmp_path):
    assert run_step('Validate request', tmp_path, BUILD_TARGETS='//...').returncode == 0
    assert (tmp_path / 'output').read_text().splitlines()[0] == 'has-results=false'


def test_qnx_setup_requires_all_credentials_before_checkout(tmp_path):
    result = run_step('Validate request', tmp_path, BUILD_TARGETS='//...', SETUP_QNX_SDP='true',
                      PR_HEAD_REPOSITORY=DEFAULTS['REPOSITORY'])
    assert result.returncode != 0
    assert 'setup-qnx-sdp requires qnx-license, qnx-user and qnx-password secrets.' in result.stderr
    assert not (tmp_path / 'output').exists()


@pytest.mark.parametrize('enabled, credentials', [('false', 'false'), ('false', 'true'), ('true', 'true')])
def test_optional_qnx_setup_accepts_normal_jobs_and_complete_credentials(tmp_path, enabled, credentials):
    result = run_step('Validate request', tmp_path, BUILD_TARGETS='//...',
                      SETUP_QNX_SDP=enabled, QNX_CREDENTIALS_PRESENT=credentials,
                      PR_HEAD_REPOSITORY=DEFAULTS['REPOSITORY'])
    assert result.returncode == 0, result.stderr


def test_qnx_and_qemu_setup_are_independent_and_preserve_cache_defaults():
    """QEMU is explicit even for QNX tests; only SDK setup changes cache policy."""
    qnx = next(step for step in STEPS if step.get('name') == 'Setup QNX SDP')
    qemu = next(step for step in STEPS if step.get('name') == 'Setup QEMU')
    cache = next(step for step in STEPS if step.get('name') == 'Setup Bazel with shared caching')
    execute = next(step for step in STEPS if step.get('name') == 'Execute Bazel commands')
    assert qnx['if'] == '${{ inputs.setup-qnx-sdp }}'
    assert qemu['if'] == '${{ inputs.setup-qemu }}'
    assert STEPS.index(qnx) < STEPS.index(cache) < STEPS.index(execute)
    assert STEPS.index(qemu) < STEPS.index(execute)
    assert 'GITHUB_WORKSPACE' not in qnx.get('env', {})
    for key in ('repository-cache-restore', 'repository-cache-save'):
        assert cache['with'][key] == "${{ inputs.setup-qnx-sdp && 'false' || 'auto' }}"
    for key in ('external-cache-restore', 'external-cache-save'):
        assert cache['with'][key] == '${{ !inputs.setup-qnx-sdp }}'
    # The disk cache stays enabled with QNX; only the event decides whether it is saved.
    assert 'disk-cache-restore' not in cache['with']
    assert 'setup-qnx-sdp' not in cache['with']['disk-cache-save']


@pytest.mark.parametrize('failed', ['', 'tee', 'control', 'trigger'])
def test_qemu_host_preparation_installs_kvm_rule_and_propagates_failures(tmp_path, failed):
    """Record privileged commands without running sudo or modifying device permissions."""
    action = yaml.safe_load((WORKFLOW.parents[1] / 'actions/_setup-qemu/action.yml').read_text())
    step = next(step for step in action['runs']['steps'] if step.get('name') == 'Enable KVM access')
    sudo = tmp_path / 'sudo'
    sudo.write_text('#!' + sys.executable + '\n'
                    'import json, os, sys\n'
                    'payload = sys.stdin.read() if sys.argv[1] == "tee" else ""\n'
                    'with open(os.environ["COMMAND_LOG"], "a") as output:\n'
                    '    output.write(json.dumps([sys.argv[1:], payload]) + "\\n")\n'
                    'sys.exit(23 if os.environ["FAIL_COMMAND"] in sys.argv[1:] else 0)\n')
    sudo.chmod(0o755)
    log = tmp_path / 'commands'
    environment = {**os.environ, 'PATH': str(tmp_path) + os.pathsep + os.environ['PATH'],
                   'COMMAND_LOG': str(log), 'FAIL_COMMAND': failed}
    result = subprocess.run([step['shell'], '-c', step['run']], env=environment, capture_output=True, text=True)
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert calls[0] == [['tee', '/etc/udev/rules.d/99-kvm4all.rules'],
                        'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"\n']
    if failed:
        assert result.returncode == 23
        assert failed in calls[-1][0]
    else:
        assert result.returncode == 0, result.stderr
        assert [args for args, _ in calls[1:]] == [
            ['udevadm', 'control', '--reload-rules'], ['udevadm', 'trigger', '--name-match=kvm'],
        ]


@pytest.mark.parametrize('initially_allowed, sysctl_works, expected_sudo_calls, succeeds', [
    (True, True, 0, True),
    (False, True, 1, True),
    (False, False, 1, False),
])
def test_user_namespace_opt_in_lifts_the_host_restriction_only_when_needed(
        tmp_path, initially_allowed, sysctl_works, expected_sudo_calls, succeeds):
    """Simulate the AppArmor restriction with a marker file the fake sysctl removes."""
    step = next(step for step in STEPS if step.get('name') == 'Allow unprivileged user namespaces')
    assert step['if'] == '${{ inputs.allow-unprivileged-userns }}'
    assert STEPS.index(step) < STEPS.index(next(step for step in STEPS
                                                if step.get('name') == 'Setup Bazel with shared caching'))
    restricted = tmp_path / 'restricted'
    if not initially_allowed:
        restricted.touch()
    (tmp_path / 'unshare').write_text(f'#!/bin/sh\ntest ! -e {restricted}\n')
    (tmp_path / 'sudo').write_text(
        f'#!/bin/sh\necho "$@" >> {tmp_path}/sudo-calls\n' +
        (f'rm -f {restricted}\n' if sysctl_works else 'exit 1\n'))
    for name in ('unshare', 'sudo'):
        (tmp_path / name).chmod(0o755)
    environment = {**os.environ, 'PATH': str(tmp_path) + os.pathsep + os.environ['PATH']}
    result = subprocess.run([step['shell'], '-c', step['run']], env=environment, capture_output=True, text=True)
    assert (result.returncode == 0) == succeeds, result.stderr
    log = tmp_path / 'sudo-calls'
    calls = log.read_text().splitlines() if log.exists() else []
    assert calls == ['sysctl kernel.apparmor_restrict_unprivileged_userns=0'] * expected_sudo_calls


def test_nested_workspace_selects_standard_test_reports_and_retains_explicit_name(tmp_path):
    (tmp_path / 'examples/integration').mkdir(parents=True)
    result = run_step('Prepare workspace and report paths', tmp_path,
                      WORKING_DIRECTORY='examples/integration', ARTIFACT_NAME='existing-docs-input')
    assert result.returncode == 0, result.stderr
    outputs = (tmp_path / 'output').read_text()
    assert 'artifact-name=existing-docs-input\n' in outputs
    assert outputs.splitlines()[2:-1] == [
        f'{tmp_path}/examples/integration/bazel-testlogs/**/*.xml',
        f'{tmp_path}/examples/integration/bazel-testlogs/**/*.log',
    ]


def test_default_report_names_do_not_collide_between_invocations(tmp_path):
    names = []
    for _ in range(2):
        (tmp_path / 'output').unlink(missing_ok=True)
        assert run_step('Prepare workspace and report paths', tmp_path).returncode == 0
        names.append((tmp_path / 'output').read_text().splitlines()[0])
    assert names[0] != names[1]


@pytest.mark.parametrize('directory', ['..', '/tmp', 'missing'])
def test_workspace_must_exist_inside_checkout(tmp_path, directory):
    assert run_step('Prepare workspace and report paths', tmp_path,
                    WORKING_DIRECTORY=directory).returncode != 0


@pytest.mark.parametrize('extra_path', [
    '/etc/passwd', '../secret.txt', 'bazel-bin/../../secret.txt',
    # The upload action's exclusion and comment syntax cannot be anchored to the workspace.
    '!bazel-bin/unrequested.txt', '# SBOM',
])
def test_extra_artifact_paths_rejects_lines_it_cannot_anchor_to_the_workspace(tmp_path, extra_path):
    prepared = run_step('Prepare workspace and report paths', tmp_path,
                        EXTRA_ARTIFACT_PATHS=f'bazel-bin/sbom.spdx.json\n{extra_path}\n')
    assert prepared.returncode != 0
    assert 'extra-artifact-paths' in prepared.stderr and extra_path in prepared.stderr


def test_extra_artifact_paths_input_reaches_the_prepare_step():
    prepare = next(step for step in STEPS if step.get('id') == 'prepare')
    assert prepare['env']['EXTRA_ARTIFACT_PATHS'] == '${{ inputs.extra-artifact-paths }}'


# The upload scenarios below use a nested workspace so that the tests also show
# that extra paths are anchored to `working-directory`, not to the checkout root.
UPLOAD_WORKSPACE = 'examples/integration'

# Standard Bazel test reports, which test jobs always upload.
TEST_REPORTS = {
    'bazel-testlogs/pkg/test/test.xml',
    'bazel-testlogs/pkg/test/test.log',
}

# Outputs that consumer repositories want to upload in addition to the reports.
REQUESTED_OUTPUTS = {
    'bazel-testlogs/platform_integration_tests/group/test/test.outputs/trace.dlt',
    'bazel-testlogs/tests/compatibility/consumers/test.outputs/consumer/report.txt',
    'bazel-bin/sbom.spdx.json',
}

# A build output that nobody asked for; it must never be uploaded.
UNREQUESTED_OUTPUT = 'bazel-bin/unrequested.txt'

# The caller's `extra-artifact-paths` input selecting REQUESTED_OUTPUTS with a
# glob, a directory and a single file. The blank line must be ignored.
EXTRA_ARTIFACT_PATHS = '''
bazel-testlogs/platform_integration_tests/*/*/test.outputs/*.dlt

bazel-testlogs/tests/compatibility/consumers/test.outputs/consumer/
bazel-bin/sbom.spdx.json
'''

# The coverage report is created outside the workspace, in the runner's temp directory.
COVERAGE_REPORT = 'coverage-report/index.html'

# Validation inputs for the three kinds of Bazel jobs.
JOB_REQUESTS = {
    'test': dict(TEST_TARGETS='//...'),
    'coverage': dict(TEST_TARGETS='//...', TEST_COMMAND='coverage'),
    'build': dict(BUILD_TARGETS='//...'),
}


def in_workspace(paths):
    """Return workspace-relative paths relative to the test root, like the upload results."""
    return {f'{UPLOAD_WORKSPACE}/{path}' for path in paths}


def read_step_outputs(root):
    """Parse the step's GITHUB_OUTPUT file, including multiline `name<<DELIMITER` values."""
    output_file = root / 'output'
    lines = output_file.read_text().splitlines() if output_file.exists() else []
    outputs = {}
    while lines:
        line = lines.pop(0)
        multiline = re.fullmatch(r'([\w-]+)<<(.+)', line)
        if multiline:
            name, delimiter = multiline.groups()
            end = lines.index(delimiter)
            outputs[name], lines = '\n'.join(lines[:end]), lines[end + 1:]
        else:
            name, value = line.split('=', 1)
            outputs[name] = value
    return outputs


def create_bazel_outputs(root, workspace, files):
    """Create files the way Bazel does: in an output base, linked into the workspace.

    Bazel places `bazel-bin` and `bazel-testlogs` symlinks in the workspace, so
    the upload must follow these symlinks to find the files.
    """
    for relative in files:
        output_tree, path = relative.split('/', 1)
        target = root / 'bazel-output-base' / output_tree
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        (target / path).touch()
        link = workspace / output_tree
        if not link.exists():
            link.symlink_to(target, target_is_directory=True)


def expand_upload_paths(root, paths):
    """Return the files actions/upload-artifact collects for the given `path` lines.

    Like the upload action, this ignores blank lines, expands globs and uploads
    directories recursively. Results are relative to the test root.
    """
    files = set()
    for pattern in paths:
        if not pattern:
            continue
        for match in root.glob(str(Path(pattern).relative_to(root))):
            candidates = match.rglob('*') if match.is_dir() else [match]
            files.update(str(path.relative_to(root)) for path in candidates if path.is_file())
    return files


def run_bazel_job_upload(root, job, extra_artifact_paths=''):
    """Run the workflow's report steps for one job and return the uploaded files.

    Returns None if the upload step is skipped. The test root stands in for both
    the checkout and the runner's temp directory.
    """
    workspace = root / UPLOAD_WORKSPACE
    workspace.mkdir(parents=True)
    request = JOB_REQUESTS[job]

    # 1. Validation decides whether the job produces test reports at all.
    validated = run_step('Validate request', root, **request)
    assert validated.returncode == 0, validated.stderr
    validate_outputs = read_step_outputs(root)

    # 2. Preparation turns the inputs into absolute upload paths before Bazel runs.
    prepared = run_step('Prepare workspace and report paths', root, WORKING_DIRECTORY=UPLOAD_WORKSPACE,
                        EXTRA_ARTIFACT_PATHS=extra_artifact_paths)
    assert prepared.returncode == 0, prepared.stderr
    prepare_outputs = read_step_outputs(root)

    # 3. Bazel runs and leaves reports, requested outputs and unrelated outputs.
    create_bazel_outputs(root, workspace, TEST_REPORTS | REQUESTED_OUTPUTS | {UNREQUESTED_OUTPUT})
    if job == 'coverage':
        (root / COVERAGE_REPORT).parent.mkdir()
        (root / COVERAGE_REPORT).write_text('coverage report')

    # 4. Coverage jobs select the archived coverage report; other jobs skip this step.
    coverage_outputs = {}
    if job == 'coverage':
        selected = run_step('Select coverage results', root)
        assert selected.returncode == 0, selected.stderr
        coverage_outputs = read_step_outputs(root)

    # 5. The upload step's condition and `path` lines decide what is uploaded.
    context = {
        'always()': True,
        'steps.prepare.outcome': 'success',
        'steps.validate.outputs.has-results': validate_outputs['has-results'],
        'steps.prepare.outputs.result-paths': prepare_outputs['result-paths'],
        'steps.prepare.outputs.extra-artifact-paths': prepare_outputs.get('extra-artifact-paths', ''),
        'steps.coverage-results.outputs.result-paths': coverage_outputs.get('result-paths', ''),
    }
    upload = next(step for step in STEPS if step.get('id') == 'upload')
    if not evaluate(upload['if'], **context):
        return None
    # A path line can evaluate to several paths, so split again after evaluation.
    paths = '\n'.join(evaluate(line, **context) for line in upload['with']['path'].splitlines())
    return expand_upload_paths(root, paths.splitlines())


def test_test_job_without_extra_paths_uploads_only_test_reports(tmp_path):
    # Given a test job without extra-artifact-paths
    # When the job uploads its results
    uploaded = run_bazel_job_upload(tmp_path, 'test')

    # Then only the XML and log reports are uploaded
    assert uploaded == in_workspace(TEST_REPORTS)


def test_test_job_uploads_extra_paths_together_with_test_reports(tmp_path):
    # Given a test job that requests extra test and build outputs
    # When the job uploads its results
    uploaded = run_bazel_job_upload(tmp_path, 'test', EXTRA_ARTIFACT_PATHS)

    # Then the artifact contains the test reports and the requested outputs, but
    # no unrequested outputs
    assert uploaded == in_workspace(TEST_REPORTS | REQUESTED_OUTPUTS)


def test_coverage_job_uploads_extra_paths_together_with_coverage_report(tmp_path):
    # Given a coverage job that requests extra test and build outputs
    # When the job uploads its results
    uploaded = run_bazel_job_upload(tmp_path, 'coverage', EXTRA_ARTIFACT_PATHS)

    # Then the coverage report replaces the test reports, as without extra
    # paths, and the requested outputs are added
    assert uploaded == {COVERAGE_REPORT} | in_workspace(REQUESTED_OUTPUTS)


def test_build_only_job_uploads_only_extra_paths(tmp_path):
    # Given a build-only job that requests extra outputs
    # When the job uploads its results
    uploaded = run_bazel_job_upload(tmp_path, 'build', EXTRA_ARTIFACT_PATHS)

    # Then the requested outputs are uploaded, but no test reports, because a
    # build-only job does not produce any
    assert uploaded == in_workspace(REQUESTED_OUTPUTS)


def test_build_only_job_without_extra_paths_skips_the_upload(tmp_path):
    # Given a build-only job without extra-artifact-paths
    # When the job reaches the upload step
    uploaded = run_bazel_job_upload(tmp_path, 'build')

    # Then the upload step is skipped and no artifact is created
    assert uploaded is None


def test_coverage_upload_uses_the_centrally_selected_report_directory(tmp_path):
    report = tmp_path / 'coverage-report'
    report.mkdir()
    (report / 'index.html').write_text('coverage report')
    result = run_step('Select coverage results', tmp_path)
    assert result.returncode == 0, result.stderr
    output = (tmp_path / 'output').read_text()
    assert f'{tmp_path}/coverage-report\n' in output
    assert 'bazel-testlogs' not in output


@pytest.mark.parametrize('values', [
    {'TEST_TARGETS': '//...', 'TEST_COMMAND': 'clean'},
    {'BUILD_TARGETS': '//...', 'TEST_COMMAND': 'coverage'},
])
def test_invalid_coverage_requests_fail_before_setup(tmp_path, values):
    assert run_step('Validate request', tmp_path, **values).returncode != 0


@pytest.mark.parametrize('configs', ['--config=linux', 'linux,tsan', 'linux $(touch marker)'])
def test_config_names_do_not_accept_flags_or_shell_expressions(tmp_path, configs):
    assert run_step('Validate request', tmp_path, TEST_TARGETS='//...', BAZEL_CONFIGS=configs).returncode != 0
    assert not (tmp_path / 'marker').exists()


def test_empty_coverage_archive_falls_back_to_test_results(tmp_path):
    (tmp_path / 'coverage-report').mkdir()
    result = run_step('Select coverage results', tmp_path)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / 'output').read_text() == ''


@pytest.mark.parametrize('archive', [False, True])
def test_coverage_upload_selects_archive_or_nested_workspace_test_reports(tmp_path, archive):
    """A failed command can leave test logs, with or without an archived coverage report."""
    workspace = tmp_path / 'examples/integration'
    logs = workspace / 'bazel-testlogs/pkg/test'
    logs.mkdir(parents=True)
    (logs / 'test.xml').write_text('<testsuite/>')
    (logs / 'test.log').write_text('test output')
    (logs / 'tool.log').write_text('additional test tool output')
    (logs / 'temporary.txt').write_text('not a report')
    if archive:
        report = tmp_path / 'coverage-report'
        report.mkdir()
        (report / 'index.html').write_text('coverage report')
    prepared = run_step('Prepare workspace and report paths', tmp_path,
                        WORKING_DIRECTORY='examples/integration')
    assert prepared.returncode == 0, prepared.stderr
    test_paths = (tmp_path / 'output').read_text().splitlines()[2:-1]
    (tmp_path / 'output').unlink()
    selected = run_step('Select coverage results', tmp_path)
    assert selected.returncode == 0, selected.stderr
    coverage_path = (tmp_path / 'output').read_text().removeprefix('result-paths=').strip()
    # The upload expression falls back to the prepared XML/log paths without an archive.
    paths = [coverage_path] if coverage_path else test_paths
    assert paths == ([str(tmp_path / 'coverage-report')] if archive else [
        str(workspace / 'bazel-testlogs/**/*.xml'), str(workspace / 'bazel-testlogs/**/*.log'),
    ])
    # Extra tool logs must survive the fallback, while unrelated files stay out.
    selected_reports = {path.name for pattern in test_paths
                        for path in workspace.glob(str(Path(pattern).relative_to(workspace)))}
    assert selected_reports == {'test.xml', 'test.log', 'tool.log'}


PR_EVENTS = ('pull_request', 'pull_request_target')
# Events whose payload describes a PR, including events that never build fork code.
PR_PAYLOAD_EVENTS = (*PR_EVENTS, 'pull_request_review')


def evaluate(expression, *, event='pull_request_target', fork=True, qnx=True,
             label='', labels=(), environment='workflow-approval', head_repository=None,
             actor='contributor', author=None, changed_label='', action='', state='open',
             **extra_values):
    """Evaluate a workflow expression using explicit event and input values."""
    if head_repository is None:
        head_repository = 'contributor/module' if fork else DEFAULTS['REPOSITORY']
    pull_request = event in PR_PAYLOAD_EVENTS
    # Replace longer property paths before their github.event.pull_request prefix.
    labelled = {item.casefold() for item in labels} if pull_request else set()
    author = author or actor
    values = {
        'contains(github.event.pull_request.labels.*.name, inputs.fork-pr-label)':
            label.casefold() in labelled,
        "contains(github.event.pull_request.labels.*.name, 'test-qnx')": 'test-qnx' in labelled,
        'github.event.pull_request.state': state,
        'github.event.action': action,
        # Only labeled and unlabeled events carry the changed label.
        'github.event.label.name': changed_label,
        'github.event.label': changed_label,
        'github.event_name': event,
        'github.event.pull_request.head.repo.full_name': head_repository if pull_request else '',
        'github.event.pull_request.user.login': author if pull_request else '',
        'github.event.pull_request': pull_request,
        'github.repository': DEFAULTS['REPOSITORY'],
        'github.actor': actor,
        'inputs.setup-qnx-sdp': qnx,
        'inputs.fork-pr-label': label,
        'inputs.environment-name': environment,
    }
    expression = expression.strip().removeprefix('${{').removesuffix('}}').strip()
    # The URL is only checked for emptiness; any non-empty text represents it.
    expression = re.sub(r"format\([^)]*\)", "'url'", expression)
    # GitHub compares strings case-insensitively. Preserve explicitly supplied
    # values used as paths because the runner filesystem is case-sensitive.
    values = {key: value.casefold() if isinstance(value, str) else value for key, value in values.items()}
    for key, value in {**values, **extra_values}.items():
        expression = expression.replace(key, repr(value))
    expression = expression.replace('&&', ' and ').replace('||', ' or ')
    # GitHub's ! negates only the next operand, unlike Python's lower-precedence not.
    expression = re.sub(r"!(?!=)\s*(True|False|'[^']*')", r'(not \1)', expression)
    assert re.search(r'!(?!=)', expression) is None, expression
    return eval('(' + expression + ')', {'__builtins__': {}}, {})


def documented_examples(path):
    """Return YAML examples from a workflow guide."""
    examples = [yaml.safe_load(block) for block in re.findall(r'```yaml\n(.*?)```', path.read_text(), re.DOTALL)]
    return [example for example in examples if isinstance(example, dict)]


def documented_qnx_caller(name):
    """Return the named caller from the QNX guide."""
    caller, = [example for example in documented_examples(WORKFLOW.parent / 'bazel-qnx-pr.md')
               if example.get('name') == name]
    return caller


@pytest.mark.parametrize('changed_label, separate', [
    ('', False),
    ('test-qnx', False),
    ('Test-QNX', False),
    ('documentation', True),
])
def test_documented_label_caller_keeps_other_label_runs_out_of_the_group(changed_label, separate):
    """Runs for other labels must not cancel the build of the selecting label."""
    group = documented_qnx_caller('QNX checks on request')['concurrency']['group']
    suffix = group.split('${{ github.event.pull_request.number }}', maxsplit=1)[1]
    # The evaluator only models format() as non-empty; check the run-specific text.
    assert "format('-{0}', github.run_id)" in suffix
    assert bool(evaluate(suffix, event='pull_request', changed_label=changed_label)) == separate


@pytest.mark.parametrize('event, fork, author, actor, runs', [
    ('pull_request', False, 'maintainer', 'maintainer', True),
    ('pull_request_target', False, 'maintainer', 'maintainer', False),
    ('pull_request', True, 'contributor', 'contributor', False),
    ('pull_request_target', True, 'contributor', 'contributor', True),
    # Dependabot PRs receive no Actions secrets on pull_request. Routing by
    # author keeps them on pull_request_target when a maintainer pushes or labels.
    ('pull_request', False, 'dependabot[bot]', 'dependabot[bot]', False),
    ('pull_request_target', False, 'dependabot[bot]', 'dependabot[bot]', True),
    ('pull_request', False, 'dependabot[bot]', 'maintainer', False),
    ('pull_request_target', False, 'dependabot[bot]', 'maintainer', True),
    ('merge_group', False, 'maintainer', 'maintainer', True),
    ('push', False, 'maintainer', 'maintainer', True),
    ('workflow_dispatch', False, 'maintainer', 'maintainer', True),
])
def test_documented_caller_without_queue_routes_each_pr_to_one_event(event, fork, author, actor, runs):
    """Without a queue, select the event that provides credentials."""
    caller = documented_qnx_caller('QNX checks')
    condition = caller['jobs']['qnx']['if']
    assert evaluate(condition, event=event, fork=fork, author=author, actor=actor) == runs


@pytest.mark.parametrize('action, changed_label, labels, state, fork, author, runs', [
    ('labeled', 'test-qnx', ['test-qnx'], 'open', True, 'contributor', True),
    ('labeled', 'docs', ['test-qnx', 'docs'], 'open', True, 'contributor', False),
    ('unlabeled', 'test-qnx', [], 'open', True, 'contributor', False),
    ('synchronize', '', ['test-qnx'], 'open', True, 'contributor', True),
    ('synchronize', '', [], 'open', True, 'contributor', False),
    ('reopened', '', ['test-qnx'], 'open', True, 'contributor', True),
    ('closed', '', ['test-qnx'], 'closed', True, 'contributor', False),
    ('synchronize', '', ['test-qnx'], 'open', False, 'maintainer', False),
    ('synchronize', '', ['test-qnx'], 'open', True, 'dependabot[bot]', False),
])
def test_documented_early_caller_selects_open_labelled_fork_prs(
        action, changed_label, labels, state, fork, author, runs):
    """Only selected fork events start an approval request."""
    caller = documented_qnx_caller('QNX checks on request')
    condition = caller['jobs']['qnx']['if']
    assert evaluate(condition, action=action, changed_label=changed_label,
                    labels=labels, state=state, fork=fork, author=author) == runs


@pytest.mark.parametrize('event, fork, author, results, cancelled, failed_job', [
    ('pull_request', True, 'contributor', ['skipped', 'success'], False, None),
    ('pull_request', False, 'dependabot[bot]', ['skipped', 'success'], False, None),
    ('pull_request', True, 'contributor', ['skipped', 'skipped'], False, 'build'),
    ('pull_request', False, 'maintainer', ['skipped', 'success'], False, 'qnx'),
    ('pull_request', True, 'contributor', ['skipped', 'failure'], False, 'build'),
    ('merge_group', False, 'maintainer', ['success', 'success'], False, None),
    ('merge_group', False, 'maintainer', ['success', 'skipped'], False, 'build'),
    ('merge_group', False, 'maintainer', ['cancelled', 'success'], False, 'qnx'),
    ('merge_group', False, 'maintainer', ['success', 'success'], True, 'Workflow cancelled'),
])
def test_documented_queue_collector_enforces_required_results(
        event, fork, author, results, cancelled, failed_job):
    """Run the shared collector with the QNX skip setting and an ordinary build job."""
    guide = WORKFLOW.parents[2] / 'docs/ci/merge-queue.md'
    collector, = [example['mergeable'] for example in documented_examples(guide)
                  if 'mergeable' in example]
    qnx_guide = WORKFLOW.parent / 'bazel-qnx-pr.md'
    skip_rule, = [example['ALLOW_SKIPPED_JOBS'] for example in documented_examples(qnx_guide)
                  if 'ALLOW_SKIPPED_JOBS' in example]
    step, = collector['steps']
    allowed_jobs = evaluate(skip_rule, event=event, fork=fork, author=author)
    jobs = {name: {'result': result}
            for name, result in zip(('qnx', 'build'), results, strict=True)}

    completed = subprocess.run(
        [sys.executable, '-c', step['run']],
        env={**os.environ, 'REQUIRED_JOBS': json.dumps(jobs),
             'RUN_CANCELLED': str(cancelled).lower(),
             'EVENT_NAME': event, 'ALLOW_SKIPPED_JOBS': allowed_jobs},
        capture_output=True, text=True, check=False,
    )

    if failed_job is None:
        assert completed.returncode == 0
    else:
        assert completed.returncode == 1
        assert f'::error::{failed_job}' in completed.stdout


@pytest.mark.parametrize('event, fork, qnx, label, labels, environment, gated, outcome', [
    # QNX fork PRs on the target event wait for approval when selected by label.
    ('pull_request_target', True, True, 'test-qnx', [], 'workflow-approval', False, 'skipped'),
    ('pull_request_target', True, True, 'test-qnx', ['test-qnx-extra'], 'workflow-approval', False, 'skipped'),
    ('pull_request_target', True, True, 'test-qnx', ['test-qnx'], 'workflow-approval', True, 'success'),
    ('pull_request_target', True, True, 'test-qnx', ['TEST-QNX'], 'workflow-approval', True, 'success'),
    ('pull_request_target', True, True, 'TEST-QNX', ['test-qnx'], 'workflow-approval', True, 'success'),
    ('pull_request_target', True, True, '', [], 'workflow-approval', True, 'success'),
    # Invalid target-event requests fail validation without requesting approval,
    # even when the label filter would skip a valid request.
    ('pull_request_target', True, True, 'test-qnx', ['test-qnx'], '', False, 'failure'),
    ('pull_request_target', True, False, 'test-qnx', ['test-qnx'], 'workflow-approval', False, 'failure'),
    ('pull_request_target', True, False, 'test-qnx', [], 'workflow-approval', False, 'failure'),
    ('pull_request_target', False, False, 'test-qnx', [], 'workflow-approval', False, 'failure'),
    ('pull_request_target', False, True, 'test-qnx', [], 'workflow-approval', False, 'success'),
    # QNX fork PRs have no credentials on pull_request, so they skip the build
    # whatever their labels; other fork PRs honor the label filter.
    ('pull_request', True, True, '', [], 'workflow-approval', False, 'skipped'),
    ('pull_request', True, True, 'test-qnx', [], 'workflow-approval', False, 'skipped'),
    ('pull_request', True, True, 'test-qnx', ['test-qnx'], 'workflow-approval', False, 'skipped'),
    ('pull_request', True, False, 'test-qnx', [], 'workflow-approval', False, 'skipped'),
    ('pull_request', True, False, 'test-qnx', ['test-qnx'], 'workflow-approval', False, 'success'),
    ('pull_request', True, False, '', [], '', False, 'success'),
    ('pull_request', False, False, 'test-qnx', [], '', False, 'success'),
    ('pull_request', False, True, 'test-qnx', [], 'workflow-approval', False, 'success'),
    # Other events with a PR payload are not subject to the fork label filter.
    ('pull_request_review', True, False, 'test-qnx', [], '', False, 'success'),
    # Trusted events always run directly, independently of labels and forks.
    ('merge_group', True, True, 'test-qnx', [], 'workflow-approval', False, 'success'),
    ('merge_group', False, False, 'test-qnx', [], '', False, 'success'),
    ('push', True, True, 'test-qnx', [], 'workflow-approval', False, 'success'),
    ('push', False, False, 'test-qnx', [], '', False, 'success'),
    ('workflow_dispatch', True, True, 'test-qnx', [], 'workflow-approval', False, 'success'),
    ('workflow_dispatch', False, False, 'test-qnx', [], '', False, 'success'),
])
def test_event_label_approval_and_validation_paths(tmp_path, event, fork, qnx, label, labels,
                                                   environment, gated, outcome):
    """Optional builds remain skipped; invalid calls fail before checkout; approved calls pin the event SHA."""
    context = dict(event=event, fork=fork, qnx=qnx, label=label, labels=labels, environment=environment)
    can_start = evaluate(JOBS['bazel']['if'], **context)
    if outcome == 'skipped':
        assert not can_start
        return
    assert can_start
    selected = evaluate(JOBS['bazel']['environment']['name'], **context)
    assert selected == (environment if gated else '')
    assert bool(evaluate(JOBS['bazel']['environment']['url'], **context)) == gated
    head = 'contributor/module' if fork else DEFAULTS['REPOSITORY']
    result = run_step('Validate request', tmp_path, BUILD_TARGETS='//...', EVENT_NAME=event,
                      PR_HEAD_REPOSITORY=head, APPROVAL_ENVIRONMENT=selected,
                      SETUP_QNX_SDP=str(qnx).lower(), QNX_CREDENTIALS_PRESENT='true')
    if outcome == 'failure':
        assert result.returncode != 0
        assert not (tmp_path / 'output').exists()
        if not qnx:
            assert 'pull_request_target requires setup-qnx-sdp.' in result.stderr
        else:
            assert 'Fork execution requires an approval environment.' in result.stderr
        return
    assert result.returncode == 0, result.stderr
    outputs = dict(line.split('=', 1) for line in (tmp_path / 'output').read_text().splitlines())
    target = event == 'pull_request_target'
    assert outputs['checkout-sha'] == DEFAULTS['PR_HEAD_SHA' if target else 'EVENT_SHA']
    assert outputs['checkout-repository'] == (head if target else DEFAULTS['REPOSITORY'])


@pytest.mark.parametrize('event, qnx, runs', [
    ('pull_request', True, False),
    ('pull_request', False, True),
    ('pull_request_target', True, True),
    # The queue tests Dependabot PRs whose QNX build was skipped before.
    ('merge_group', True, True),
])
def test_dependabot_prs_skip_only_builds_without_credentials(event, qnx, runs):
    """Dependabot branches are internal, but receive no Actions secrets on pull_request."""
    context = dict(event=event, fork=False, qnx=qnx, author='dependabot[bot]')
    # A maintainer who pushes to the branch does not change who opened the PR.
    for actor in ('dependabot[bot]', 'maintainer'):
        assert bool(evaluate(JOBS['bazel']['if'], actor=actor, **context)) == runs


@pytest.mark.parametrize('event, saves', [
    ('pull_request_target', False), ('pull_request', True), ('merge_group', True), ('push', True),
])
def test_unmerged_code_on_the_target_event_does_not_save_shared_caches(event, saves):
    """Target runs count as default-branch runs, whose caches all later runs restore."""
    cache = next(step for step in STEPS if step.get('name') == 'Setup Bazel with shared caching')
    for key in ('disk-cache-save', 'bazelisk-cache-save'):
        assert evaluate(cache['with'][key], event=event) == saves
    # The remaining caches are never saved with QNX, which the target event requires.
    assert evaluate(cache['with']['repository-cache-save'], event=event) == 'false'
    assert evaluate(cache['with']['external-cache-save'], event=event) is False


@pytest.mark.parametrize('revision', ['', 'main', 'refs/pull/42/head', 'abc123'])
def test_privileged_checkout_rejects_mutable_or_missing_revision(tmp_path, revision):
    result = run_step('Validate request', tmp_path, BUILD_TARGETS='//...',
                      EVENT_NAME='pull_request_target', PR_HEAD_SHA=revision,
                      SETUP_QNX_SDP='true', QNX_CREDENTIALS_PRESENT='true')
    assert result.returncode != 0
    assert 'immutable event commit SHA' in result.stderr
    assert not (tmp_path / 'output').exists()


def test_single_job_reviews_and_checks_out_the_validated_revision():
    """Approval links the event's head commit; branch movement cannot change the checkout."""
    assert set(JOBS) == {'bazel'}
    assert 'needs' not in JOBS['bazel']
    environment = JOBS['bazel']['environment']
    assert 'github.event.pull_request.head.sha' in environment['url']
    # Validation must see the environment GitHub actually selected, so a fork
    # target run without approval fails closed instead of trusting the input.
    validate = next(step for step in STEPS if step.get('name') == 'Validate request')
    normalize = lambda text: ' '.join(text.split())
    assert normalize(validate['env']['APPROVAL_ENVIRONMENT']) == normalize(environment['name'])
    selection = normalize(environment['name']).removesuffix("inputs.environment-name || '' }}")
    assert normalize(environment['url']).startswith(selection)
    checkout = next(step for step in STEPS if step.get('name') == 'Checkout repository')
    assert checkout['with']['ref'] == '${{ steps.validate.outputs.checkout-sha }}'
    assert checkout['with']['repository'] == '${{ steps.validate.outputs.checkout-repository }}'
    assert checkout['with']['persist-credentials'] is False


@pytest.mark.parametrize('event', PR_EVENTS)
def test_missing_pr_repository_fails_before_checkout(tmp_path, event):
    """A deleted head repository must produce a validation error instead of a checkout."""
    # The label filter must not hide invalid PR metadata.
    context = dict(event=event, head_repository='', label='test-qnx', labels=[])
    assert evaluate(JOBS['bazel']['if'], **context)
    # Approval would be unusable, so the job starts directly and fails validation.
    assert evaluate(JOBS['bazel']['environment']['name'], **context) == ''
    result = run_step('Validate request', tmp_path, EVENT_NAME=event, BUILD_TARGETS='//...',
                      PR_HEAD_REPOSITORY='', SETUP_QNX_SDP='true', QNX_CREDENTIALS_PRESENT='true')
    assert result.returncode != 0
    assert ('Cannot run PR checks: the event does not identify '
            'the repository containing the PR branch.') in result.stderr
    assert not (tmp_path / 'output').exists()


@pytest.mark.parametrize('credentials', ['false', 'true'])
def test_qnx_fork_pull_request_is_rejected_even_with_credentials(tmp_path, credentials):
    """Secret availability must never allow an ordinary fork PR to bypass approval."""
    result = run_step('Validate request', tmp_path, BUILD_TARGETS='//...',
                      SETUP_QNX_SDP='true', QNX_CREDENTIALS_PRESENT=credentials)
    assert result.returncode != 0
    assert 'QNX fork PRs require pull_request_target with environment approval' in result.stderr
    assert 'setup-qnx-sdp requires qnx-license' not in result.stderr
    assert not (tmp_path / 'output').exists()
