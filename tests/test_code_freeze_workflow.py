# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Check the code freeze workflow's request job, outputs and unchanged announcement."""

import json
import re
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

from release_writer_stub import load_client
from test_release_identity import expression


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "github_repo_template"
WORKFLOW_PATH = ROOT / ".github/workflows/_code_freeze.yml"
ACTION_PATH = ROOT / ".github/actions/release-writer"
WORKFLOW = yaml.load(WORKFLOW_PATH.read_text(), Loader=yaml.BaseLoader)
ACTION = yaml.load((ACTION_PATH / "action.yml").read_text(), Loader=yaml.BaseLoader)
CONTRACT = WORKFLOW["on"]["workflow_call"]
REQUEST = WORKFLOW["jobs"]["request-freeze"]
NOTIFY = WORKFLOW["jobs"]["notify"]
OUTPUTS = {
    "release-branch",
    "cutoff",
    "version",
    "pull-request-number",
    "pull-request-url",
    "pull-request-operation",
}
SLACK_MESSAGE = (
    "${{ inputs.dry-run == true && 'This is a dry-run, nothing actually happened: ' "
    "|| '' }}We have frozen release branch `${{ env.RELEASE_BRANCH }}` of "
    "`${{ inputs.library-name }}` 🚀✨🎉\n"
    "PSA: To backport a PR into `${{ env.RELEASE_BRANCH }}`, comment "
    "`/cherrypick to=${{ env.RELEASE_BRANCH }}` on it, before or after it merges. "
    "Autobot opens the backport PR once the source PR is merged and reports progress "
    "in the `Autobot cherrypick (${{ env.RELEASE_BRANCH }})` check. If it fails, the "
    "check says why, and our team ${{ env.SLACK_WEBHOOK_ADMIN }} can help.\n"
)


def evaluate(value, context):
    """Evaluate a workflow expression whose literals include ``true``."""
    return expression(value.replace("== true", "== True"), context)


def test_callers_keep_every_input_that_still_means_something():
    """Keep today's inputs and defaults, without the retired credential switches."""
    inputs = CONTRACT["inputs"]
    assert set(inputs) == {
        "library-name",
        "has-src-dir",
        "python-package",
        "release-type",
        "freeze-commit",
        "freeze-source-branch",
        "dry-run",
        "release-environment",
        "packaging",
        "release-branch-prefix",
        "next-pre-release",
        "next-dev",
    }
    defaults = {name: spec.get("default") for name, spec in inputs.items()}
    assert defaults == {
        "library-name": None,
        "has-src-dir": "false",
        "python-package": None,
        "release-type": None,
        "freeze-commit": None,
        "freeze-source-branch": "",
        "dry-run": "true",
        "release-environment": "",
        "packaging": "setuptools",
        "release-branch-prefix": "",
        "next-pre-release": "rc0",
        "next-dev": "dev0",
    }
    secrets = CONTRACT["secrets"]
    assert set(secrets) == {"OIDC_EXCHANGE_URL", "SLACK_WEBHOOK", "SLACK_WEBHOOK_ADMIN"}
    assert all(spec["required"] == "true" for spec in secrets.values())


def test_request_job_holds_no_credential_but_its_oidc_token():
    """Run one release writer step with read access and an OIDC token only."""
    assert set(WORKFLOW["jobs"]) == {"request-freeze", "notify"}
    assert "permissions" not in WORKFLOW
    assert REQUEST["permissions"] == {"contents": "read", "id-token": "write"}
    assert REQUEST["environment"]["deployment"] == "false"
    (step,) = REQUEST["steps"]
    assert step["uses"] == "$/.github/actions/release-writer"
    expected = {name: f"${{{{ inputs.{name} }}}}" for name in ACTION["inputs"]}
    expected["url"] = "${{ secrets.OIDC_EXCHANGE_URL }}"
    assert step["with"] == expected
    text = WORKFLOW_PATH.read_text()
    for retired in (
        "create-github-app-token",
        "actions/checkout",
        "create-pull-request",
        "github.token",
        "vars.",
        "BOT_KEY",
        "RELEASE_APP",
        "secrets.PAT",
    ):
        assert retired not in text, retired
    steps = [step for job in WORKFLOW["jobs"].values() for step in job["steps"]]
    assert all("run" not in step for step in steps)


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("release_environment", ["", "gym-release"])
def test_environment_follows_todays_live_and_dry_run_selection(
    dry_run, release_environment
):
    """Pass a live freeze through the protected environment and a dry run through public."""
    context = {
        "inputs.release-environment": release_environment,
        "inputs.dry-run": dry_run,
    }
    selected = evaluate(REQUEST["environment"]["name"], context)
    assert selected == (
        release_environment if release_environment and not dry_run else "public"
    )
    assert evaluate(NOTIFY["environment"]["name"], context) == (
        "public" if dry_run else "main"
    )


