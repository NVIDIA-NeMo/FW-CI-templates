# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer push of staged files against a real checkout and local stubs."""

import base64
import json
import os
import subprocess
import sys

import pytest

from release_writer_stub import (
    RELEASE_PATH,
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
