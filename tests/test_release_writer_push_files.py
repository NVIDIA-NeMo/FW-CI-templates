# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer push of staged files against a real checkout and local stubs."""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from release_writer_stub import (
    RELEASE_PATH,
    REPOSITORY,
    REQUEST_ID,
    SCRIPT,
    assert_nothing_leaks,
    calls,
    id_token,
    merged,
    outputs,
    runner_environment,
    script,
    unmasked,
)

BINARY = bytes(range(256)) + b"\r\n\x00tail"
GIT_IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
ACTION = Path(__file__).resolve().parents[1] / (
    ".github/actions/release-writer/push-files/action.yml"
)
TARGET = "NVIDIA-NeMo/.github"
SPACED = "discussions/my post/index.md"
EXPLICIT_DEFAULTS = {
    "DIRECTORY": ".",
    "BY_REFERENCE": "false",
    "REPOSITORY": REPOSITORY,
    "BRANCH": "",
}


def git(repo, *arguments):
    """Run git in the test checkout and return its standard output."""
    return subprocess.run(
        ["git", *GIT_IDENTITY, *arguments],
        cwd=repo,
        capture_output=True,
        check=True,
    ).stdout


@pytest.fixture
def checkout(tmp_path):
    """Create a checkout with one commit of a text file, a file to delete and a script."""
    repo = tmp_path / "checkout"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "profile").mkdir()
    (repo / "profile/README.md").write_text("old\n")
    (repo / "rotation").mkdir()
    (repo / "rotation/stale.json").write_text("{}\n")
    (repo / "run.sh").write_text("#!/bin/sh\n")
    (repo / "run.sh").chmod(0o755)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "initial")
    return repo


def head(repo):
    """Return the checkout's commit."""
    return git(repo, "rev-parse", "HEAD").decode().strip()


def stage_render(repo):
    """Modify, add and delete files as a render does, then stage them like the workflow."""
    (repo / "profile/README.md").write_text("new\n")
    (repo / "profile/catalog.bin").write_bytes(BINARY)
    (repo / "rotation/stale.json").unlink()
    git(repo, "add", "profile", "rotation")


def answer(repo, **push):
    """Build the writer's 200 reply for a push of the staged render."""
    fields = {
        "result": "pushed",
        "commit": "c" * 40,
        "base_sha": head(repo),
        "rebased": False,
        "files": ["profile/README.md", "profile/catalog.bin", "rotation/stale.json"],
    }
    fields.update(push)
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "run_id": 123,
        "run_attempt": 1,
        "resumed": True,
        "plan": {"branch": "main"},
        "push": fields,
    }
    return (200, body)


def environment(stub, tmp_path, **overrides):
    """Build the push step environment; ``None`` removes a variable."""
    return merged(runner_environment(stub, tmp_path), overrides)


def push(env, repo):
    """Run the action script in the checkout, as the composite step does."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "push-files"],
        env=env,
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_push_sends_the_staged_bytes_and_prints_the_pushed_commit(
    stub, tmp_path, checkout
):
    """Send exact staged bytes, null for a deletion, and the commit they build on."""
    stage_render(checkout)
    script(stub, [answer(checkout)])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert unmasked(result.stdout) == [
        f"The release writer completed the push (request_id={REQUEST_ID}).",
        f"Pushed {'c' * 40} to main.",
    ]
    assert outputs(env) == {"result": "pushed", "commit": "c" * 40}
    (request,) = calls(stub, RELEASE_PATH)
    assert json.loads(request.body) == {
        "id_token": id_token(0),
        "operation": "push_files",
        "inputs": {"dry_run": False},
        "settings": {
            "base_sha": head(checkout),
            "files": [
                {
                    "path": "profile/README.md",
                    "content": base64.b64encode(b"new\n").decode(),
                },
                {
                    "path": "profile/catalog.bin",
                    "content": base64.b64encode(BINARY).decode(),
                },
                {"path": "rotation/stale.json", "content": None},
            ],
        },
    }
    assert_nothing_leaks(result.stdout, env)


def test_push_sends_the_staged_content_not_the_working_tree(stub, tmp_path, checkout):
    """Send what git commit would record, even when the file changed after staging."""
    (checkout / "profile/README.md").write_text("staged\n")
    git(checkout, "add", "profile")
    (checkout / "profile/README.md").write_text("unstaged\n")
    script(stub, [answer(checkout, files=["profile/README.md"])])
    assert push(environment(stub, tmp_path), checkout).returncode == 0
    (request,) = calls(stub, RELEASE_PATH)
    (staged,) = json.loads(request.body)["settings"]["files"]
    assert base64.b64decode(staged["content"]) == b"staged\n"


def test_nothing_staged_sends_no_request(stub, tmp_path, checkout):
    """Print git's no-op line and set the unchanged outputs without any request."""
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert result.stdout == "No changes to commit\n"
    assert outputs(env) == {"result": "unchanged", "commit": ""}
    assert stub.requests == []


