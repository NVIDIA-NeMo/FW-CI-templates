# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the reviewed freeze's reusable workflow credential and notification boundaries."""

from pathlib import Path

import pytest
import yaml

from test_release_identity import expression


WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
ENTRY = yaml.load((WORKFLOWS / "_code_freeze.yml").read_bytes(), Loader=yaml.BaseLoader)
REVIEWED = yaml.load(
    (WORKFLOWS / "_reviewed_code_freeze.yml").read_bytes(), Loader=yaml.BaseLoader
)
RESOLVER = yaml.load(
    (WORKFLOWS.parent / "actions/resolve-freeze-commit/action.yml").read_bytes(),
    Loader=yaml.BaseLoader,
)


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("release_environment", ["", "release"])
def test_freeze_signer_forwarding(dry_run, release_environment):
    """Forward the selected live identity by name at the nested reusable boundary."""
    nested = ENTRY["jobs"]["reviewed"]
    names = {"BOT_KEY", "RELEASE_APP_PRIVATE_KEY"}
    assert names <= ENTRY["on"]["workflow_call"]["secrets"].keys()
    assert (
        set(nested["secrets"])
        == names
        == REVIEWED["on"]["workflow_call"]["secrets"].keys()
    )
    context = {
        "inputs.release-environment": release_environment,
        "inputs.dry-run": dry_run,
        "secrets.BOT_KEY": "legacy",
        "secrets.RELEASE_APP_PRIVATE_KEY": "release",
    }
    forwarded = {
        name: expression(value, context) for name, value in nested["secrets"].items()
    }
    assert forwarded == {
        "BOT_KEY": "legacy" if not dry_run and not release_environment else "",
        "RELEASE_APP_PRIVATE_KEY": "release"
        if not dry_run and release_environment
        else "",
    }
    prepare = REVIEWED["jobs"]["prepare"]
    assert "environment" not in prepare
    assert "secrets" not in str(prepare) and "app-token" not in str(prepare)
    assert REVIEWED["permissions"] == {"contents": "read"}
    for name in ("create-release-branch", "bump-next-version"):
        job = REVIEWED["jobs"][name]
        protected = name == "create-release-branch"
        if protected:
            assert expression(job["if"], context) == (not dry_run)
        assert expression(
            job["environment"]["name"], {**context, "inputs.environment": "release"}
        ) == ("public" if dry_run and not protected else "release")
        for step in job["steps"]:
            if "create-github-app-token" not in step.get("uses", ""):
                continue
            assert (
                step["with"]["private-key"]
                == "${{ secrets[inputs.use-release-app && 'RELEASE_APP_PRIVATE_KEY' || 'BOT_KEY'] }}"
            )
            if not protected:
                assert expression(step["if"], context) == (not dry_run)


def test_live_authority_and_notification_jobs():
    """Authorize each separately rerunnable live effect and confine Slack to its notifier."""
    jobs = REVIEWED["jobs"]
    for name in ("create-release-branch", "bump-next-version"):
        first = jobs[name]["steps"][0]
        assert first["with"] == {"operation": "actors", "token": "${{ github.token }}"}
    notify = ENTRY["jobs"]["notify"]
    guard, sender = notify["steps"]
    assert guard["with"]["operation"] == "actors"
    assert guard["if"] == "inputs.reviewed-freeze && !inputs.dry-run"
    assert sender["uses"] == "$/.github/actions/send-slack-alert"
    assert "This is a dry-run" in sender["with"]["message"]
    assert sender["with"]["webhook"] == "${{ env.SLACK_WEBHOOK }}"
    assert "SLACK" not in str(REVIEWED)
    assert "needs.reviewed.result == 'success'" in notify["if"]
    assert (
        "jobs.reviewed.outputs.release-branch"
        in ENTRY["on"]["workflow_call"]["outputs"]["release-branch"]["value"]
    )


def test_reviewed_freeze_preserves_the_configured_source_and_dedicated_dispatch():
    """Use the same branch/dispatch policy in both entry points before checking out the cutoff."""
    caller = ENTRY["jobs"]["reviewed"]["with"]
    assert caller["freeze-source-branch"] == "${{ inputs.freeze-source-branch }}"
    assert caller["use-release-app"] == "${{ inputs.release-environment != '' }}"
    steps = REVIEWED["jobs"]["prepare"]["steps"]
    resolve = next(step for step in steps if step.get("id") == "resolve")
    checkout = next(step for step in steps if step["name"] == "Read cutoff")
    assert steps.index(resolve) < steps.index(checkout)
    assert resolve["uses"] == "$/.github/actions/resolve-freeze-commit"
    assert resolve["with"] == {
        "freeze-source-branch": "${{ inputs.freeze-source-branch }}",
        "freeze-commit": "${{ inputs.freeze-commit }}",
        "protected-dispatch": "${{ inputs.use-release-app }}",
    }
    guard, resolver = RESOLVER["runs"]["steps"]
    assert resolver["id"] == "resolve"
    assert RESOLVER["outputs"]["sha"]["value"] == "${{ steps.resolve.outputs.sha }}"
    assert "exit 1" in guard["run"]
    for source_branch in ("", "main", "release/trunk"):
        context = {
            "inputs.freeze-source-branch": source_branch,
            "inputs.freeze-commit": "mutable-name",
            "steps.resolve.outputs.sha": "a" * 40,
        }
        assert expression(checkout["with"]["ref"], context) == (
            "a" * 40 if source_branch else "mutable-name"
        )
        assert expression(resolver["if"], context) == bool(source_branch)
        for protected in ("false", "true"):
            for event in ("workflow_dispatch", "push"):
                assert expression(
                    guard["if"],
                    {
                        **context,
                        "inputs.protected-dispatch": protected,
                        "github.event_name": event,
                    },
                ) == (
                    protected == "true"
                    and (not source_branch or event != "workflow_dispatch")
                )


def test_reviewed_authentication_and_release_write_policy():
    """Reject PAT mode and retain the dedicated App's create-or-confirm contract."""
    caller = ENTRY["jobs"]["reviewed"]["with"]
    context = {
        "inputs.packaging": "setuptools",
        "inputs.release-branch-prefix": "",
        "inputs.next-pre-release": "",
        "inputs.next-dev": "",
    }
    for use_pat in (True, False):
        assert expression(
            caller["supported-configuration"], {**context, "inputs.use-pat": use_pat}
        ) == (not use_pat)
    steps = REVIEWED["jobs"]["prepare"]["steps"]
    assert "!inputs.supported-configuration" in steps[0]["if"]
    assert "exit 1" in steps[0]["run"]
    writer = REVIEWED["jobs"]["create-release-branch"]["steps"][-1]["with"]
    assert writer["operation"] == "publish"
    for dedicated in (True, False):
        assert expression(
            writer["allow-refreeze"], {"inputs.use-release-app": dedicated}
        ) == (not dedicated)
