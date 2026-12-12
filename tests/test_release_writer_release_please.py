# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer release-please run against local stubs, and its callers' wiring."""

import json
import re
from pathlib import Path

import pytest
import yaml

from release_writer_stub import (
    RELEASE_PATH,
    REPOSITORY,
    REQUEST_ID,
    assert_nothing_leaks,
    calls,
    id_token,
    merged,
    run,
    runner_environment,
    script,
    unmasked,
)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/release.yml"
ACTIONS = ROOT / ".github/actions/release-writer"
HEREDOC = re.compile(r"(?P<name>[^\n<]+)<<(?P<delimiter>ghadelimiter_[0-9a-f-]{36})\n")
BRANCH = "release-please--branches--main"
NOTES = "## [1.16.4](https://github.com/NVIDIA-NeMo/Gym/compare/v1.16.3...v1.16.4)\n\n* fix\n"
PULL = {
    "headBranchName": BRANCH,
    "baseBranchName": "main",
    "number": 628,
    "title": "chore(main): release 1.16.4",
    "body": f":robot: I have created a release *beep* *boop*\n---\n\n\n{NOTES}",
    "files": [],
    "labels": ["autorelease: pending"],
}
PR_OUTPUTS = {
    "releases_created": "false",
    "paths_released": "[]",
    "prs_created": "true",
    "pr": json.dumps(PULL),
    "prs": json.dumps([PULL]),
}
RELEASE_URL = f"https://github.com/{REPOSITORY}/releases/tag/v1.16.4"
RELEASE_OUTPUTS = {
    "releases_created": "true",
    "release_created": "true",
    "id": "123",
    "name": "v1.16.4",
    "tag_name": "v1.16.4",
    "sha": "a" * 40,
    "body": NOTES,
    "html_url": RELEASE_URL,
    "draft": "false",
    "upload_url": f"https://uploads.github.com/repos/{REPOSITORY}/releases/123/assets",
    "path": ".",
    "version": "1.16.4",
    "major": "1",
    "minor": "16",
    "patch": "4",
    "prNumber": "628",
    "paths_released": '["."]',
    "prs_created": "false",
}
ROOT_OUTPUTS = {
    "releases_created",
    "paths_released",
    "release_created",
    "id",
    "name",
    "tag_name",
    "sha",
    "body",
    "html_url",
    "draft",
    "upload_url",
    "path",
    "version",
    "major",
    "minor",
    "patch",
    "prNumber",
    "prs_created",
    "pr",
    "prs",
}


def answer(outputs, merge=None, **fields):
    """Build the writer's 200 reply for one release-please run."""
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "run_id": 123,
        "run_attempt": 2,
        "resumed": True,
        "plan": {"branch": "main"},
        "release_please": {"outputs": outputs},
        "merge": merge,
    }
    body.update(fields)
    return (200, body)


def heredoc_outputs(env):
    """Read the multi-line step outputs the script appended, checking each delimiter."""
    path = Path(env["GITHUB_OUTPUT"])
    text = path.read_text() if path.exists() else ""
    values, position = {}, 0
    while position < len(text):
        match = HEREDOC.match(text, position)
        assert match, text[position:]
        end = text.index(f"\n{match['delimiter']}\n", match.end() - 1)
        values[match["name"]] = text[match.end() : end]
        position = end + len(match["delimiter"]) + 2
    return values


def release_please(env):
    """Run the action script as the release-please composite step does."""
    return run(env, "release-please")


def header():
    """Return the first line of every answered run, which never says it resumed."""
    return f"The release writer completed the release-please run (request_id={REQUEST_ID})."