def test_rebased_push_says_so(stub, tmp_path, checkout):
    """Name the rebase the writer made before the push succeeded."""
    stage_render(checkout)
    script(stub, [answer(checkout, rebased=True)])
    result = push(environment(stub, tmp_path), checkout)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1] == (
        f"Pushed {'c' * 40} to main. It rebased onto main first."
    )


@pytest.mark.parametrize(
    ("fields", "line", "commit"),
    [
        ({"result": "up_to_date"}, "Everything up-to-date", "c" * 40),
        (
            {"result": "unchanged", "commit": None, "files": []},
            "No changes to commit",
            "",
        ),
    ],
)
def test_no_op_pushes_print_gits_lines(stub, tmp_path, checkout, fields, line, commit):
    """Print git's lines when the branch already held the change or nothing differed."""
    stage_render(checkout)
    script(stub, [answer(checkout, **fields)])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1:] == [line]
    assert outputs(env) == {"result": fields["result"], "commit": commit}


def drop_exec_bit(repo):
    """Change a tracked executable's mode."""
    (repo / "run.sh").chmod(0o644)


def add_executable(repo):
    """Add a new executable file."""
    (repo / "profile/new.sh").write_text("x")
    (repo / "profile/new.sh").chmod(0o755)


def add_symlink(repo):
    """Add a new symbolic link."""
    os.symlink("README.md", repo / "profile/link.md")


def replace_with_symlink(repo):
    """Turn a tracked regular file into a symbolic link."""
    (repo / "profile/README.md").unlink()
    os.symlink("../run.sh", repo / "profile/README.md")


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (drop_exec_bit, "mode the release writer keeps"),
        (add_executable, "mode the release writer keeps"),
        (add_symlink, "mode the release writer keeps"),
        (replace_with_symlink, "staged as T"),
    ],
)
def test_changes_the_writer_cannot_reproduce_stop_before_any_request(
    stub, tmp_path, checkout, change, problem
):
    """Refuse a mode change, an executable or link, or a type change before any request."""
    change(checkout)
    git(checkout, "add", "-A")
    result = push(environment(stub, tmp_path), checkout)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::")
    assert problem in error
    assert stub.requests == []


def test_outside_a_checkout_stops_before_any_request(stub, tmp_path):
    """Fail naming the checkout when the step runs outside one."""
    empty = tmp_path / "empty"
    empty.mkdir()
    result = push(environment(stub, tmp_path), empty)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::git rev-parse failed; run this action in the job's checkout.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"base_sha": "d" * 40}, "invalid base_sha"),
        ({"files": ["profile/other.md"]}, "invalid files"),
        ({"files": ["profile/README.md", "profile/README.md"]}, "invalid files"),
        ({"result": "merged"}, "invalid result"),
        ({"commit": None}, "invalid commit"),
        ({"commit": "c" * 40 + "\n::warning::x"}, "invalid commit"),
        ({"result": "unchanged"}, "invalid commit"),
        ({"result": "up_to_date", "rebased": True}, "invalid rebased"),
        ({"rebased": "yes"}, "invalid rebased"),
    ],
)
def test_invalid_answer_fails_without_outputs(
    stub, tmp_path, checkout, fields, problem
):
    """Fail on an answer for another base commit or other files, or one that could inject."""
    stage_render(checkout)
    script(stub, [answer(checkout, **fields)])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer returned ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert outputs(env) == {}


