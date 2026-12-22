"""The release workflows publish alphas from ``dev`` and never a stable release by accident.

These tests read the workflow files only. They need no espeak-ng oracle:
``pytest --noconftest test/test_release_workflow.py``.
"""
import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="TigreGotico/espyak#26")
def test_release_workflow_has_no_unguarded_matrix_notification():
    workflow = (WORKFLOWS / "release_workflow.yml").read_text(encoding="utf-8")
    assert "fadenb/matrix-chat-message" not in workflow


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="TigreGotico/espyak#27")
def test_release_workflow_does_not_propose_a_stable_release():
    workflow = (WORKFLOWS / "release_workflow.yml").read_text(encoding="utf-8")
    assert not re.search(r"^  propose_release:$", workflow, re.MULTILINE)
    # The shared workflow proposes a stable release unless the caller says no.
    assert "OpenVoiceOS/gh-automations" not in workflow or "propose_release: false" in workflow


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="TigreGotico/espyak#28")
def test_stable_workflow_does_not_build_from_dev():
    workflow = (WORKFLOWS / "publish_stable.yml").read_text(encoding="utf-8")
    assert not re.search(r"^\s+ref: dev$", workflow, re.MULTILINE)