def test_run_sends_no_settings_and_sets_every_output(stub, tmp_path):
    """Send only the operation, then print the release PR and set the action's outputs."""
    script(stub, [answer(PR_OUTPUTS)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert unmasked(result.stdout) == [
        header(),
        f"Release pull request #628 ({BRANCH} => main)",
    ]
    assert heredoc_outputs(env) == PR_OUTPUTS
    (request,) = calls(stub, RELEASE_PATH)
    assert json.loads(request.body) == {
        "id_token": id_token(0),
        "operation": "release_please",
        "inputs": {"dry_run": False},
        "settings": {},
    }
    assert_nothing_leaks(result.stdout, env)


def test_release_prints_its_tag_and_url_and_keeps_multi_line_notes(stub, tmp_path):
    """Print the created release and set its notes intact across lines."""
    script(stub, [answer(RELEASE_OUTPUTS)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        header(),
        f"Created release v1.16.4: {RELEASE_URL}",
    ]
    assert heredoc_outputs(env) == RELEASE_OUTPUTS
    assert heredoc_outputs(env)["body"] == NOTES


def test_component_releases_are_printed_per_path(stub, tmp_path):
    """Print a release for each path the action names with ``<path>--`` outputs."""
    outputs = {
        "releases_created": "true",
        "paths_released": '["packages/a"]',
        "packages/a--release_created": "true",
        "packages/a--tag_name": "a-v1.0.0",
        "packages/a--html_url": f"https://github.com/{REPOSITORY}/releases/tag/a-v1.0.0",
        "prs_created": "false",
    }
    script(stub, [answer(outputs)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1:] == [
        f"Created release a-v1.0.0: https://github.com/{REPOSITORY}/releases/tag/a-v1.0.0"
    ]
    assert heredoc_outputs(env) == outputs


@pytest.mark.parametrize(
    ("merge", "lines"),
    [
        (
            {"number": 628, "result": "merged", "failed_attempts": 2},
            [
                "auto-merging release PR #628",
                "merge not ready (attempt 1); retrying in 5s...",
                "merge not ready (attempt 2); retrying in 5s...",
            ],
        ),
        (
            {"number": 628, "result": "already_merged", "failed_attempts": 0},
            [
                "auto-merging release PR #628",
                f"! Pull request {REPOSITORY}#628 was already merged",
            ],
        ),
        (
            {"number": 628, "result": "auto_merge_enabled", "failed_attempts": 0},
            ["auto-merging release PR #628"],
        ),
    ],
)
def test_auto_merge_prints_todays_merge_step_lines(stub, tmp_path, merge, lines):
    """Print the auto-merge step's lines after the release PR, as the caller's step did."""
    script(stub, [answer(PR_OUTPUTS, merge)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        header(),
        f"Release pull request #628 ({BRANCH} => main)",
        *lines,
    ]


WRITER_PULL = {
    "headBranchName": "release-please--branches--main--components--regent-sdk",
    "baseBranchName": "main",
    "number": 55,
    "title": "chore(main): release 0.10.1",
    "body": ":robot: I have created a release *beep* *boop*",
    "files": [],
    "labels": ["autorelease: pending"],
}
WRITER_UNCHANGED = {
    "releases_created": "false",
    "paths_released": "[]",
    "prs_created": "false",
    "pr": json.dumps(WRITER_PULL),
    "prs": json.dumps([WRITER_PULL]),
}
WRITER_MERGED_RECOVERED = {
    "number": 55,
    "result": "merged",
    "failed_attempts": 0,
    "recovered": True,
}


@pytest.mark.parametrize(
    ("merge", "lines"),
    [
        (WRITER_MERGED_RECOVERED, ["auto-merging release PR #55"]),
        (
            {
                **WRITER_MERGED_RECOVERED,
                "result": "already_merged",
                "failed_attempts": 1,
            },
            [
                "auto-merging release PR #55",
                "merge not ready (attempt 1); retrying in 5s...",
                f"! Pull request {REPOSITORY}#55 was already merged",
            ],
        ),
    ],
)
def test_recovered_merge_after_lost_outputs_keeps_the_outputs(
    stub, tmp_path, merge, lines
):
    """Accept the writer's recovered merge when the retry's release-please run reported no PR.

    The answer is the one the writer returns after a lost outputs save (its
    ``test_lost_outputs_save_merges_the_stored_release_pr_on_the_retry``): the second run's
    outputs with ``prs_created`` false, and the merge of the first run's PR marked recovered.
    """
    script(stub, [answer(WRITER_UNCHANGED, merge)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [header(), *lines]
    assert heredoc_outputs(env) == WRITER_UNCHANGED
    assert len(calls(stub, RELEASE_PATH)) == 1


@pytest.mark.parametrize(
    ("outputs", "merge", "problem"),
    [
        ({"bad\nname": "x"}, None, "invalid release-please output"),
        ({"name=value": "x"}, None, "invalid release-please output"),
        ({"releases_created": True}, None, "invalid release-please output"),
        ({f"o{n}": "x" for n in range(201)}, None, "invalid release-please outputs"),
        ({**PR_OUTPUTS, "pr": "{"}, None, "invalid pr"),
        (
            {**PR_OUTPUTS, "pr": json.dumps({**PULL, "number": True})},
            None,
            "invalid number",
        ),
        (
            {
                **PR_OUTPUTS,
                "pr": json.dumps({**PULL, "headBranchName": "a\n::warning::x"}),
            },
            None,
            "invalid headBranchName",
        ),
        ({**RELEASE_OUTPUTS, "paths_released": "."}, None, "invalid paths_released"),
        (
            {
                **RELEASE_OUTPUTS,
                "html_url": "https://github.com/NVIDIA-NeMo/RL/releases/1",
            },
            None,
            "invalid GitHub release",
        ),
        (
            {**RELEASE_OUTPUTS, "tag_name": "v1\n::warning::x"},
            None,
            "invalid GitHub release",
        ),
        (
            PR_OUTPUTS,
            {"number": 1, "result": "merged", "failed_attempts": 0},
            "invalid number",
        ),
        (
            PR_OUTPUTS,
            {"number": 628, "result": "closed", "failed_attempts": 0},
            "invalid result",
        ),
        (
            PR_OUTPUTS,
            {"number": 628, "result": "merged", "failed_attempts": True},
            "invalid failed_attempts",
        ),
        (
            {**PR_OUTPUTS, "prs_created": "false"},
            {"number": 628, "result": "merged", "failed_attempts": 0},
            "did not report",
        ),
        (
            {**PR_OUTPUTS, "prs_created": "false"},
            {
                "number": 628,
                "result": "merged",
                "failed_attempts": 0,
                "recovered": False,
            },
            "did not report",
        ),
        (
            {**PR_OUTPUTS, "prs_created": "false"},
            {
                "number": 628,
                "result": "merged",
                "failed_attempts": 0,
                "recovered": "true",
            },
            "invalid recovered",
        ),
        (
            {**PR_OUTPUTS, "prs_created": "false"},
            {
                "number": True,
                "result": "merged",
                "failed_attempts": 0,
                "recovered": True,
            },
            "invalid number",
        ),
        (
            {**PR_OUTPUTS, "prs_created": "false"},
            {
                "number": 628,
                "result": "closed",
                "failed_attempts": 0,
                "recovered": True,
            },
            "invalid result",
        ),
        (
            PR_OUTPUTS,
            {"number": 1, "result": "merged", "failed_attempts": 0, "recovered": True},
            "invalid number",
        ),
    ],
)
def test_invalid_answer_fails_without_outputs(stub, tmp_path, outputs, merge, problem):
    """Fail on outputs, releases or merges that are malformed or name another target."""
    script(stub, [answer(outputs, merge)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert heredoc_outputs(env) == {}


def test_missing_run_fails_without_outputs(stub, tmp_path):
    """Fail on an answer that holds no release-please run."""
    script(stub, [answer(PR_OUTPUTS, release_please=None)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        "::error::The release writer returned no release-please run."
    ]
    assert heredoc_outputs(env) == {}


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        (
            "release_please_failed",
            "release-please failed: Resource not accessible by personal access token",
        ),
        ("merge_failed", "failed to auto-merge release PR #628"),
    ],
)
def test_refusal_prints_todays_error_once(stub, tmp_path, reason, message):
    """Fail at once with the action's or the merge step's error text, as today."""
    refusal = {
        "error": "refused",
        "reason": reason,
        "request_id": REQUEST_ID,
        "message": message,
    }
    script(stub, [(409, refusal), answer(PR_OUTPUTS)])
    env = runner_environment(stub, tmp_path)
    result = release_please(env)
    assert result.returncode == 1
    assert len(calls(stub, RELEASE_PATH)) == 1
    assert unmasked(result.stdout) == [
        "The release writer refused the request: HTTP 409 error=refused "
        f"reason={reason} request_id={REQUEST_ID}.",
        f"::error::{message}",
    ]


def test_missing_url_stops_before_any_request(stub, tmp_path):
    """Refuse an empty secret before requesting a token."""
    env = merged(runner_environment(stub, tmp_path), {"OIDC_EXCHANGE_URL": ""})
    result = release_please(env)
    assert result.returncode == 1
    assert (
        result.stdout == "::error::url is empty. Pass the OIDC_EXCHANGE_URL secret.\n"
    )
    assert stub.requests == []


def test_release_workflow_keeps_its_trigger_and_environment_without_a_credential():
    """Run on pushes to main in the main environment with read access and an OIDC token only."""
    workflow = yaml.load(WORKFLOW_PATH.read_text(), Loader=yaml.BaseLoader)
    assert workflow["on"] == {"push": {"branches": ["main"]}}
    assert workflow["name"] == "release-please"
    assert workflow["permissions"] == {"contents": "read", "id-token": "write"}
    assert set(workflow["jobs"]) == {"release-please"}
    job = workflow["jobs"]["release-please"]
    assert job["if"] == "github.repository_owner == 'NVIDIA-NeMo'"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["environment"] == {"name": "main", "deployment": "false"}
    assert "permissions" not in job
    (step,) = job["steps"]
    assert step["id"] == "release"
    assert step["uses"] == "$/.github/actions/release-writer/release-please"
    assert step["with"] == {"url": "${{ secrets.OIDC_EXCHANGE_URL }}"}
    text = WORKFLOW_PATH.read_text()
    for retired in (
        "release-please-action@",
        "secrets.PAT",
        " token:",
        "contents: write",
        "pull-requests:",
    ):
        assert retired not in text, retired


@pytest.mark.parametrize(
    ("action", "operation", "outputs"),
    [
        ("push-files", "push-files", {"result", "commit"}),
        ("release-please", "release-please", ROOT_OUTPUTS),
    ],
)
def test_composite_actions_run_the_client_with_only_the_url(action, operation, outputs):
    """Pass only the exchange URL to the client and expose every output it sets."""
    spec = yaml.load(
        (ACTIONS / action / "action.yml").read_text(), Loader=yaml.BaseLoader
    )
    assert spec["inputs"] == {
        "url": {
            "description": spec["inputs"]["url"]["description"],
            "required": "true",
        }
    }
    assert set(spec["outputs"]) == outputs
    (step,) = spec["runs"]["steps"]
    assert step["env"] == {"OIDC_EXCHANGE_URL": "${{ inputs.url }}"}
    assert step["run"] == (
        f'python3 -I "$GITHUB_ACTION_PATH/../release_writer.py" {operation}'
    )
    for name, output in spec["outputs"].items():
        assert output["value"] == f"${{{{ steps.{step['id']}.outputs.{name} }}}}"
