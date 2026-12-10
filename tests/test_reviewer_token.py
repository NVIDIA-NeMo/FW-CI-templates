# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Verify protected reviewer credentials and the approved mirror lifecycle."""

import subprocess
from pathlib import Path
from runpy import run_path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = run_path(str(ROOT / ".github/actions/verify-review-context/verify.py"))
VERIFY = VERIFIER["verified_context"]
HANDOFF = VERIFIER["protected_handoff"]
SHA = "a" * 40
BASE = "b" * 40


def context():
    """Build the fields GitHub supplies in a workflow_run event for a mirror push."""
    repo = {"id": 23, "default_branch": "main", "full_name": "sample/Gym"}
    workflow = {"id": 10, "path": ".github/workflows/cicd-main.yml"}
    run = {
        "event": "push",
        "actor": {"type": "Bot", "id": 138252374},
        "workflow_id": 10,
        "path": workflow["path"],
        "repository": {"id": 23},
        "head_repository": {"id": 23},
        "head_branch": "pull-request/2",
        "head_sha": SHA,
    }
    event = {
        "repository": repo,
        "workflow": workflow,
        "workflow_run": run,
        "action": "requested",
    }
    env = {
        "OPERATION": "reviewers",
        "PR_NUMBER": "",
        "EXPECTED_HEAD": "",
        "GITHUB_REPOSITORY": "sample/Gym",
        "GITHUB_REPOSITORY_ID": "23",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_run",
        "CALLER_WORKFLOW_REF": "sample/Gym/.github/workflows/suggest-reviewers.yml@refs/heads/main",
    }
    api = {
        "repos/sample/Gym/pulls/2": {
            "state": "open",
            "number": 2,
            "draft": False,
            "user": {"login": "contributor"},
            "html_url": "https://github.com/sample/Gym/pull/2",
            "base": {"sha": BASE, "repo": {"id": 23}},
            "head": {"sha": SHA},
        },
        "repos/sample/Gym/git/ref/heads/pull-request/2": {"object": {"sha": SHA}},
    }
    return env, event, api


@pytest.mark.parametrize("action", ["requested", "in_progress", "completed"])
def test_current_mirror_and_team_publication(action):
    """Recognize both first and later run attempts while the approved head remains current."""
    env, event, api = context()
    event["action"] = action
    env["EXPECTED_HEAD"] = SHA
    assert VERIFY(env, event, api.__getitem__)["head"]["sha"] == SHA


@pytest.mark.parametrize(
    ("where", "key", "other"),
    [
        ("env", "GITHUB_REF", "refs/heads/feature"),
        (
            "env",
            "CALLER_WORKFLOW_REF",
            "sample/Gym/.github/workflows/other.yml@refs/heads/main",
        ),
        ("env", "GITHUB_REPOSITORY_ID", "77"),
        ("env", "GITHUB_EVENT_NAME", "push"),
        ("env", "GITHUB_REPOSITORY", "other/Gym"),
        ("env", "PR_NUMBER", "2"),
        ("env", "EXPECTED_HEAD", BASE),
        ("event", "action", "other"),
        ("run", "event", "pull_request"),
        ("run", "actor", {"type": "Bot", "id": 17}),
        ("run", "workflow_id", 11),
        ("run", "path", ".github/workflows/other.yml"),
        ("run", "repository", {"id": 77}),
        ("run", "head_repository", {"id": 77}),
        ("run", "head_branch", "pull-request/02"),
        ("run", "head_sha", BASE),
        ("workflow", "path", ".github/workflows/other.yml"),
        ("mirror", "sha", BASE),
        ("pr", "state", "closed"),
        ("pr", "number", 1),
        ("pr", "base", {"sha": BASE, "repo": {"id": 77}}),
        ("pr", "head", {"sha": BASE}),
    ],
)
def test_reject_mismatched_sources(where, key, other):
    """Reject inconsistent inputs before issuing an installation token."""
    env, event, api = context()
    records = {
        "env": env,
        "event": event,
        "run": event["workflow_run"],
        "workflow": event["workflow"],
        "mirror": api["repos/sample/Gym/git/ref/heads/pull-request/2"]["object"],
        "pr": api["repos/sample/Gym/pulls/2"],
    }
    records[where][key] = other
    with pytest.raises(ValueError):
        VERIFY(env, event, api.__getitem__)


def test_manual_dispatch_uses_live_pr_and_preserves_draft_filter():
    """A main-branch dispatch can resolve an open PR independently of a mirror run."""
    env, event, api = context()
    env.update(GITHUB_EVENT_NAME="workflow_dispatch", PR_NUMBER="2")
    del api["repos/sample/Gym/git/ref/heads/pull-request/2"]
    api["repos/sample/Gym/pulls/2"]["draft"] = True
    assert VERIFY(env, event, api.__getitem__)["draft"] is True
    env["EXPECTED_HEAD"] = SHA
    with pytest.raises(ValueError):
        VERIFY(env, event, api.__getitem__)