def test_invalid_plan_fails_without_outputs(stub, tmp_path, checkout):
    """Fail on an answer without the branch it pushed to."""
    stage_render(checkout)
    status, body = answer(checkout)
    script(stub, [(status, {**body, "plan": {"branch": "main\n::warning::x"}})])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        "::error::The release writer returned an invalid branch."
    ]
    assert outputs(env) == {}


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        ("rebase_conflict", "Rebasing onto main conflicts in profile/README.md."),
        ("push_rejected", "Push failed after 3 attempts"),
    ],
)
def test_refused_push_prints_the_writers_message_once(
    stub, tmp_path, checkout, reason, message
):
    """Fail at once with the writer's message, as today's failed rebase or push did."""
    stage_render(checkout)
    refusal = {
        "error": "refused",
        "reason": reason,
        "request_id": REQUEST_ID,
        "message": message,
    }
    script(stub, [(409, refusal), answer(checkout)])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 1
    assert len(calls(stub, RELEASE_PATH)) == 1
    assert unmasked(result.stdout) == [
        "The release writer refused the request: HTTP 409 error=refused "
        f"reason={reason} request_id={REQUEST_ID}.",
        f"::error::{message}",
    ]
    assert outputs(env) == {}


def todays_request(repo):
    """Serialize the staged render's request exactly as the client always has."""
    body = {
        "id_token": id_token(0),
        "operation": "push_files",
        "inputs": {"dry_run": False},
        "settings": {
            "base_sha": head(repo),
            "files": [
                {
                    "path": "profile/README.md",
                    "content": base64.b64encode(b"new\n").decode(),
                },
                {
                    "path": "profile/catalog.bin",
                    "content": base64.b64encode(BINARY).decode(),
                },
                {"path": "rotation/stale.json", "content": None},
            ],
        },
    }
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()


@pytest.mark.parametrize("inputs", [{}, EXPLICIT_DEFAULTS])
def test_default_inputs_send_todays_bytes_and_print_todays_lines(
    stub, tmp_path, checkout, inputs
):
    """Keep the request bytes, lines and outputs of a push without the new inputs."""
    stage_render(checkout)
    script(stub, [answer(checkout)])
    env = environment(stub, tmp_path, **inputs)
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"The release writer completed the push (request_id={REQUEST_ID}).",
        f"Pushed {'c' * 40} to main.",
    ]
    assert outputs(env) == {"result": "pushed", "commit": "c" * 40}
    (request,) = calls(stub, RELEASE_PATH)
    assert request.body == todays_request(checkout)


def test_default_inputs_accept_an_answer_naming_this_run_and_the_planned_branch(
    stub, tmp_path, checkout
):
    """Accept the push target a newer writer reports when it is this run's own."""
    stage_render(checkout)
    script(stub, [answer(checkout, repository=REPOSITORY, branch="main")])
    env = environment(stub, tmp_path)
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1:] == [f"Pushed {'c' * 40} to main."]


def test_directory_reads_the_named_working_tree(stub, tmp_path, checkout):
    """Read the commit and staged changes of a working tree below the workspace."""
    stage_render(checkout)
    script(stub, [answer(checkout)])
    env = environment(stub, tmp_path, DIRECTORY=checkout.name)
    result = push(env, tmp_path)
    assert result.returncode == 0, result.stdout
    (request,) = calls(stub, RELEASE_PATH)
    assert request.body == todays_request(checkout)


def test_directory_must_exist(stub, tmp_path, checkout):
    """Refuse a directory that does not exist before any request."""
    env = environment(stub, tmp_path, DIRECTORY="missing")
    result = push(env, tmp_path)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::directory must name a git working tree in the workspace.\n"
    )
    assert stub.requests == []


def staged_blob(repo, path):
    """Return the blob ID git staged for a path."""
    return git(repo, "rev-parse", f":{path}").decode().strip()


def stage_many(repo, count):
    """Stage a spaced path, a modification, a deletion and ``count`` new files."""
    (repo / "discussions/my post").mkdir(parents=True)
    (repo / SPACED).write_text("# Post\n")
    (repo / "profile/README.md").write_text("new\n")
    (repo / "rotation/stale.json").unlink()
    for number in range(count):
        (repo / f"discussions/post {number:04}.md").write_text(f"{number}\n")
    git(repo, "add", "-A", "discussions", "profile", "rotation")


