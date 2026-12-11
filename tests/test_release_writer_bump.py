# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer version bump against local OIDC and release writer stubs."""

import json

import pytest

from release_writer_stub import (
    OIDC_PATH,
    RELEASE_PATH,
    REPOSITORY,
    REQUEST_ID,
    assert_nothing_leaks,
    calls,
    id_token,
    load_client,
    merged,
    outputs,
    run,
    runner_environment,
    script,
    step_summary,
    unmasked,
)

CLIENT = load_client()
BUMP = CLIENT.OPERATIONS["version-bump"]
RELEASE_SHA = "a" * 40
COMMIT = "c" * 40
LANDED = "d" * 40
PULL_URL = f"https://github.com/{REPOSITORY}/pull/4250"
TEMP_BRANCH = "deploy-release/0b6f7e3c-5d2a-4f0e-9a51-6c2c1d7e8f90"
PR_LINE = f"Version bump pull request: {PULL_URL}"
HEADER = f"The release writer completed the version bump (request_id={REQUEST_ID})."


def answer(**fields):
    """Build the writer's 200 reply for a live bump that landed by fast-forward."""
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "run_id": 123,
        "run_attempt": 1,
        "resumed": False,
        "plan": {
            "release_sha": RELEASE_SHA,
            "bump_branch": "main",
            "release_version": "0.12.1",
            "next_version": "0.12.2",
            "temp_branch": TEMP_BRANCH,
        },
        "bump": {
            "commit": COMMIT,
            "pull_request": {"number": 4250, "url": PULL_URL},
            "landed": "fast_forward",
            "landed_commit": COMMIT,
        },
    }
    body.update(fields)
    return (200, body)


def plan_with(**fields):
    """Return the default plan with selected fields replaced."""
    return {**answer()[1]["plan"], **fields}


def bump_with(**fields):
    """Return the default bump result with selected fields replaced."""
    return {**answer()[1]["bump"], **fields}


def planned(**fields):
    """Build the writer's 200 reply for a dry run."""
    _, body = answer(state="planned", **fields)
    del body["bump"]
    return (200, body)


def environment(stub, tmp_path, **overrides):
    """Build the version bump step environment; ``None`` removes a variable."""
    env = {
        **runner_environment(stub, tmp_path),
        "RELEASE_REF": RELEASE_SHA,
        "VERSION_BUMP_BRANCH": "main",
        "DRY_RUN": "false",
        "LIBRARY_NAME": "NeMo Run",
        "PACKAGING": "setuptools",
        "BUMP_TARGETS": "",
        "PYTHON_PACKAGE": "nemo_run",
        "HAS_SRC_DIR": "false",
        "ROOT_DIR": "./",
        "RELEASE_BRANCH_PATTERN": "[rv][0-9].[0-9].[0-9]",
    }
    return merged(env, overrides)


def bump(env):
    """Run the action script as the version bump composite step does."""
    return run(env, "version-bump")


def live_outputs(**overrides):
    """Return the step outputs of a live bump that landed by fast-forward."""
    values = {
        "release-version": "0.12.1",
        "next-version": "0.12.2",
        "bump-branch": "main",
        "commit": COMMIT,
        "pull-request-number": "4250",
        "pull-request-url": PULL_URL,
        "landed": "fast_forward",
        "landed-commit": COMMIT,
    }
    values.update(overrides)
    return values