@pytest.mark.parametrize(
    ("events", "protected", "callee", "expected"),
    [
        ({"workflow_run": {}}, True, "_suggest_reviewers.yml@" + SHA, True),
        (
            {"workflow_run": {}, "workflow_dispatch": {}},
            True,
            "_suggest_reviewers.yml@" + SHA,
            True,
        ),
        (
            {"push": {}},
            False,
            "_suggest_reviewers.yml@b0a3760374f50b3d6a7d5f8629e826dddca3b931",
            False,
        ),
        (
            {"workflow_run": {}, "push": {}},
            True,
            "_suggest_reviewers.yml@" + SHA,
            False,
        ),
        ({"workflow_run": {}}, True, "_suggest_reviewers.yml@main", False),
        ({"workflow_run": {}}, True, "_community_label.yml@" + SHA, False),
        ({"workflow_run": {}}, False, "_suggest_reviewers.yml@" + SHA, False),
        ({"workflow_run": {}}, "true", "_suggest_reviewers.yml@" + SHA, False),
        ({}, False, "", False),
    ],
)
def test_mirror_routes_only_the_declared_protected_writer(
    events, protected, callee, expected
):
    """Leave absent, legacy and overlapping push declarations to their existing writers."""
    env, event, api = context()
    env["OPERATION"] = "reviewer-handoff"
    event["workflow_run"]["run_attempt"] = 1
    info = VERIFY(env, event, api.__getitem__)
    document = {
        "on": events,
        "jobs": {
            "suggest-reviewers": {
                "uses": "NVIDIA-NeMo/FW-CI-templates/.github/workflows/" + callee,
                "with": {"protected-pr-app": protected},
            }
        },
    }
    sources = {("sample/Gym", SHA): yaml.safe_dump(document) if events else ""}
    assert HANDOFF(env, event, info, lambda repo, sha: sources[repo, sha]) is expected


def test_handoff_does_not_consult_manual_pr_workflow_or_source_ci_rerun():
    """Keep the manual command independent of the PR's workflow and omit source CI reruns."""
    env, event, api = context()
    env.update(
        OPERATION="reviewer-handoff",
        GITHUB_EVENT_NAME="workflow_dispatch",
        PR_NUMBER="2",
    )
    info = VERIFY(env, event, api.__getitem__)
    assert HANDOFF(
        env, event, info, lambda *_: pytest.fail("Unexpected PR workflow read")
    )
    env.update(GITHUB_EVENT_NAME="workflow_run", PR_NUMBER="")
    event["workflow_run"]["run_attempt"] = 2
    with pytest.raises(ValueError, match="first CI request"):
        HANDOFF(env, event, info, lambda *_: pytest.fail("Unexpected PR workflow read"))


@pytest.mark.parametrize(
    "flag", ["yes", "on", "'true'", "!!str true", "false\n      protected-pr-app: true"]
)
def test_handoff_requires_literal_unambiguous_opt_in(flag):
    """Only one unquoted boolean true enables the protected writer."""
    env, event, api = context()
    env["OPERATION"] = "reviewer-handoff"
    event["workflow_run"]["run_attempt"] = 1
    info = VERIFY(env, event, api.__getitem__)
    workflow = f"""on:
  workflow_run:
jobs:
  suggest-reviewers:
    uses: NVIDIA-NeMo/FW-CI-templates/.github/workflows/_suggest_reviewers.yml@{SHA}
    with:
      protected-pr-app: {flag}
"""
    assert not HANDOFF(env, event, info, lambda *_: workflow)


@pytest.mark.parametrize("trigger", ["schedule", "workflow_dispatch"])
def test_membership_requires_trusted_caller(trigger):
    """Membership schedules and manual runs do not need a pull request."""
    env, event, _ = context()
    env.update(
        OPERATION="membership",
        GITHUB_EVENT_NAME=trigger,
        CALLER_WORKFLOW_REF="sample/Gym/.github/workflows/validate-codeowners-membership.yml@refs/heads/main",
    )
    assert VERIFY(env, event, {}.__getitem__) is None
    env["GITHUB_EVENT_NAME"] = "workflow_run"
    with pytest.raises(ValueError):
        VERIFY(env, event, {}.__getitem__)


