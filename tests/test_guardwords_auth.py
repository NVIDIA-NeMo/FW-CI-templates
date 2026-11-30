# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Verify catalog credential selection in the reusable Guardwords workflow."""

import hashlib
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = (
    Path(__file__).resolve().parents[1] / ".github/workflows/_guardwords_check.yml"
)
DOCUMENT = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
STEPS = DOCUMENT["jobs"]["guardwords-check"]["steps"]


@pytest.mark.parametrize(
    ("deploy_key", "app_id", "app_key", "method"),
    [
        (False, False, False, None),
        (False, False, True, None),
        (False, True, False, None),
        (False, True, True, "app"),
        (True, False, False, "ssh"),
        (True, False, True, "ssh"),
        (True, True, False, "ssh"),
        (True, True, True, "ssh"),
    ],
)
def test_select_guardwords_credential(tmp_path, deploy_key, app_id, app_key, method):
    """Run the workflow selector with each combination of credential inputs."""
    select = STEPS[0]
    assert select["id"] == "auth"
    assert select["env"] == {
        "HAS_DEPLOY_KEY": "${{ secrets.GUARDWORDS_DEPLOY_KEY != '' }}",
        "HAS_APP": "${{ inputs.bot-app-id != '' && secrets.BOT_KEY != '' }}",
    }
    output = tmp_path / "output"
    output.touch()
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", select["run"]],
        env={
            "HAS_DEPLOY_KEY": str(deploy_key).lower(),
            "HAS_APP": str(app_id and app_key).lower(),
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == (1 if method is None else 0)
    assert output.read_text() == (f"method={method}\n" if method else "")


def test_guardwords_checkout_credentials():
    """Check the public inputs and bind each raw key only to its consuming action."""
    contract = DOCUMENT["on"]["workflow_call"]
    assert contract["inputs"]["bot-app-id"]["required"] == "false"
    for name in ("BOT_KEY", "GUARDWORDS_DEPLOY_KEY"):
        assert contract["secrets"][name]["required"] == "false"

    mint = next(step for step in STEPS if step.get("id") == "guardwords-token")
    assert mint["if"] == "steps.auth.outputs.method == 'app'"
    assert mint["with"] == {
        "app-id": "${{ inputs.bot-app-id }}",
        "private-key": "${{ secrets.BOT_KEY }}",
        "owner": "NVIDIA-NeMo",
        "repositories": "Guardwords",
        "permission-contents": "read",
    }
    checkouts = [
        step["with"]
        for step in STEPS
        if step.get("uses", "").startswith("actions/checkout@")
    ]
    catalog = next(
        options
        for options in checkouts
        if options.get("repository") == "NVIDIA-NeMo/Guardwords"
    )
    assert catalog["ref"] == "main"
    assert catalog["ssh-key"] == "${{ secrets.GUARDWORDS_DEPLOY_KEY }}"
    assert (
        catalog["token"]
        == "${{ steps.auth.outputs.method == 'ssh' && github.token || steps.guardwords-token.outputs.token }}"
    )
    assert {options["path"] for options in checkouts} == {
        "pr-data",
        "guardwords-checker",
        ".guardwords",
    }
    assert STEPS[-1]["working-directory"] == "pr-data"
    assert '"$GITHUB_WORKSPACE/guardwords-checker/' in STEPS[-1]["run"]
    assert all(options["persist-credentials"] == "false" for options in checkouts)
    assert all(
        "ssh-key" not in options and "token" not in options
        for options in checkouts
        if options is not catalog
    )


@pytest.mark.parametrize(
    ("number", "digest", "scans"),
    [
        (0, "", True),
        (0, "empty", False),
        (7, "", True),
        (7, "correct", True),
        (7, "different", False),
    ],
)
def test_scanner_reads_only_the_expected_description(tmp_path, number, digest, scans):
    """The actual workflow step hashes the same temporary file that the scanner consumes."""
    step = STEPS[-1]
    assert (
        step["env"]["EXPECTED_DESCRIPTION_SHA256"] == "${{ inputs.description-sha256 }}"
    )
    body = "Reviewed café\n"
    hashes = {
        name: hashlib.sha256(data.encode()).hexdigest()
        for name, data in {
            "empty": "",
            "correct": body,
            "different": "previous",
        }.items()
    }
    runner = tmp_path / "python3"
    runner.write_text(
        "#!/bin/sh\n"
        'for input do last="$input"; done\n'
        'case "$2" in\n'
        '  */fetch_pr_description.py) printf "%s" "$BODY" > "$last" ;;\n'
        '  */check_guardwords.py) cp "$last" "$SCANNED" ;;\n'
        "  *) exit 1 ;;\nesac\n"
    )
    runner.chmod(0o755)
    scanned = tmp_path / "scanned"
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]],
        env={
            "PATH": f"{tmp_path}:{os.defpath}",
            "GITHUB_WORKSPACE": str(tmp_path),
            "BODY": body,
            "SCANNED": str(scanned),
            "PR_NUMBER": str(number),
            "PR_REPOSITORY": "test/repo",
            "HEAD_SHA": "a" * 40,
            "BASE_SHA": "b" * 40,
            "GUARDWORDS_FILE": "catalog",
            "EXPECTED_DESCRIPTION_SHA256": hashes.get(digest, ""),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == scans and scanned.exists() == scans
    if scans:
        assert scanned.read_text() == (body if number else "")
