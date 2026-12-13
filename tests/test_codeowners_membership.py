# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Check that the CODEOWNERS roster check reports the same non-members on both of its paths.

Without ``OIDC_EXCHANGE_URL``, each ``validate-membership`` leg reads the roster with the
caller's token through ``check-nvidia-sso``, as before. With it, one ``sso-logins`` request asks
the OIDC exchange service about every login the matrix checks, and each leg reads its own
answer. The service answers each login as ``check-nvidia-sso`` sets ``is_org_member``. The tests
run the real step scripts with bash, as the runner does, and the real request client against a
scripted service reply.
"""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/_validate_codeowners_membership.yml"
SSO_ACTION = ROOT / ".github/actions/check-nvidia-sso/action.yml"
CLIENT_SCRIPT = ROOT / ".github/actions/oidc-request/oidc_request.py"
ORG_PAT = "NVIDIA_MANAGEMENT_ORG_PAT"
CHECKOUT = "actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803"
TOKEN_PATH_IF = "needs.expand-codeowners-teams.outputs.roster_source != 'exchange'"
EXCHANGE_PATH_IF = "needs.expand-codeowners-teams.outputs.roster_source == 'exchange'"
FAIL_IF = (
    "(steps.check-sso.outputs.is_org_member || "
    "steps.roster-answer.outputs.is_org_member) != 'true'"
)
FAIL_RUN = (
    'echo "::error::$USERNAME is referenced in .github/CODEOWNERS (directly, or via a team) '
    'but is not a current member of the NVIDIA-NeMo org."\nexit 1\n'
)
ALERT_MESSAGE = (
    "validate-codeowners-membership failed on ${{ github.repository }}: someone referenced in "
    ".github/CODEOWNERS (directly, or via a suggested team) is no longer a current "
    "NVIDIA-NeMo org member.\n"
    "Run: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}\n"
)
ROSTER = {
    "alice": {"org_roles": ["NVIDIA:Member"]},
    "bob": {"org_roles": ["NVIDIA-Merlin:Admin", "NVIDIA-NeMo:Member"]},
    "carol": {"org_roles": ["NVIDIA-Merlin:Member"]},
    "dave": {"org_roles": ["NVIDIA-NeMo:Admin"]},
    "Erin": {"org_roles": ["NVIDIA:Member"]},
    "frank": {},
}
USERNAMES = sorted(
    [
        "alice",
        "bob",
        "carol",
        "dave",
        "Erin",
        "erin",
        "frank",
        "grace",
        "svcnvidia-nemo-ci",
        "svcnemo-autobot",
    ]
)
NON_MEMBERS = {"carol", "dave", "erin", "frank", "grace"}


def manifest(path):
    """Load a workflow or action manifest with every scalar kept as a string."""
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def jobs():
    """Return the membership workflow's jobs."""
    return manifest(WORKFLOW)["jobs"]


def leg_steps():
    """Return the steps of one ``validate-membership`` leg by id."""
    checkout, check, answer, fail = jobs()["validate-membership"]["steps"]
    return {
        "checkout": checkout,
        "check-sso": check,
        "roster-answer": answer,
        "fail": fail,
    }


def run_step(script, env, tmp_path):
    """Run a step script with the runner's default bash options.

    Args:
        script: The step's ``run`` text.
        env: The step's environment variables.
        tmp_path: A directory for the script and its ``GITHUB_OUTPUT`` file.

    Returns:
        The completed process and the step outputs it wrote.
    """
    output = tmp_path / "output"
    output.unlink(missing_ok=True)
    path = tmp_path / "step.sh"
    path.write_text(script)
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(path)],
        env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output), **env},
        capture_output=True,
        text=True,
        check=False,
    )
    lines = output.read_text().splitlines() if output.exists() else []
    return result, dict(line.split("=", 1) for line in lines)


def fail_step_runs(outputs):
    """Evaluate the fail step's condition for string outputs as Actions does.

    ``||`` yields its first non-empty operand, else the last one; a skipped step's output is
    empty. The condition must be the one this function models.
    """
    assert leg_steps()["fail"]["if"] == FAIL_IF
    combined = outputs.get("check-sso", "") or outputs.get("roster-answer", "")
    return combined != "true"


def report(outputs, login, tmp_path):
    """Run the fail step when its condition holds and return what the leg reports.

    Returns:
        ``None`` for a passing leg, else the fail step's exit code and log.
    """
    if not fail_step_runs(outputs):
        return None
    fail = leg_steps()["fail"]
    result, _ = run_step(fail["run"], {"USERNAME": login}, tmp_path)
    return result.returncode, result.stdout


