# Renovate extraction fixture: Markdown file in the workflow directory.
#
# Read by tests/ci/renovate/test_extract.py; never rendered. Covers the file
# pattern: only .yml and .yaml files are workflows, so documentation next to
# them is not scanned. The lines use YAML comment syntax like the other
# fixtures, so that the test reads the case the same way.

# Valid pin in documentation next to the workflows.
# EXPECT: none
- uses: eclipse-score/cicd-actions/documented@0123456789abcdef0123456789abcdef01234567 # documented/v1.0.0