def test_outputs_follow_the_request_step():
    """Expose the step outputs under the same names at the job and workflow level."""
    assert set(CONTRACT["outputs"]) == OUTPUTS
    assert set(REQUEST["outputs"]) == OUTPUTS
    assert set(ACTION["outputs"]) == OUTPUTS
    for name in OUTPUTS:
        assert CONTRACT["outputs"][name]["value"] == (
            f"${{{{ jobs.request-freeze.outputs.{name} }}}}"
        )
        assert REQUEST["outputs"][name] == f"${{{{ steps.writer.outputs.{name} }}}}"
        assert ACTION["outputs"][name]["value"] == (
            f"${{{{ steps.freeze.outputs.{name} }}}}"
        )


def test_action_passes_every_input_as_data():
    """Hand each input to the stdlib client through its own environment variable."""
    (step,) = ACTION["runs"]["steps"]
    assert ACTION["runs"]["using"] == "composite"
    assert step["run"] == (
        'python3 -I "$GITHUB_ACTION_PATH/release_writer.py" code-freeze'
    )
    variables = {
        name: f"${{{{ inputs.{name.lower().replace('_', '-')} }}}}"
        for name in load_client().OPERATIONS["code-freeze"].variables
    }
    assert step["env"] == {"OIDC_EXCHANGE_URL": "${{ inputs.url }}", **variables}


@pytest.mark.parametrize(
    ("result", "release_branch", "announced"),
    [
        ("success", "r0.8.0", True),
        ("failure", "r0.8.0", True),
        ("failure", "", False),
        ("cancelled", "r0.8.0", False),
    ],
)
def test_notify_announces_whenever_the_release_branch_is_set(
    result, release_branch, announced
):
    """Announce a freeze whose follow-up failed; skip a refused or cancelled freeze."""
    condition = NOTIFY["if"]
    assert condition == (
        "${{ !cancelled() && needs.request-freeze.outputs.release-branch != '' }}"
    )
    source = condition.replace("!cancelled()", repr(result != "cancelled"))
    source = source.replace(
        "needs.request-freeze.outputs.release-branch", repr(release_branch)
    )
    assert expression(source, {}) is announced


def test_notify_announces_the_freeze_like_today():
    """Keep the announcement, its environments and secrets; only the source job changed."""
    assert NOTIFY["needs"] == ["request-freeze"]
    assert NOTIFY["permissions"] == {"contents": "read"}
    assert NOTIFY["env"] == {
        "SLACK_WEBHOOK": "${{ secrets.SLACK_WEBHOOK }}",
        "RELEASE_BRANCH": "${{ needs.request-freeze.outputs.release-branch }}",
        "SLACK_WEBHOOK_ADMIN": "<!subteam^${{ secrets.SLACK_WEBHOOK_ADMIN }}>",
    }
    (sender,) = NOTIFY["steps"]
    assert sender["name"] == "Send Slack alert"
    assert sender["uses"] == "$/.github/actions/send-slack-alert"
    assert sender["with"] == {
        "message": SLACK_MESSAGE,
        "webhook": "${{ env.SLACK_WEBHOOK }}",
    }


def rendered_template_caller():
    """Render the starter repository's freeze workflow with the default configuration."""
    environment = Environment(undefined=StrictUndefined)
    context = {}
    for key, value in json.loads((TEMPLATE / "cookiecutter.json").read_text()).items():
        context[key] = environment.from_string(value).render(cookiecutter=context)
    source = (
        TEMPLATE / "{{cookiecutter.project_slug}}/.github/workflows/release-freeze.yml"
    ).read_text()
    rendered = environment.from_string(source).render(cookiecutter=context)
    return yaml.load(rendered, Loader=yaml.BaseLoader)


def test_starter_repository_calls_the_release_writer_freeze():
    """Grant the OIDC permission, pass the exchange URL and only inputs the workflow has."""
    caller = rendered_template_caller()
    assert caller["permissions"] == {"contents": "read"}
    job = caller["jobs"]["code-freeze"]
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    assert re.fullmatch(
        r"NVIDIA-NeMo/FW-CI-templates/\.github/workflows/_code_freeze\.yml@[0-9a-f]{40}",
        job["uses"],
    )
    assert set(job["with"]) <= set(CONTRACT["inputs"])
    assert job["with"]["freeze-source-branch"] == "main"
    assert job["with"]["release-environment"] == "release"
    assert set(job["secrets"]) == set(CONTRACT["secrets"])
    assert job["secrets"]["OIDC_EXCHANGE_URL"] == "${{ secrets.OIDC_EXCHANGE_URL }}"