def token_path_leg(login, roster_file, tmp_path):
    """Run a leg's roster lookup as before: ``check-nvidia-sso`` against a downloaded roster."""
    check = manifest(SSO_ACTION)["runs"]["steps"][1]
    assert check["id"] == "check-membership"
    result, outputs = run_step(
        check["run"],
        {
            "USERNAME": login,
            "SSO_FILE": str(roster_file),
            "SSO_FILE_AVAILABLE": "true",
        },
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    return outputs["is_org_member"], report(
        {"check-sso": outputs["is_org_member"]}, login, tmp_path
    )


def exchange_path_leg(login, members_json, tmp_path):
    """Run a leg's roster lookup on the exchange path: read the login's answer."""
    answer = leg_steps()["roster-answer"]
    result, outputs = run_step(
        answer["run"], {"MEMBERS": members_json, "USERNAME": login}, tmp_path
    )
    assert result.returncode == 0, result.stderr
    return report({"roster-answer": outputs["is_org_member"]}, login, tmp_path)


def load_client():
    """Import the request client as a module."""
    spec = importlib.util.spec_from_file_location(
        "codeowners_oidc_client", CLIENT_SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exchange_members(answers, tmp_path, monkeypatch):
    """Run the ``sso-logins`` client with the service's reply and return its ``members`` output.

    Args:
        answers: The service's ``members`` object.
        tmp_path: A directory for the step output.
        monkeypatch: Replaces the HTTP exchange with the scripted reply.

    Returns:
        The ``members`` output and the logins the client sent.
    """
    client = load_client()
    sent = []

    def reply(route, url, fields, environ, sleep):
        """Record the request fields and answer like the service."""
        sent.append(fields)
        body = {"members": answers, "request_id": "r1"}
        return 200, json.dumps(body).encode()

    monkeypatch.setattr(client, "post", reply)
    output = tmp_path / "client-output"
    env = {
        "OIDC_EXCHANGE_URL": "https://exchange.invalid/base",
        "GITHUB_OUTPUT": str(output),
        "LOGINS": json.dumps(USERNAMES),
    }
    assert client.main(["sso-logins"], env) == 0
    name, value = output.read_text().rstrip("\n").split("=", 1)
    assert name == "members"
    (fields,) = sent
    return value, fields["logins"]


def test_exchange_path_reports_the_same_non_members_as_the_roster_token(
    tmp_path, monkeypatch
):
    """Fail the same legs with the same message when the service answers as is_org_member."""
    roster_file = tmp_path / "users_sso.json"
    roster_file.write_text(json.dumps(ROSTER))
    today = {login: token_path_leg(login, roster_file, tmp_path) for login in USERNAMES}
    answers = {
        login: is_org_member == "true" for login, (is_org_member, _) in today.items()
    }
    members_json, sent = exchange_members(answers, tmp_path, monkeypatch)
    assert sent == USERNAMES
    for login in USERNAMES:
        assert exchange_path_leg(login, members_json, tmp_path) == today[login][1], (
            login
        )
    reported = {login for login, (_, leg) in today.items() if leg is not None}
    assert reported == NON_MEMBERS
    assert today["carol"][1] == (
        1,
        "::error::carol is referenced in .github/CODEOWNERS (directly, or via a team) but "
        "is not a current member of the NVIDIA-NeMo org.\n",
    )


@pytest.mark.parametrize(
    ("members", "login", "expected"),
    [
        ('{"alice":true,"Bob":false}', "alice", "true"),
        ('{"alice":true,"Bob":false}', "Bob", "false"),
        ('{"Alice":true,"alice":false}', "Alice", "true"),
        ('{"Alice":true,"alice":false}', "alice", "false"),
    ],
)
def test_answer_step_reads_its_own_login_exactly(tmp_path, members, login, expected):
    """Look up the leg's login by exact, case-sensitive key and print only the boolean."""
    answer = leg_steps()["roster-answer"]
    result, outputs = run_step(
        answer["run"], {"MEMBERS": members, "USERNAME": login}, tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert outputs == {"is_org_member": expected}
    assert result.stdout == f"is_org_member={expected}\n"


@pytest.mark.parametrize(
    "members",
    [
        "",
        "not json",
        "null",
        '["alice"]',
        '"alice"',
        '{"bob":true}',
        '{"Alice":true}',
        '{"alice":"true"}',
        '{"alice":1}',
        '{"alice":null}',
    ],
)
def test_answer_step_fails_without_a_boolean_for_its_login(tmp_path, members):
    """Fail the leg, and skip its fail step, rather than report a member as missing."""
    answer = leg_steps()["roster-answer"]
    result, outputs = run_step(
        answer["run"], {"MEMBERS": members, "USERNAME": "alice"}, tmp_path
    )
    assert result.returncode != 0
    assert outputs == {}
    assert "alice" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("exchange_url", "source"), [("configured", "exchange"), ("", "token")]
)
def test_roster_source_follows_the_exchange_url(tmp_path, exchange_url, source):
    """Ask the service only when the caller passes OIDC_EXCHANGE_URL."""
    step = jobs()["expand-codeowners-teams"]["steps"][4]
    assert step["id"] == "roster-source"
    assert step["env"] == {"EXCHANGE_URL": "${{ secrets.OIDC_EXCHANGE_URL }}"}
    result, outputs = run_step(step["run"], {"EXCHANGE_URL": exchange_url}, tmp_path)
    assert result.returncode == 0
    assert outputs == {"source": source}


def test_exchange_path_asks_once_for_every_login_the_matrix_checks():
    """Send the matrix's own login list in one request and hand each leg the answers."""
    expand = jobs()["expand-codeowners-teams"]
    assert expand["permissions"] == {"id-token": "write"}
    assert expand["outputs"] == {
        "usernames": "${{ steps.expand.outputs.usernames }}",
        "roster_source": "${{ steps.roster-source.outputs.source }}",
        "roster_members": "${{ steps.roster.outputs.members }}",
    }
    *_, revoke, source, roster = expand["steps"]
    assert revoke["uses"] == "$/.github/actions/oidc-exchange/revoke"
    assert source["id"] == "roster-source"
    assert roster["id"] == "roster"
    assert roster["if"] == (
        "steps.roster-source.outputs.source == 'exchange' && "
        "steps.expand.outputs.usernames != '[]'"
    )
    assert roster["uses"] == "$/.github/actions/oidc-request/sso-logins"
    assert roster["with"] == {
        "url": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "logins": "${{ steps.expand.outputs.usernames }}",
    }
    assert "continue-on-error" not in roster
    validate = jobs()["validate-membership"]
    assert validate["strategy"]["matrix"]["username"] == (
        "${{ fromJson(needs.expand-codeowners-teams.outputs.usernames) }}"
    )
    answer = leg_steps()["roster-answer"]
    assert answer["if"] == EXCHANGE_PATH_IF
    assert answer["env"] == {
        "MEMBERS": "${{ needs.expand-codeowners-teams.outputs.roster_members }}",
        "USERNAME": "${{ matrix.username }}",
    }


def test_token_path_keeps_todays_roster_lookup():
    """Keep the checkout and check-nvidia-sso call as they were, run only without the URL."""
    steps = leg_steps()
    checkout, check = steps["checkout"], steps["check-sso"]
    assert checkout["if"] == check["if"] == TOKEN_PATH_IF
    assert checkout["uses"] == CHECKOUT
    assert checkout["with"] == {
        "repository": "${{ job.workflow_repository }}",
        "ref": "${{ inputs.workflow_ref || job.workflow_sha }}",
        "path": "ci-templates",
        "persist-credentials": "false",
    }
    assert check["id"] == "check-sso"
    assert check["uses"] == "./ci-templates/.github/actions/check-nvidia-sso"
    assert check["with"] == {
        "username": "${{ matrix.username }}",
        "github_token": "${{ secrets.ROSTER_TOKEN }}",
    }
    for is_org_member in ("true", "false", ""):
        assert fail_step_runs({"check-sso": is_org_member}) == (is_org_member != "true")


def test_workflow_takes_no_org_pat():
    """Declare no NVIDIA_MANAGEMENT_ORG_PAT secret and read it in no job, step or condition."""
    workflow = manifest(WORKFLOW)
    assert ORG_PAT not in workflow["on"]["workflow_call"]["secrets"]
    for name, job in workflow["jobs"].items():
        assert ORG_PAT not in json.dumps(
            {k: v for k, v in job.items() if k != "steps"}
        ), name
        for step in job["steps"]:
            assert ORG_PAT not in json.dumps(step), (name, step.get("name"))
    assert ORG_PAT not in WORKFLOW.read_text()


def test_job_graph_report_and_alert_are_unchanged():
    """Keep the jobs, matrix, non-member message and Slack alert of the roster-token workflow."""
    workflow = manifest(WORKFLOW)
    assert list(workflow["jobs"]) == [
        "extract-codeowners-users",
        "expand-codeowners-teams",
        "validate-membership",
        "alert-on-failure",
    ]
    contract = workflow["on"]["workflow_call"]["secrets"]
    assert {name: spec["required"] for name, spec in contract.items()} == {
        "OIDC_EXCHANGE_URL": "false",
        "ROSTER_TOKEN": "false",
        "SLACK_TEAM_CHANNEL_WEBHOOK": "false",
    }
    validate = workflow["jobs"]["validate-membership"]
    assert validate["needs"] == "expand-codeowners-teams"
    assert validate["if"] == (
        "needs.expand-codeowners-teams.outputs.usernames != '' && "
        "needs.expand-codeowners-teams.outputs.usernames != '[]'"
    )
    assert validate["strategy"]["fail-fast"] == "false"
    assert "permissions" not in validate
    fail = leg_steps()["fail"]
    assert fail["name"] == "Fail if not an org member"
    assert fail["env"] == {"USERNAME": "${{ matrix.username }}"}
    assert fail["run"] == FAIL_RUN
    alert = workflow["jobs"]["alert-on-failure"]
    assert alert["needs"] == [
        "extract-codeowners-users",
        "expand-codeowners-teams",
        "validate-membership",
    ]
    assert alert["if"] == (
        "always() && (needs.extract-codeowners-users.result == 'failure' || "
        "needs.expand-codeowners-teams.result == 'failure' || "
        "needs.validate-membership.result == 'failure')"
    )
    (slack,) = [step for step in alert["steps"] if step["name"] == "Alert Slack"]
    assert slack["with"]["message"] == ALERT_MESSAGE
