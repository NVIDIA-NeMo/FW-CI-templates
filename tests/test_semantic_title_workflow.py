# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the configured and default title limits with the reusable workflow's shell."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[1] / ".github/workflows/_semantic_pull_request.yml"
)
CONFIG = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
RULE, LENGTH = CONFIG["jobs"]["semantic-pull-request"]["steps"]


@pytest.mark.parametrize("limit", [80, 160])
@pytest.mark.parametrize("length", [79, 80, 81, 160, 161])
def test_title_length_boundary(tmp_path, limit, length):
    """Execute the existing GitHub response parser and boundary check without a network request."""
    option = CONFIG["on"]["workflow_call"]["inputs"]["max-title-length"]
    assert option["type"] == "number"
    assert option["default"] == "160"
    assert LENGTH["env"]["MAX_TITLE_LENGTH"] == "${{ inputs.max-title-length }}"
    curl = tmp_path / "curl"
    curl.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_PR"\n')
    curl.chmod(0o755)
    prefix = "fix: "
    title = prefix + "é" * (length - len(prefix))
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "TEST_PR": json.dumps({"title": title}, ensure_ascii=False),
        "MAX_TITLE_LENGTH": str(limit),
        "PR_NUMBER": "23",
        "REPOSITORY": "owner/repo",
        "GITHUB_TOKEN": "fixture",
    }
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", LENGTH["run"]], env=env, check=False
    )
    assert (result.returncode == 0) == (length <= limit)


def test_semantic_types_and_action():
    """Keep the same semantic-title action and conventional types for both title limits."""
    assert (
        RULE["uses"]
        == "amannn/action-semantic-pull-request@e32d7e603df1aa1ba07e981f2a23455dee596825"
    )
    assert RULE["with"]["types"].split() == [
        "feat",
        "fix",
        "docs",
        "style",
        "refactor",
        "perf",
        "test",
        "build",
        "ci",
        "chore",
        "revert",
        "cp",
    ]
