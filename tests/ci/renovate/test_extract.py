# Copyright (c) 2026 Contributors to the Eclipse Foundation
# SPDX-License-Identifier: Apache-2.0
"""Check which uses: lines the central Renovate config extracts as component releases.

The test runs the real Renovate Docker image with .github/renovate.json5 against
the fixture files in fixtures/. Renovate only extracts dependencies:
it looks up no versions, runs without network access and changes no files. This
covers the custom manager of the config: file patterns, matchStrings and the
templates for names, datasource, dependency type and versioning. The extracted
versioning is then evaluated with Renovate's own versioning code in the same
image (versioning.mjs). It does not cover packageRules, version
lookup, grouping or PR titles.

Each fixture case consists of a description, an expectation and the line under
test:

    # Step-level action in a subdirectory of the repository.
    # EXPECT: eclipse-score/cicd-actions/setup-bazel-cache setup-bazel-cache/v0.1.0
    - uses: eclipse-score/cicd-actions/setup-bazel-cache@<sha> # setup-bazel-cache/v0.1.0

"EXPECT: none" means that Renovate must not extract anything from the line.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

import pytest
import yaml


# Every test in this module checks the Renovate config. Workflows that test
# something else deselect them with -m "not renovate".
pytestmark = pytest.mark.renovate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CONFIG = ROOT / '.github/renovate.json5'
WORKFLOW = ROOT / '.github/workflows/_local_daily.yml'
FIXTURES = HERE / 'fixtures'
VERSIONING_SCRIPT = HERE / 'versioning.mjs'

# A uses: key in a fixture, including the commented-out case.
USES = re.compile(r'^\s*(?:#\s*)?(?:-\s+)?uses:')
# "# EXPECT: none" or "# EXPECT: <depName> <currentValue>".
EXPECT = re.compile(r'^\s*# EXPECT: (?:none|(?P<depName>\S+) (?P<currentValue>\S+))$')
DESCRIPTION = re.compile(r'^\s*# (?P<text>.+)$')
SHA = re.compile(r'@(?P<sha>[0-9a-f]{40})\b')
NUMBERS = re.compile(r'(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$')

# Tags Renovate may find in a component's repository, compared against
# CURRENT_TAG: (tag, is a release, is an update candidate for CURRENT_TAG).
CURRENT_TAG = 'setup-bazel-cache/v0.1.0'
TAG_CASES = [
    ('setup-bazel-cache/v0.2.0', True, True),
    ('setup-bazel-cache/1.0.0', True, True),  # without "v"
    ('prune-cache/v9.0.0', True, False),  # another component
    ('setup-qnx-sdp/v1.0.0', True, False),  # another component with the same prefix
    ('setup-bazel-cache/v0.2.0-rc.1', False, False),  # prerelease
    ('setup-bazel-cache/v0.2', False, False),  # short version
    ('setup-bazel-cache/v0.2.0.1', False, False),  # four numbers
    ('group/setup-bazel-cache/v0.2.0', False, False),  # nested component prefix
    ('v0.2.0', False, False),  # ordinary tag without a component
]


@dataclass(frozen=True)
class Case:
    """One annotated uses: line in a fixture file."""

    file: str  # path relative to the fixture root, as Renovate reports it
    description: str
    line: str
    expected: tuple[str, str] | None  # (depName, currentValue), or None for "EXPECT: none"

    @property
    def id(self):
        return f'{self.file}: {self.description}'


def read_cases():
    """Collect every case from the fixture files, together with format problems.

    A case is a uses: line, the EXPECT comment directly above it and the
    description comment above that. Every uses: line needs a case, so that a
    misspelled EXPECT cannot silently drop one, and every EXPECT needs a uses:
    line, so that a deleted line cannot either. Every fixture file needs at
    least one case, so that a file cannot silently stop covering a file
    pattern. Problems are reported by
    test_fixture_format instead of failing at import, which would also break
    runs that deselect the Docker tests.
    """
    cases, problems = [], []
    for path in sorted(path for path in FIXTURES.rglob('*') if path.is_file()):
        file = path.relative_to(FIXTURES).as_posix()
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except UnicodeDecodeError:
            problems.append(f'{file}: is not a UTF-8 text file')
            continue
        if not any(USES.match(line) for line in lines):
            problems.append(f'{file}: contains no case')
        for number, line in enumerate(lines):
            following = lines[number + 1] if number + 1 < len(lines) else ''
            if EXPECT.match(line) and not USES.match(following):
                problems.append(f'{file}:{number + 1}: EXPECT needs the uses: line directly below it')
            if not USES.match(line):
                continue
            expect = EXPECT.match(lines[number - 1]) if number >= 1 else None
            above = lines[number - 2] if number >= 2 else ''
            # The description is free text, not another EXPECT or uses: line.
            description = None if EXPECT.match(above) or USES.match(above) else DESCRIPTION.match(above)
            if not (expect and description):
                problems.append(f'{file}:{number + 1}: needs a description comment and '
                                '"# EXPECT: none" or "# EXPECT: <depName> <currentValue>" above it')
                continue
            expected = (expect['depName'], expect['currentValue']) if expect['depName'] else None
            cases.append(Case(file, description['text'], line, expected))
    return cases, problems


CASES, FORMAT_PROBLEMS = read_cases()


# ---------------------------------------------------------------------------
# Running Renovate
# ---------------------------------------------------------------------------

def renovate_image():
    """Return the Renovate image that production runs.

    _local_daily.yml runs renovatebot/github-action, pinned by SHA, which
    starts <renovate-image>:<renovate-version>. Inputs the workflow does not
    set fall back to the defaults in the action's action.yml at that SHA. The
    default version is a floating major tag such as 44: releases within it
    reach production and this test without a PR, but a Dependabot update of
    the action that raises the major runs this test with the new major first.
    """
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))
    step = next(step for step in workflow['jobs']['renovate']['steps']
                if step.get('uses', '').startswith('renovatebot/github-action@'))
    sha = step['uses'].split('@')[1]
    url = f'https://raw.githubusercontent.com/renovatebot/github-action/{sha}/action.yml'
    with urllib.request.urlopen(url, timeout=60) as response:
        action = yaml.safe_load(response.read())
    inputs = {name: spec.get('default') for name, spec in action['inputs'].items()}
    inputs.update(step.get('with', {}))
    return f"{inputs['renovate-image']}:{inputs['renovate-version']}"


def skip_or_fail(reason):
    """Skip locally, but fail in CI, so that a missing tool cannot hide a regression."""
    if os.environ.get('CI'):
        pytest.fail(f'{reason}; the Renovate config tests need it in CI')
    pytest.skip(reason)


def docker_available():
    """Return whether a Docker daemon answers; an installed CLI alone is not enough."""
    if shutil.which('docker') is None:
        return False
    try:
        return subprocess.run(['docker', 'info'], capture_output=True, timeout=60).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def pull(name):
    """Pull an image; return None on success, otherwise the error."""
    try:
        result = subprocess.run(['docker', 'pull', '--quiet', name], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return 'pull timed out'
    if result.returncode == 0:
        return None
    return result.stderr or result.stdout or f'exit code {result.returncode}'


def present(name):
    """Return whether the image already exists locally."""
    return subprocess.run(['docker', 'image', 'inspect', name], capture_output=True, timeout=60).returncode == 0


def run_renovate(*arguments):
    """Run the Renovate image without network access; return its stdout.

    The image fixture has already pulled the image, so docker run never pulls.
    """
    result = subprocess.run(
        ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none', *arguments],
        capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def json_lines(output):
    """Parse every line of output that holds a JSON object; skip anything else."""
    records = []
    for line in output.splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


@pytest.fixture(scope='module')
def image():
    """Return the Renovate image that production runs, pulled once per test module.

    Without Docker or without access to the action's action.yml, the tests
    are skipped locally but fail in CI.
    """
    if not docker_available():
        skip_or_fail('Docker is not available')
    try:
        name = renovate_image()
    except OSError as error:
        skip_or_fail(f'cannot read the default Renovate version of renovatebot/github-action: {error}')

    error = pull(name)
    # Locally, for example offline, fall back to an image already present. Not
    # in CI: it may be an older release under the same tag than production pulls.
    if error and (os.environ.get('CI') or not present(name)):
        pytest.fail(f'cannot pull {name}:\n{error}')
    return name


@pytest.fixture(scope='module')
def dependencies(image):
    """Return all dependencies extracted from the fixtures as (file, dependency) pairs.

    platform=local makes Renovate treat the working directory as the repository.
    Both the fixtures and the config are mounted read-only.
    """
    output = run_renovate(
        '--volume', f'{FIXTURES}:/repository:ro', '--workdir', '/repository',
        '--volume', f'{CONFIG}:/config/renovate.json5:ro',
        '--env', 'RENOVATE_CONFIG_FILE=/config/renovate.json5',
        '--env', 'RENOVATE_PLATFORM=local',
        '--env', 'RENOVATE_DRY_RUN=extract',
        # The config lists the consumer repositories, which platform=local rejects.
        '--env', 'RENOVATE_REPOSITORIES=[]',
        '--env', 'LOG_FORMAT=json',
        '--env', 'LOG_LEVEL=info',
        image)
    for record in json_lines(output):
        if record.get('msg') == 'Extracted dependencies':
            return [(packageFile['packageFile'], dependency)
                    for packageFiles in record['packageFiles'].values()
                    for packageFile in packageFiles
                    for dependency in packageFile['deps']]
    pytest.fail('Renovate logged no extracted dependencies:\n' + output)


@pytest.fixture(scope='module')
def versioning(image, dependencies):
    """Evaluate tags with the extracted versioning, using Renovate's own code.

    Returns a function (tag, current) -> {isVersion, isCompatible, major, minor,
    patch}. All extracted dependencies must share one versioning.
    """
    versionings = {dependency['versioning'] for _, dependency in dependencies}
    assert len(versionings) == 1, versionings

    # Every fixture version against itself, and every TAG_CASES tag against CURRENT_TAG.
    checks = [(dependency['currentValue'], dependency['currentValue']) for _, dependency in dependencies]
    checks += [(tag, CURRENT_TAG) for tag, _, _ in TAG_CASES]
    request = {'versioning': versionings.pop(),
               'checks': [{'tag': tag, 'current': current} for tag, current in checks]}
    output = run_renovate(
        '--volume', f'{VERSIONING_SCRIPT}:/test/versioning.mjs:ro',
        '--entrypoint', 'node',
        image, '/test/versioning.mjs', json.dumps(request))
    results = dict(zip(checks, json.loads(output.splitlines()[-1])))
    return lambda tag, current: results[(tag, current)]


def extracted_from(dependencies, case):
    """Return the dependencies Renovate extracted from the line of a case.

    replaceString is the text matched by matchStrings. The regex starts at the
    beginning of a line, so the matched text is a prefix of the fixture line.
    """
    return [dependency for file, dependency in dependencies
            if file == case.file and case.line.startswith(dependency['replaceString'])]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_fixture_format():
    """Every fixture file has cases, every uses: line is a complete case, and some must be extracted."""
    assert FORMAT_PROBLEMS == []
    assert any(case.expected for case in CASES), f'no positive cases found in {FIXTURES}'


@pytest.mark.parametrize('case', CASES, ids=[case.id for case in CASES])
def test_case(dependencies, request, case):
    """Renovate extracts exactly what the EXPECT comment of the case says."""
    extracted = extracted_from(dependencies, case)

    if case.expected is None:
        assert extracted == []
        return

    assert len(extracted) == 1
    dependency = extracted[0]
    depName, currentValue = case.expected
    assert (dependency['depName'], dependency['currentValue']) == (depName, currentValue)
    # Tags are looked up in owner/repository, without the action path.
    assert dependency['packageName'] == '/'.join(depName.split('/')[:2])
    assert dependency['currentDigest'] == SHA.search(case.line)['sha']
    assert dependency['datasource'] == 'github-tags'
    assert dependency['depType'] == 'component-release'
    # Renovate must read the current tag as a version with all three numbers.
    # Requested only here, so that negative cases do not depend on it.
    versioning = request.getfixturevalue('versioning')
    version = versioning(currentValue, currentValue)
    assert version['isVersion'], f'{currentValue} is no version for {dependency["versioning"]}'
    numbers = [int(number) for number in NUMBERS.search(currentValue).groups()]
    assert [version['major'], version['minor'], version['patch']] == numbers


@pytest.mark.parametrize(('tag', 'release', 'candidate'), TAG_CASES, ids=[tag for tag, _, _ in TAG_CASES])
def test_tag(versioning, tag, release, candidate):
    """Renovate treats only component releases as versions, and only the same component as update."""
    result = versioning(tag, CURRENT_TAG)
    assert result['isVersion'] == release
    assert (result['isVersion'] and result['isCompatible']) == candidate


def test_every_dependency_has_a_case(dependencies):
    """No line without an EXPECT comment produces a dependency."""
    unexpected = [(file, dependency['replaceString']) for file, dependency in dependencies
                  if not any(extracted_from([(file, dependency)], case) for case in CASES)]
    assert unexpected == []