def test_signing_job_only_uses_the_environment_key_in_protected_mode():
    """Bind the protected key to one fresh runner and a single-repository token."""
    job_id, legacy_key, legacy_id = "request-team", "BOT_KEY", "app-id"
    workflow = yaml.load(
        (ROOT / ".github/workflows/_suggest_reviewers.yml").read_text(),
        Loader=yaml.BaseLoader,
    )
    assert (
        workflow["on"]["workflow_call"]["inputs"]["protected-pr-app"]["default"]
        == "false"
    )
    assert (
        workflow["on"]["workflow_call"]["secrets"]["PR_AUTOMATION_SIGNING_KEY"][
            "required"
        ]
        == "false"
    )
    jobs = workflow["jobs"]
    job = jobs[job_id]
    assert (
        job["environment"] == "${{ inputs.protected-pr-app && 'pr-automation' || '' }}"
    )
    assert all("checkout@" not in step.get("uses", "") for step in job["steps"])
    mints = [
        (name, step)
        for name, definition in jobs.items()
        for step in definition["steps"]
        if step.get("uses", "").startswith("actions/create-github-app-token@")
    ]
    assert len(mints) == 1
    name, mint = mints[0]
    assert name == job_id
    options = mint["with"]
    assert (
        options["private-key"]
        == "${{ secrets[inputs.protected-pr-app && 'PR_AUTOMATION_SIGNING_KEY' || '"
        + legacy_key
        + "'] }}"
    )
    assert (
        options["app-id"]
        == "${{ inputs.protected-pr-app && vars.PR_APP_ID || inputs."
        + legacy_id
        + " }}"
    )
    assert options["repositories"] == "${{ github.event.repository.name }}"
    grants = {
        key: value for key, value in options.items() if key.startswith("permission-")
    }
    assert grants == {
        "permission-members": "read",
        "permission-pull-requests": "write",
    }


def test_protected_resolution_precedes_signing():
    """The reviewer signing job depends on the trusted context and avoids PR artifacts."""

    def jobs(name):
        """Load the reusable workflow's job graph."""
        path = ROOT / ".github/workflows" / name
        return yaml.load(path.read_text(), Loader=yaml.BaseLoader)["jobs"]

    verifier = "$/.github/actions/verify-review-context"
    review = jobs("_suggest_reviewers.yml")
    assert review["resolve-pr"]["permissions"] == {
        "contents": "read",
        "pull-requests": "read",
    }
    initial = review["resolve-pr"]["steps"]
    assert (
        initial[0]["run"].endswith("exit 1\n")
        and "inputs.workflow_ref" in initial[0]["if"]
    )
    assert (
        initial[1]["uses"] == verifier and initial[1]["if"] == "inputs.protected-pr-app"
    )
    assert review["suggest-reviewers"]["needs"] == "resolve-pr"
    team = review["request-team"]
    assert set(team["needs"]) == {"resolve-pr", "suggest-reviewers"}
    assert team["steps"][0]["uses"] == verifier
    assert (
        team["steps"][0]["with"]["expected-head"]
        == "${{ needs.resolve-pr.outputs.head_sha }}"
    )
    assert team["steps"][1]["uses"].startswith("actions/create-github-app-token@")


def membership_workflow():
    """Load the reusable CODEOWNERS membership workflow."""
    path = ROOT / ".github/workflows/_validate_codeowners_membership.yml"
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def test_membership_contract_takes_the_exchange_url_instead_of_app_keys():
    """Drop the App and protected-mode inputs while keeping the fallback and roster secrets."""
    contract = membership_workflow()["on"]["workflow_call"]
    assert set(contract["inputs"]) == {"workflow_ref"}
    assert {name: spec["required"] for name, spec in contract["secrets"].items()} == {
        "OIDC_EXCHANGE_URL": "false",
        "NVIDIA_MANAGEMENT_ORG_PAT": "false",
        "ROSTER_TOKEN": "false",
        "SLACK_TEAM_CHANNEL_WEBHOOK": "false",
    }