def test_live_bump_sends_the_settings_and_prints_todays_lines(stub, tmp_path):
    """Send the typed body to the fixed audience, then print and publish the bump."""
    script(stub, [answer()])
    env = environment(stub, tmp_path)
    result = bump(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert unmasked(result.stdout) == [
        HEADER,
        "release-version=0.12.1",
        "next-version=0.12.2",
        PR_LINE,
        f"The version bump landed on main at {COMMIT} (fast-forward).",
    ]
    assert outputs(env) == live_outputs()
    assert step_summary(env) == [PR_LINE]
    (oidc,) = calls(stub, OIDC_PATH)
    assert oidc.query["audience"] == ["nvidia-nemo-release-writer"]
    (release,) = calls(stub, RELEASE_PATH)
    assert release.headers.get_all("Content-Length") == [str(len(release.body))]
    assert json.loads(release.body) == {
        "id_token": id_token(0),
        "operation": "version_bump",
        "inputs": {
            "release_ref": RELEASE_SHA,
            "version_bump_branch": "main",
            "dry_run": False,
        },
        "settings": {
            "library_name": "NeMo Run",
            "packaging": "setuptools",
            "bump_targets": [{"python_package": "nemo_run", "src_dir": ""}],
            "root_dir": "./",
            "release_branch_pattern": "[rv][0-9].[0-9].[0-9]",
        },
    }
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("landed", "described"),
    [("merge", "merge commit"), ("up_to_date", "already up to date")],
)
def test_other_landings_name_how_the_bump_landed(stub, tmp_path, landed, described):
    """Report a merge landing, or a branch that already held the bump commit."""
    script(stub, [answer(bump=bump_with(landed=landed, landed_commit=LANDED))])
    env = environment(stub, tmp_path)
    result = bump(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[-1] == (
        f"The version bump landed on main at {LANDED} ({described})."
    )
    assert outputs(env) == live_outputs(landed=landed, **{"landed-commit": LANDED})


def test_reviewed_bump_leaves_the_pull_request_open(stub, tmp_path):
    """A bump left for review prints its PR and no landing line."""
    reply = answer(
        resumed=True,
        bump=bump_with(landed=None, landed_commit=None),
        plan=plan_with(temp_branch="release-bump/0b6f7e3c-5d2a-4f0e-9a51-6c2c1d7e8f90"),
    )
    script(stub, [reply])
    env = environment(stub, tmp_path)
    result = bump(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"{HEADER} It resumed this run's earlier request.",
        "release-version=0.12.1",
        "next-version=0.12.2",
        PR_LINE,
    ]
    assert outputs(env) == live_outputs(landed="", **{"landed-commit": ""})


def test_dry_run_prints_the_planned_versions_only(stub, tmp_path):
    """A dry run asks for the plan and sets only the version outputs."""
    script(stub, [planned()])
    env = environment(stub, tmp_path, DRY_RUN="true")
    result = bump(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"The release writer planned the version bump (request_id={REQUEST_ID}).",
        "release-version=0.12.1",
        "next-version=0.12.2",
    ]
    empty = dict.fromkeys(
        (
            "commit",
            "pull-request-number",
            "pull-request-url",
            "landed",
            "landed-commit",
        ),
        "",
    )
    assert outputs(env) == live_outputs(**empty)
    assert step_summary(env) == []
    assert json.loads(calls(stub, RELEASE_PATH)[0].body)["inputs"]["dry_run"] is True


@pytest.mark.parametrize(
    ("overrides", "targets"),
    [
        (
            {"HAS_SRC_DIR": "true", "PYTHON_PACKAGE": "megatron.bridge"},
            [{"python_package": "megatron.bridge", "src_dir": "src/"}],
        ),
        (
            {
                "BUMP_TARGETS": json.dumps(
                    [
                        {"python-package": "nemo_rl", "src-dir": ""},
                        {"python-package": "penguin", "src-dir": "3rdparty/", "x": 1},
                    ]
                ),
                "PYTHON_PACKAGE": "ignored",
                "HAS_SRC_DIR": "true",
            },
            [
                {"python_package": "nemo_rl", "src_dir": ""},
                {"python_package": "penguin", "src_dir": "3rdparty/"},
            ],
        ),
    ],
)
def test_bump_targets_resolve_like_the_template(stub, tmp_path, overrides, targets):
    """Send bump-targets when set, otherwise one target from python-package."""
    script(stub, [answer()])
    env = environment(stub, tmp_path, **overrides)
    assert bump(env).returncode == 0
    body = json.loads(calls(stub, RELEASE_PATH)[0].body)
    assert body["settings"]["bump_targets"] == targets


@pytest.mark.parametrize(
    "targets",
    [
        "not json",
        "[]",
        "{}",
        '[{"python-package": "nemo_run"}]',
        '[{"python-package": 1, "src-dir": ""}]',
        '["nemo_run"]',
    ],
)
def test_invalid_bump_targets_stop_before_any_request(stub, tmp_path, targets):
    """Refuse bump-targets the template could not resolve."""
    env = environment(stub, tmp_path, BUMP_TARGETS=targets)
    result = bump(env)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::bump-targets must be a JSON array of objects with python-package "
        "and src-dir strings.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize(
    ("variable", "value"), [("DRY_RUN", "yes"), ("HAS_SRC_DIR", "")]
)
def test_boolean_inputs_must_be_true_or_false(stub, tmp_path, variable, value):
    """Refuse an ambiguous boolean before any request."""
    env = environment(stub, tmp_path, **{variable: value})
    result = bump(env)
    assert result.returncode == 1
    name = variable.lower().replace("_", "-")
    assert result.stdout == f"::error::{name} must be true or false.\n"
    assert stub.requests == []