def test_by_reference_sends_staged_blob_ids_for_more_than_a_hundred_files(
    stub, tmp_path, checkout
):
    """Name each added or modified file by its staged blob, deletions by null content."""
    stage_many(checkout, 150)
    referenced = [SPACED, "profile/README.md"] + [
        f"discussions/post {number:04}.md" for number in range(150)
    ]
    paths = referenced + ["rotation/stale.json"]
    script(stub, [answer(checkout, files=paths)])
    env = environment(stub, tmp_path, BY_REFERENCE="true")
    result = push(env, checkout)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[1:] == [f"Pushed {'c' * 40} to main."]
    (request,) = calls(stub, RELEASE_PATH)
    files = json.loads(request.body)["settings"]["files"]
    assert len(files) == 153
    assert {entry["path"]: entry for entry in files} == {
        **{
            path: {"path": path, "blob": staged_blob(checkout, path)}
            for path in referenced
        },
        "rotation/stale.json": {"path": "rotation/stale.json", "content": None},
    }
    assert_nothing_leaks(result.stdout, env)


def test_paths_with_spaces_are_sent_by_content(stub, tmp_path, checkout):
    """Send a path with spaces as git staged it when sending bytes."""
    (checkout / "discussions/my post").mkdir(parents=True)
    (checkout / SPACED).write_text("# Post\n")
    git(checkout, "add", "discussions")
    script(stub, [answer(checkout, files=[SPACED])])
    result = push(environment(stub, tmp_path), checkout)
    assert result.returncode == 0, result.stdout
    (request,) = calls(stub, RELEASE_PATH)
    assert json.loads(request.body)["settings"]["files"] == [
        {"path": SPACED, "content": base64.b64encode(b"# Post\n").decode()}
    ]


def stage_new_files(repo, count):
    """Stage ``count`` new files."""
    (repo / "many").mkdir()
    for number in range(count):
        (repo / f"many/{number:04}.md").write_text(f"{number}\n")
    git(repo, "add", "many")


@pytest.mark.parametrize(
    ("by_reference", "count", "limit"),
    [("false", 101, 100), ("true", 1001, 1000)],
)
def test_too_many_staged_files_stop_before_any_request(
    stub, tmp_path, checkout, by_reference, count, limit
):
    """Keep at most 100 files by content and at most 1000 by reference."""
    stage_new_files(checkout, count)
    env = environment(stub, tmp_path, BY_REFERENCE=by_reference)
    result = push(env, checkout)
    assert result.returncode == 1
    assert result.stdout == (
        f"::error::More than {limit} files are staged; the release writer pushes at "
        "most that many.\n"
    )
    assert stub.requests == []


def test_by_reference_sends_a_thousand_files(stub, tmp_path, checkout):
    """Send exactly the by-reference limit of files."""
    stage_new_files(checkout, 1000)
    paths = [f"many/{number:04}.md" for number in range(1000)]
    script(stub, [answer(checkout, files=paths)])
    result = push(environment(stub, tmp_path, BY_REFERENCE="true"), checkout)
    assert result.returncode == 0, result.stdout
    (request,) = calls(stub, RELEASE_PATH)
    files = json.loads(request.body)["settings"]["files"]
    assert [entry["path"] for entry in files] == paths
    assert all(set(entry) == {"path", "blob"} for entry in files)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (drop_exec_bit, "mode the release writer keeps"),
        (add_executable, "mode the release writer keeps"),
        (add_symlink, "mode the release writer keeps"),
        (replace_with_symlink, "staged as T"),
    ],
)
def test_by_reference_keeps_todays_refusals(stub, tmp_path, checkout, change, problem):
    """Refuse the same mode changes, links and type changes when sending blob IDs."""
    change(checkout)
    git(checkout, "add", "-A")
    result = push(environment(stub, tmp_path, BY_REFERENCE="true"), checkout)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert problem in error
    assert stub.requests == []


