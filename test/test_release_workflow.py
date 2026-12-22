"""The release workflows publish alphas from ``dev`` and never a stable release by accident.

These tests read the workflow files only. They need no espeak-ng oracle:
``pytest --noconftest test/test_release_workflow.py``.
"""
import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"


def test_release_workflow_has_no_unguarded_matrix_notification():
    workflow = (WORKFLOWS / "release_workflow.yml").read_text(encoding="utf-8")
    assert "fadenb/matrix-chat-message" not in workflow


def test_release_workflow_does_not_propose_a_stable_release():
    workflow = (WORKFLOWS / "release_workflow.yml").read_text(encoding="utf-8")
    assert not re.search(r"^  propose_release:$", workflow, re.MULTILINE)
    # The shared workflow proposes a stable release unless the caller says no.
    assert "OpenVoiceOS/gh-automations" not in workflow or "propose_release: false" in workflow


def test_stable_workflow_does_not_build_from_dev():
    workflow = (WORKFLOWS / "publish_stable.yml").read_text(encoding="utf-8")
    assert not re.search(r"^\s+ref: dev$", workflow, re.MULTILINE)


def test_stable_workflow_runs_only_on_master():
    # The shared workflow releases the default branch when master does not exist.
    workflow = (WORKFLOWS / "publish_stable.yml").read_text(encoding="utf-8")
    assert re.search(r"^    if: github\.ref == 'refs/heads/master'$", workflow, re.MULTILINE)


@pytest.mark.parametrize("name", ["release_workflow.yml", "publish_stable.yml"])
def test_package_is_uploaded_once_with_a_named_token(name):
    workflow = (WORKFLOWS / name).read_text(encoding="utf-8")
    # The shared workflow uploads the package, so no local job does.
    assert "publish_pypi: true" in workflow
    assert "gh-action-pypi-publish" not in workflow
    # Inherited secrets do not cross organizations.
    assert "PYPI_TOKEN: ${{ secrets.PYPI_TOKEN }}" in workflow
    assert not re.search(r"^\s+secrets: inherit$", workflow, re.MULTILINE)