@pytest.mark.parametrize("requested", ["pull-request/42", "42/merge", "42/head"])
def test_pull_request_derived_branch_falls_back_with_todays_warning(
    stub, tmp_path, requested
):
    """Repeat the template's warning when the writer bumps the default branch instead."""
    script(stub, [planned()])
    env = environment(stub, tmp_path, DRY_RUN="true", VERSION_BUMP_BRANCH=requested)
    result = bump(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1] == (
        f"::warning::version-bump-branch resolved to PR-derived ref '{requested}'; "
        "falling back to default branch 'main'."
    )
    assert outputs(env)["bump-branch"] == "main"


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"plan": plan_with(release_sha="b" * 40)}, "another release_ref"),
        ({"plan": plan_with(bump_branch="r0.12.0")}, "another branch"),
        ({"plan": plan_with(bump_branch="main\n::warning::x")}, "bump_branch"),
        ({"plan": plan_with(release_version="")}, "release_version"),
        ({"plan": plan_with(next_version="0.12.2\r")}, "next_version"),
        ({"plan": plan_with(temp_branch="deploy release")}, "temp_branch"),
        ({"plan": None}, "no plan"),
        ({"bump": None}, "no version bump"),
        ({"bump": bump_with(commit="c" * 39)}, "commit"),
        ({"bump": bump_with(pull_request=None)}, "pull request"),
        (
            {"bump": bump_with(pull_request={"number": 4250, "url": PULL_URL + "0"})},
            "pull request URL",
        ),
        ({"bump": bump_with(landed="rebase")}, "landed"),
        ({"bump": bump_with(landed_commit=None)}, "landed_commit"),
        ({"bump": bump_with(landed=None)}, "landed_commit"),
    ],
)
def test_invalid_answer_fails_without_outputs(stub, tmp_path, fields, problem):
    """Fail on any answer that does not match the request or could inject a log line."""
    script(stub, [answer(**fields)])
    env = environment(stub, tmp_path)
    result = bump(env)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert outputs(env) == {}
    assert step_summary(env) == []


def test_refusal_prints_the_templates_message(stub, tmp_path):
    """Print the writer's template text once, without retrying."""
    message = "version-bump-branch must be a valid branch name."
    refusal = {
        "error": "refused",
        "reason": "invalid_bump_branch",
        "request_id": REQUEST_ID,
        "message": message,
    }
    script(stub, [(409, refusal), answer()])
    env = environment(stub, tmp_path, VERSION_BUMP_BRANCH="-x")
    result = bump(env)
    assert result.returncode == 1
    assert len(calls(stub, RELEASE_PATH)) == 1
    assert unmasked(result.stdout) == [
        "The release writer refused the request: HTTP 409 error=refused "
        f"reason=invalid_bump_branch request_id={REQUEST_ID}.",
        f"::error::{message}",
    ]
    assert outputs(env) == {}


def test_retries_name_the_version_bump(in_process, tmp_path, capsys):
    """Re-post on 202 with a fresh token and name the bump while waiting."""
    script(in_process, [(202, {"state": "in_progress", "request_id": "r1"}), answer()])
    env = environment(in_process, tmp_path)
    delays = []
    errors = CLIENT.run_operation(
        BUMP, env, sleep=delays.append, clock=lambda: sum(delays)
    )
    assert errors == ()
    assert delays == [2]
    assert unmasked(capsys.readouterr().out)[0] == (
        "The release writer is still working on this version bump "
        "(HTTP 202 request_id=r1); asking again in 2 s."
    )
    posts = calls(in_process, RELEASE_PATH)
    assert [json.loads(post.body)["id_token"] for post in posts] == [
        id_token(0),
        id_token(1),
    ]


def test_gives_up_pointing_at_a_rerun_of_the_bump(in_process, tmp_path):
    """Stop before ten minutes and point at a re-run, which resumes the same bump."""
    script(in_process, [(503, {"error": "unavailable"})] * 40)
    env = environment(in_process, tmp_path)
    delays = []
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.run_operation(BUMP, env, sleep=delays.append, clock=lambda: sum(delays))
    assert str(failure.value).endswith(
        "Re-run the job to resume the same version bump."
    )
    assert outputs(env) == {}