def test_membership_team_expansion_uses_a_revoked_exchanged_token():
    """Exchange for members:read only for teams, prefer it over the fallback, always revoke."""
    workflow = membership_workflow()
    jobs = workflow["jobs"]
    assert workflow["permissions"] == {"contents": "read"}
    expand = jobs["expand-codeowners-teams"]
    assert expand["needs"] == "extract-codeowners-users"
    assert expand["permissions"] == {"id-token": "write"}
    credential, mint, lookup, revoke, _roster_source, _roster = expand["steps"]
    assert credential["if"] == "needs.extract-codeowners-users.outputs.teams != '[]'"
    assert credential["env"] == {
        "EXCHANGE_URL": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "FALLBACK_TOKEN": "${{ secrets.NVIDIA_MANAGEMENT_ORG_PAT }}",
    }
    assert mint["id"] == "membership-token"
    assert mint["if"] == "steps.credential.outputs.source == 'exchange'"
    assert mint["uses"] == "$/.github/actions/oidc-exchange"
    assert mint["with"] == {
        "url": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "permissions": '{"members":"read"}',
    }
    assert lookup["id"] == "expand"
    assert lookup["env"]["GH_TOKEN"] == (
        "${{ steps.credential.outputs.source == 'exchange' && "
        "steps.membership-token.outputs.token || secrets.NVIDIA_MANAGEMENT_ORG_PAT }}"
    )
    assert revoke["if"] == "always() && steps.membership-token.outputs.token != ''"
    assert revoke["uses"] == "$/.github/actions/oidc-exchange/revoke"
    assert revoke["with"] == {"token": "${{ steps.membership-token.outputs.token }}"}
    for name, job in jobs.items():
        assert "environment" not in job
        assert name == "expand-codeowners-teams" or "id-token" not in job.get(
            "permissions", {}
        )
        for step in job["steps"]:
            uses = step.get("uses", "")
            assert not uses.startswith("actions/create-github-app-token@")
            assert uses != "$/.github/actions/verify-review-context"
            assert name != "expand-codeowners-teams" or "checkout@" not in uses
    roster = jobs["validate-membership"]["steps"][1]
    assert (
        roster["with"]["github_token"]
        == "${{ secrets.ROSTER_TOKEN || secrets.NVIDIA_MANAGEMENT_ORG_PAT }}"
    )


@pytest.mark.parametrize(
    ("exchange_url", "fallback", "source"),
    [
        ("configured", "", "exchange"),
        ("configured", "configured", "exchange"),
        ("", "configured", "fallback"),
        ("", "", None),
    ],
)
def test_membership_credential_prefers_the_exchange(
    tmp_path, exchange_url, fallback, source
):
    """Use the fallback secret only without an exchange URL, and fail without either."""
    step = membership_workflow()["jobs"]["expand-codeowners-teams"]["steps"][0]
    script, output = tmp_path / "select.sh", tmp_path / "output"
    script.write_text(step["run"])
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        env={
            "EXCHANGE_URL": exchange_url,
            "FALLBACK_TOKEN": fallback,
            "GITHUB_OUTPUT": str(output),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    if source is None:
        assert result.returncode == 1
        assert result.stdout == (
            "::error::CODEOWNERS names teams. Pass the OIDC_EXCHANGE_URL secret to "
            "expand them.\n"
        )
        assert not output.exists()
    else:
        assert result.returncode == 0
        assert output.read_text() == f"source={source}\n"


@pytest.mark.parametrize(
    ("job", "request_step"),
    [("suggest-reviewers", "resolve"), ("request-team", "request-team")],
)
def test_reviewer_failure_alert_links_to_pr_and_run(job, request_step):
    """Prefer the request error and retain both links when the request wrote no detail."""
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/_suggest_reviewers.yml").read_text()
    )
    alert = next(
        step
        for step in workflow["jobs"][job]["steps"]
        if step["name"].startswith("Alert Slack")
    )
    assert alert["with"]["message"] == (
        "${{ steps." + request_step + ".outputs.failure_message || "
        "format('suggest-reviewers could not resolve or request reviewers on {0} -- "
        "{1}/{2}/actions/runs/{3}', needs.resolve-pr.outputs.html_url, "
        "github.server_url, github.repository, github.run_id) }}"
    )


def test_only_protected_mirrors_can_select_rules_from_the_verified_head():
    """Read the verified commit as data while manual and ordinary callers use default-branch rules."""
    workflow = yaml.load(
        (ROOT / ".github/workflows/_suggest_reviewers.yml").read_text(),
        Loader=yaml.BaseLoader,
    )
    option = workflow["on"]["workflow_call"]["inputs"]["use-mirror-codeowners"]
    assert option["type"] == "boolean" and option["default"] == "false"
    jobs = workflow["jobs"]
    assert jobs["suggest-reviewers"]["needs"] == "resolve-pr"
    steps = {step["name"]: step for step in jobs["suggest-reviewers"]["steps"]}
    selected = steps["Resolve suggested owners"]
    assert " ".join(selected["env"]["RULES_REF"].split()) == (
        "${{ inputs.protected-pr-app && inputs.use-mirror-codeowners && github.event_name == 'workflow_run' "
        "&& needs.resolve-pr.outputs.head_sha || format('refs/remotes/origin/{0}', github.event.repository.default_branch) }}"
    )
    assert '--rules-ref "$RULES_REF"' in selected["run"]
    assert steps["Checkout calling repo"]["with"] == {"fetch-depth": "0"}
    helper = steps["Checkout workflow helpers"]["with"]
    assert helper["repository"] == "${{ job.workflow_repository }}"
    assert helper["ref"] == "${{ inputs.workflow_ref || job.workflow_sha }}"