@pytest.mark.parametrize("planned", ["main", "discussions"])
def test_cross_repository_push_from_a_clone_names_its_target(
    stub, tmp_path, checkout, planned
):
    """Accept the push the inputs name and print its repository and branch."""
    stage_many(checkout, 0)
    paths = [SPACED, "profile/README.md", "rotation/stale.json"]
    status, body = answer(
        checkout, files=paths, repository=TARGET, branch="discussions", rebased=True
    )
    script(stub, [(status, {**body, "plan": {"branch": planned}})])
    env = environment(
        stub,
        tmp_path,
        DIRECTORY=checkout.name,
        BY_REFERENCE="true",
        REPOSITORY=TARGET,
        BRANCH="discussions",
    )
    result = push(env, tmp_path)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"The release writer completed the push (request_id={REQUEST_ID}).",
        f"Pushed {'c' * 40} to discussions in {TARGET}. "
        "It rebased onto discussions first.",
    ]
    assert outputs(env) == {"result": "pushed", "commit": "c" * 40}
    (request,) = calls(stub, RELEASE_PATH)
    sent = json.loads(request.body)
    assert set(sent["settings"]) == {"base_sha", "files"}
    assert sent["settings"]["base_sha"] == head(checkout)


TARGET_INPUTS = {"REPOSITORY": TARGET, "BRANCH": "discussions"}


@pytest.mark.parametrize(
    ("inputs", "target", "problem"),
    [
        (TARGET_INPUTS, {"branch": "discussions"}, "repository"),
        (
            TARGET_INPUTS,
            {"repository": REPOSITORY, "branch": "discussions"},
            "repository",
        ),
        (
            TARGET_INPUTS,
            {"repository": TARGET.lower(), "branch": "discussions"},
            "repository",
        ),
        (TARGET_INPUTS, {"repository": TARGET}, "branch"),
        (TARGET_INPUTS, {"repository": TARGET, "branch": "main"}, "branch"),
        ({"BRANCH": "main"}, {"repository": REPOSITORY}, "branch"),
        ({"REPOSITORY": TARGET}, {"repository": TARGET, "branch": "other"}, "branch"),
        ({}, {"repository": TARGET}, "repository"),
        ({}, {"repository": REPOSITORY, "branch": "discussions"}, "branch"),
        ({}, {"branch": "main\n::warning::x"}, "branch"),
    ],
)
def test_push_to_another_target_fails_without_outputs(
    stub, tmp_path, checkout, inputs, target, problem
):
    """Fail on an answer for a target the inputs do not name, or one it omits."""
    stage_render(checkout)
    script(stub, [answer(checkout, **target)])
    env = environment(stub, tmp_path, **inputs)
    result = push(env, checkout)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        f"::error::The release writer returned a push to another {problem}."
    ]
    assert "::warning::x" not in result.stdout
    assert outputs(env) == {}


@pytest.mark.parametrize(
    ("inputs", "error"),
    [
        ({"BY_REFERENCE": "yes"}, "by-reference must be true or false."),
        (
            {"REPOSITORY": "NVIDIA-NeMo"},
            "repository must be an owner/name repository slug.",
        ),
        ({"REPOSITORY": "a/b/c"}, "repository must be an owner/name repository slug."),
        ({"BRANCH": "bad..branch"}, "branch must be a branch name."),
        ({"BRANCH": "main\n::warning::x"}, "branch must be a branch name."),
    ],
)
def test_invalid_inputs_stop_before_any_request(
    stub, tmp_path, checkout, inputs, error
):
    """Refuse a malformed input before any request."""
    stage_render(checkout)
    result = push(environment(stub, tmp_path, **inputs), checkout)
    assert result.returncode == 1
    assert result.stdout == f"::error::{error}\n"
    assert stub.requests == []


def test_composite_action_passes_every_input_as_data():
    """Hand each input to the client through its own variable and expose its outputs."""
    spec = yaml.load(ACTION.read_text(), Loader=yaml.BaseLoader)
    assert {name: value.get("default") for name, value in spec["inputs"].items()} == {
        "url": None,
        "directory": ".",
        "by-reference": "false",
        "repository": "${{ github.repository }}",
        "branch": "",
    }
    assert spec["inputs"]["url"]["required"] == "true"
    (step,) = spec["runs"]["steps"]
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "DIRECTORY": "${{ inputs.directory }}",
        "BY_REFERENCE": "${{ inputs.by-reference }}",
        "REPOSITORY": "${{ inputs.repository }}",
        "BRANCH": "${{ inputs.branch }}",
    }
    assert step["run"] == (
        'python3 -I "$GITHUB_ACTION_PATH/../release_writer.py" push-files'
    )
    assert {name: output["value"] for name, output in spec["outputs"].items()} == {
        "result": "${{ steps.push.outputs.result }}",
        "commit": "${{ steps.push.outputs.commit }}",
    }
