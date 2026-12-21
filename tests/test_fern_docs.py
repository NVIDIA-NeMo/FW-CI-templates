# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the Fern docs client against local OIDC and Fern docs service stubs over TLS."""

import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

from release_writer_stub import (
    DROP,
    OIDC_PATH,
    REQUEST_TOKEN,
    assert_nothing_leaks,
    calls,
    id_token,
    merged,
    outputs,
    runner_environment,
    unmasked,
)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github/actions/fern-docs/fern_docs.py"
ACTION = ROOT / ".github/actions/fern-docs/action.yml"
FERN_PATH = "/stage/fern/docs"
CHUNK = 6_291_456
JOB = "job-7f3a9c"
SHA = "a" * 40
URL = "https://nvidia-preview-pr-42-aaaaaaaaaaaa.docs.buildwithfern.com"
LOG = f"Generating docs\nPublished docs to {URL} (took 12s)\n"


def load_client():
    """Import the action script as a module for in-process tests."""
    spec = importlib.util.spec_from_file_location("fern_docs_client", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CLIENT = load_client()


@pytest.fixture
def tree(tmp_path):
    """Stage a docs tree with a checkout's .git and an installed node_modules."""
    root = tmp_path / "fern-preview"
    (root / "fern/pages").mkdir(parents=True)
    (root / "fern/docs.yml").write_text("instances: []\n")
    (root / "fern/pages/index.mdx").write_text("# Hello\n")
    (root / ".git").mkdir()
    (root / ".git/config").write_text("[core]\n")
    (root / "fern/node_modules/pkg").mkdir(parents=True)
    (root / "fern/node_modules/pkg/index.js").write_text("module.exports = 1;\n")
    (root / "node_modules/.bin").mkdir(parents=True)
    (root / "node_modules/.bin/fern").write_text("#!/bin/sh\n")
    return root


def script(stub, replies):
    """Queue the service replies, with a distinct OIDC token for each request."""
    stub.routes[OIDC_PATH] = [
        (200, {"value": id_token(n)}) for n in range(len(replies))
    ]
    stub.routes[FERN_PATH] = list(replies)


def created(chunk_bytes=CHUNK):
    """Answer ``create`` with the job and its chunk size."""
    return (200, {"job": JOB, "chunk_bytes": chunk_bytes})


def received(index=0):
    """Answer one ``upload``."""
    return (200, {"received": index})


QUEUED = (202, {"state": "queued"})
RUNNING = (200, {"state": "running"})


def done(state="succeeded", exit_code=0, log=LOG, url=URL, **fields):
    """Answer ``status`` with a final state."""
    body = {"state": state, "exit_code": exit_code, "log": log, "url": url}
    body.update(fields)
    return (200, body)


def preview_replies(final=None):
    """Return the replies of one preview that fits in one chunk and ends at once."""
    return [created(), received(), QUEUED, final or done()]


def environment(stub, tmp_path, tree, **overrides):
    """Build the composite step environment; ``None`` removes a variable."""
    env = {
        **runner_environment(stub, tmp_path),
        "COMMAND": "preview",
        "DIRECTORY": str(tree),
        "PR_NUMBER": "42",
        "SHA": SHA,
        "LOG_FILE": str(tmp_path / "fern-preview.log"),
        "ECHO_LOG": "true",
    }
    return merged(env, overrides)


def run(env):
    """Run the action script the way the composite step does."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def run_in_process(env, clock_step=0):
    """Run the client in this process with recorded waits and a fake clock.

    Args:
        env: The step environment.
        clock_step: Seconds each recorded wait is stretched by, standing in for the time
            a long poll holds the request.

    Returns:
        The exit code and the recorded waits.
    """
    delays = []
    code = CLIENT.main(
        env,
        sleep=delays.append,
        clock=lambda: sum(delays) + clock_step * len(delays),
    )
    return code, delays


def posts(stub):
    """Return the decoded bodies of the requests to the Fern docs route."""
    return [json.loads(request.body) for request in calls(stub, FERN_PATH)]


def uploaded(stub):
    """Return the archive the upload requests carried, in index order."""
    chunks = [post for post in posts(stub) if post["action"] == "upload"]
    return b"".join(base64.b64decode(post["data"]) for post in chunks)


def members(data):
    """Return the archive members by name."""
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        return {
            member.name: (member, tar.extractfile(member).read())
            for member in tar.getmembers()
        }


def tar_gz(*entries):
    """Build a gzip tar from ``(name, bytes)`` files and ready-made ``TarInfo`` entries."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for entry in entries:
            if isinstance(entry, tarfile.TarInfo):
                tar.addfile(entry)
                continue
            name, content = entry
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def described(data, chunks):
    """Describe a result archive the way a final library status does."""
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "chunks": chunks,
    }


def downloads(data, chunks):
    """Split a result archive into ``chunks`` download answers."""
    step = -(-len(data) // chunks)
    return [
        (200, {"data": base64.b64encode(data[start : start + step]).decode()})
        for start in range(0, len(data), step)
    ]


def test_preview_sends_the_tree_and_reports_the_log(stub, tmp_path, tree):
    """Pack the tree, run the job with fresh tokens, then report the log and outputs."""
    script(stub, [created(), received(), QUEUED, RUNNING, done()])
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    data = uploaded(stub)
    lines = unmasked(result.stdout)
    resume = lines[4].removeprefix("::stop-commands::")
    assert re.fullmatch(r"[0-9a-f]{32}", resume)
    assert lines == [
        f"Packed 2 files into a {len(data)}-byte archive.",
        f"Created Fern docs job {JOB}.",
        "Uploaded chunk 1 of 1.",
        "The Fern docs job is running.",
        f"::stop-commands::{resume}",
        "Generating docs",
        f"Published docs to {URL} (took 12s)",
        f"::{resume}::",
        "The Fern preview succeeded with exit code 0.",
    ]
    assert [post["action"] for post in posts(stub)] == [
        "create",
        "upload",
        "run",
        "status",
        "status",
    ]
    assert posts(stub)[0] == {
        "action": "create",
        "command": "preview",
        "parameters": {"pr_number": 42, "sha": SHA},
        "archive": {
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "chunks": 1,
        },
    }
    assert posts(stub)[1] == {
        "action": "upload",
        "job": JOB,
        "index": 0,
        "data": base64.b64encode(data).decode(),
    }
    assert [post.get("job") for post in posts(stub)[2:]] == [JOB] * 3
    archived = members(data)
    assert sorted(archived) == ["fern/docs.yml", "fern/pages/index.mdx"]
    assert archived["fern/pages/index.mdx"][1] == b"# Hello\n"
    assert all(info.isfile() and info.mode == 0o644 for info, _ in archived.values())
    assert Path(env["LOG_FILE"]).read_text() == LOG
    assert outputs(env) == {
        "url": URL,
        "log-file": env["LOG_FILE"],
        "exit-code": "0",
    }
    assert_nothing_leaks(result.stdout, env)


def test_every_request_carries_its_own_masked_token(stub, tmp_path, tree):
    """Request a token for the Fern docs audience per call and mask each one."""
    script(stub, [created(), received(), QUEUED, RUNNING, done()])
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 0, result.stdout
    masks = [line for line in result.stdout.splitlines() if "::add-mask::" in line]
    assert masks == [f"::add-mask::{id_token(n)}" for n in range(5)]
    for oidc in calls(stub, OIDC_PATH):
        assert oidc.query == {
            "api-version": ["2.0"],
            "audience": ["nvidia-nemo-fern-docs"],
        }
        assert oidc.headers["Authorization"] == f"Bearer {REQUEST_TOKEN}"
    requests = calls(stub, FERN_PATH)
    assert [request.headers["Authorization"] for request in requests] == [
        f"Bearer {id_token(n)}" for n in range(5)
    ]
    for request in requests:
        assert request.method == "POST"
        assert request.headers["Content-Type"] == "application/json"
        assert request.headers.get_all("Content-Length") == [str(len(request.body))]
        assert request.headers["Transfer-Encoding"] is None
        assert not any(id_token(n).encode() in request.body for n in range(5))
    assert_nothing_leaks(result.stdout, env)


def test_chunks_follow_the_size_the_service_returns(in_process, tmp_path, tree):
    """Declare the chunk count up front and upload 6 MiB pieces that add up to the archive."""
    (tree / "fern/assets").mkdir()
    (tree / "fern/assets/video.bin").write_bytes(os.urandom(2 * CHUNK + 4096))
    script(
        in_process,
        [created(), received(0), received(1), received(2), QUEUED, done()],
    )
    env = environment(in_process, tmp_path, tree)
    code, delays = run_in_process(env)
    assert code == 0
    assert delays == []
    uploads = [post for post in posts(in_process) if post["action"] == "upload"]
    assert [post["index"] for post in uploads] == [0, 1, 2]
    sizes = [len(base64.b64decode(post["data"])) for post in uploads]
    data = uploaded(in_process)
    assert sizes == [CHUNK, CHUNK, len(data) - 2 * CHUNK]
    assert posts(in_process)[0]["archive"] == {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "chunks": 3,
    }


@pytest.mark.parametrize("chunk_bytes", [CHUNK + 1, 1, 0, -1, True, "6291456", None])
def test_chunk_size_must_split_the_archive_as_declared(
    in_process, tmp_path, tree, capsys, chunk_bytes
):
    """Refuse a chunk size above 6 MiB or one that changes the declared chunk count."""
    script(in_process, [created(chunk_bytes), received()])
    env = environment(in_process, tmp_path, tree)
    code, _ = run_in_process(env)
    assert code == 1
    assert unmasked(capsys.readouterr().out)[-1] == (
        "::error::The Fern docs service returned a chunk_bytes that does not split "
        "the archive into the declared chunks."
    )
    assert [post["action"] for post in posts(in_process)] == ["create"]


def test_links_inside_the_tree_are_sent_as_their_files(in_process, tmp_path, tree):
    """Dereference file and directory links that resolve inside the staged root."""
    (tree / "assets").mkdir()
    (tree / "assets/logo.svg").write_text("<svg/>")
    (tree / "fern/versions").mkdir()
    (tree / "fern/versions/v1.yml").write_text("navigation: []\n")
    (tree / "fern/versions/latest.yml").symlink_to("v1.yml")
    (tree / "fern/shared").symlink_to("../assets")
    (tree / "fern/node_modules/outside").symlink_to(tmp_path)
    script(in_process, preview_replies())
    env = environment(in_process, tmp_path, tree)
    code, _ = run_in_process(env)
    assert code == 0
    archived = members(uploaded(in_process))
    assert sorted(archived) == [
        "assets/logo.svg",
        "fern/docs.yml",
        "fern/pages/index.mdx",
        "fern/shared/logo.svg",
        "fern/versions/latest.yml",
        "fern/versions/v1.yml",
    ]
    assert archived["fern/versions/latest.yml"][1] == b"navigation: []\n"
    assert archived["fern/shared/logo.svg"][1] == b"<svg/>"
    assert all(info.isfile() for info, _ in archived.values())


@pytest.mark.parametrize(
    ("name", "target", "error"),
    [
        ("fern/secret.md", "{outside}", "fern/secret.md links outside directory."),
        (
            "fern/escape.md",
            "../../outside.md",
            "fern/escape.md links outside directory.",
        ),
        ("fern/up", "../..", "fern/up links outside directory."),
        (
            "fern/gone.md",
            "missing.md",
            "fern/gone.md is a link that resolves to no file.",
        ),
        ("fern/loop", ".", "fern/loop links to a directory that holds it."),
        (
            "fern/pages/back",
            "..",
            "fern/pages/back links to a directory that holds it.",
        ),
        (
            "fern/pages/meta",
            "../../.git",
            "fern/pages/meta links into .git or node_modules.",
        ),
        (
            "fern/config.md",
            "../.git/config",
            "fern/config.md links into .git or node_modules.",
        ),
        (
            "fern/pkg.js",
            "node_modules/pkg/index.js",
            "fern/pkg.js links into .git or node_modules.",
        ),
        (
            "fern/vendor",
            "node_modules/pkg",
            "fern/vendor links into .git or node_modules.",
        ),
        (
            "fern/cli",
            "../node_modules/.bin",
            "fern/cli links into .git or node_modules.",
        ),
    ],
)
def test_unsafe_links_fail_before_any_request(
    stub, tmp_path, tree, name, target, error
):
    """Refuse a link that leaves the root, enters .git or node_modules, dangles or loops."""
    outside = tmp_path / "outside.md"
    outside.write_text("secret\n")
    (tree / name).symlink_to(target.format(outside=outside))
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == f"::error::{error}\n"
    assert stub.requests == []


def test_retries_with_a_fresh_token_on_gateway_errors(
    in_process, tmp_path, tree, capsys
):
    """Post again on 502, 503, 504 and a dropped connection, each with a new token."""
    replies = [
        (502, {"error": "upstream_error", "request_id": "r1"}),
        (503, {"error": "unavailable", "reason": "keys_unavailable"}),
        (504, {"message": "Endpoint request timed out"}),
        DROP,
        created(),
        (503, {"error": "unavailable"}),
        received(),
        QUEUED,
        done(),
    ]
    script(in_process, replies)
    env = environment(in_process, tmp_path, tree)
    code, delays = run_in_process(env)
    assert code == 0
    assert delays == [2, 4, 8, 16, 2]
    requests = calls(in_process, FERN_PATH)
    assert [request.headers["Authorization"] for request in requests] == [
        f"Bearer {id_token(n)}" for n in range(len(replies))
    ]
    uploads = [post for post in posts(in_process) if post["action"] == "upload"]
    assert len(uploads) == 2 and uploads[0] == uploads[1]
    stdout = capsys.readouterr().out
    warnings = [line for line in stdout.splitlines() if line.startswith("::warning::")]
    assert re.fullmatch(
        r"::warning::Fern docs create attempt 4 failed: \w+; retrying in 16 s\.",
        warnings.pop(3),
    )
    assert warnings == [
        "::warning::Fern docs create attempt 1 failed: HTTP 502 error=upstream_error "
        "request_id=r1; retrying in 2 s.",
        "::warning::Fern docs create attempt 2 failed: HTTP 503 error=unavailable "
        "reason=keys_unavailable; retrying in 4 s.",
        "::warning::Fern docs create attempt 3 failed: HTTP 504; retrying in 8 s.",
        "::warning::Fern docs upload attempt 1 failed: HTTP 503 error=unavailable; "
        "retrying in 2 s.",
    ]
    assert outputs(env)["exit-code"] == "0"
    assert_nothing_leaks(stdout, env)


def test_gives_up_retrying_after_about_25_minutes(in_process, tmp_path, tree, capsys):
    """Stop before the next wait would pass the deadline and name the last answer."""
    script(in_process, [(503, {"error": "unavailable"})] * 80)
    env = environment(in_process, tmp_path, tree)
    code, delays = run_in_process(env)
    assert code == 1
    assert sum(delays) < 1500 <= sum(delays) + 30
    assert unmasked(capsys.readouterr().out)[-1] == (
        "::error::The Fern docs service did not finish within 25 minutes (last "
        "answer: HTTP 503 error=unavailable). Re-run the job."
    )
    assert outputs(env) == {}


def test_gives_up_polling_after_about_25_minutes(in_process, tmp_path, tree, capsys):
    """Long-poll a running job until the deadline, then fail without outputs."""
    script(in_process, [created(), received(), QUEUED] + [RUNNING] * 200)
    env = environment(in_process, tmp_path, tree)
    code, delays = run_in_process(env, clock_step=20)
    assert code == 1
    assert set(delays) == {2}
    polls = [post for post in posts(in_process) if post["action"] == "status"]
    assert len(polls) == len(delays) + 1 < 80
    assert unmasked(capsys.readouterr().out)[-2:] == [
        "The Fern docs job is running.",
        "::error::The Fern docs service did not finish within 25 minutes (last "
        "answer: state=running). Re-run the job.",
    ]
    assert outputs(env) == {}
    assert not Path(env["LOG_FILE"]).exists()


@pytest.mark.parametrize(
    ("reply", "printed"),
    [
        (
            (401, {"error": "invalid_token"}),
            "HTTP 401 error=invalid_token. The service did not accept this job's "
            "OIDC token.",
        ),
        (
            (403, {"error": "access_denied", "reason": "ref_not_allowed"}),
            "HTTP 403 error=access_denied reason=ref_not_allowed. The repository's "
            "grant does not let this workflow, ref and event run the command.",
        ),
        (
            (
                403,
                {
                    "error": "access_denied",
                    "reason": "command_not_granted",
                    "message": "The grant does not name the command preview.",
                },
            ),
            "HTTP 403 error=access_denied reason=command_not_granted. The grant does "
            "not name the command preview.",
        ),
        (
            (
                403,
                {
                    "error": "access_denied",
                    "message": "See https://127.0.0.1/stage/fern/docs for the policy.",
                },
            ),
            "HTTP 403 error=access_denied. The repository's grant does not let this "
            "workflow, ref and event run the command.",
        ),
        (
            (413, {"message": "Request Too Long"}),
            "HTTP 413. The staged tree or one of its chunks is larger than the "
            "service accepts.",
        ),
        ((400, {"error": "invalid_request"}), "HTTP 400 error=invalid_request."),
        ((500, b"<html>boom</html>"), "HTTP 500."),
        ((307, b"", {"Location": "/elsewhere/fern/docs"}), "HTTP 307."),
    ],
)
def test_refusals_fail_at_once_without_hosts_or_credentials(
    stub, tmp_path, tree, reply, printed
):
    """Explain a refusal after one attempt and never name the host or a token."""
    script(stub, [reply, created()])
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 1
    assert len(calls(stub, FERN_PATH)) == 1
    assert unmasked(result.stdout)[-1] == (
        f"::error::The Fern docs service refused the create request: {printed}"
    )
    assert outputs(env) == {}
    assert_nothing_leaks(result.stdout, env)


def test_unknown_job_points_at_a_rerun(stub, tmp_path, tree):
    """Fail on 404 unknown_job, as after a service restart, and ask for a re-run."""
    script(stub, [created(), received(), QUEUED, (404, {"error": "unknown_job"})])
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 1
    assert unmasked(result.stdout)[-1] == (
        "::error::The Fern docs service refused the status request: HTTP 404 "
        "error=unknown_job. The service no longer knows this job, for example after "
        "a restart. Re-run the job."
    )
    assert outputs(env) == {}


def test_echo_log_false_keeps_the_log_out_of_the_job_log(stub, tmp_path, tree):
    """Write the log only to log-file, as a redirect to the file did."""
    script(stub, preview_replies())
    env = environment(stub, tmp_path, tree, ECHO_LOG="false")
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert "Published docs" not in result.stdout
    assert "::stop-commands::" not in result.stdout
    assert Path(env["LOG_FILE"]).read_text() == LOG
    assert outputs(env)["log-file"] == env["LOG_FILE"]


def test_the_log_cannot_issue_workflow_commands(stub, tmp_path, tree):
    """Print the log between stop-commands markers so it sets no output or mask."""
    log = "::set-output name=url::https://example.com\n::add-mask::docs\nok\ud800\n"
    script(stub, preview_replies(done(log=log)))
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    start = lines.index("::set-output name=url::https://example.com") - 1
    resume = lines[start].removeprefix("::stop-commands::")
    assert lines[start : start + 5] == [
        f"::stop-commands::{resume}",
        "::set-output name=url::https://example.com",
        "::add-mask::docs",
        "ok?",
        f"::{resume}::",
    ]
    assert outputs(env)["url"] == URL
    assert Path(env["LOG_FILE"]).read_text() == log.replace("\ud800", "?")


@pytest.mark.parametrize(
    ("state", "exit_code", "expected"),
    [("failed", 3, 3), ("failed", None, 1), ("failed", 0, 1), ("succeeded", 0, 0)],
)
def test_the_step_exits_with_the_cli_exit_code(
    stub, tmp_path, tree, state, exit_code, expected
):
    """Set the outputs and the log first, then exit with the CLI's exit code."""
    script(stub, preview_replies(done(state, exit_code, log="boom\n", url=None)))
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == expected
    assert unmasked(result.stdout)[-1] == (
        f"The Fern preview {state} with exit code {expected}."
    )
    assert "boom" in result.stdout
    assert outputs(env) == {
        "url": "",
        "log-file": env["LOG_FILE"],
        "exit-code": str(expected),
    }


@pytest.mark.parametrize(
    ("final", "error"),
    [
        (
            done("succeeded", 2),
            "The Fern docs service reported success without exit code 0.",
        ),
        (
            done(url="http://example.com"),
            "The Fern docs service returned an invalid url.",
        ),
        (done(url="https://a b"), "The Fern docs service returned an invalid url."),
        ((200, {"state": "done"}), "The Fern docs service returned an invalid state."),
        (
            (200, {"state": ["running"]}),
            "The Fern docs service returned an invalid state.",
        ),
    ],
)
def test_invalid_final_answers_fail_without_outputs(stub, tmp_path, tree, final, error):
    """Fail on an inconsistent final answer after writing whatever log it carried."""
    script(stub, preview_replies(final))
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 1
    assert unmasked(result.stdout)[-1] == f"::error::{error}"
    assert outputs(env) == {}


@pytest.mark.parametrize("job", [None, "", "../job", "x" * 129, 7])
def test_invalid_job_fails_before_upload(stub, tmp_path, tree, job):
    """Refuse a job ID that is not a plain code."""
    script(stub, [(200, {"job": job, "chunk_bytes": CHUNK})])
    env = environment(stub, tmp_path, tree)
    result = run(env)
    assert result.returncode == 1
    assert unmasked(result.stdout)[-1] == (
        "::error::The Fern docs service returned an invalid job."
    )


def test_library_result_is_unpacked_into_the_tree(stub, tmp_path, tree):
    """Download the result chunks, check them, and write the files back into the tree."""
    (tree / "fern/library").mkdir()
    (tree / "fern/library/old.mdx").write_text("old\n")
    result_data = tar_gz(
        ("fern/library/old.mdx", b"regenerated\n"),
        ("fern/library/api/module.mdx", b"# module\n"),
    )
    final = done(
        log="Generated library docs\n",
        url=None,
        result=described(result_data, 2),
    )
    script(
        stub,
        [created(), received(), QUEUED, final, *downloads(result_data, 2)],
    )
    env = environment(stub, tmp_path, tree, COMMAND="library", PR_NUMBER="", SHA="")
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert posts(stub)[0]["command"] == "library"
    assert posts(stub)[0]["parameters"] == {}
    assert [(post["action"], post.get("index")) for post in posts(stub)] == [
        ("create", None),
        ("upload", 0),
        ("run", None),
        ("status", None),
        ("download", 0),
        ("download", 1),
    ]
    assert (tree / "fern/library/old.mdx").read_text() == "regenerated\n"
    assert (tree / "fern/library/api/module.mdx").read_text() == "# module\n"
    assert (tree / "fern/docs.yml").read_text() == "instances: []\n"
    assert unmasked(result.stdout)[-2:] == [
        "The Fern library succeeded with exit code 0.",
        "Unpacked 2 library files into directory.",
    ]
    assert outputs(env) == {"url": "", "log-file": env["LOG_FILE"], "exit-code": "0"}


def test_failed_library_job_downloads_nothing(stub, tmp_path, tree):
    """Skip the download when the library command failed."""
    script(stub, [created(), received(), QUEUED, done("failed", 1, url=None)])
    env = environment(stub, tmp_path, tree, COMMAND="library")
    result = run(env)
    assert result.returncode == 1
    assert "download" not in [post["action"] for post in posts(stub)]
    assert outputs(env)["exit-code"] == "1"


@pytest.mark.parametrize(
    ("result_field", "chunks", "error"),
    [
        (None, 1, "The Fern docs service returned no valid library result."),
        ({"size": 1, "sha256": "0" * 64}, 1, "returned no valid library result."),
        ("size", 1, "does not match the size and sha256 the service declared."),
        ("sha256", 1, "does not match the size and sha256 the service declared."),
    ],
)
def test_library_result_must_match_its_description(
    stub, tmp_path, tree, result_field, chunks, error
):
    """Refuse a missing result or chunks that do not add up to it."""
    data = tar_gz(("fern/library/a.mdx", b"a\n"))
    description = described(data, chunks)
    if result_field == "size":
        description["size"] += 1
    elif result_field == "sha256":
        description["sha256"] = "0" * 64
    else:
        description = result_field
    final = done(url=None, result=description)
    script(stub, [created(), received(), QUEUED, final, *downloads(data, chunks)])
    env = environment(stub, tmp_path, tree, COMMAND="library")
    result = run(env)
    assert result.returncode == 1
    assert unmasked(result.stdout)[-1].endswith(error)
    assert not (tree / "fern/library").exists()
    assert outputs(env) == {}


def special(name, kind, linkname=""):
    """Build a ready-made tar entry of another type, such as a link or a FIFO."""
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = linkname
    return info


@pytest.mark.parametrize(
    ("entry", "error"),
    [
        (
            special("fern/link.mdx", tarfile.SYMTYPE, "/etc/passwd"),
            "The library result holds fern/link.mdx, which is no regular file or "
            "directory.",
        ),
        (
            special("fern/hard.mdx", tarfile.LNKTYPE, "fern/docs.yml"),
            "The library result holds fern/hard.mdx, which is no regular file or "
            "directory.",
        ),
        (
            special("fern/pipe", tarfile.FIFOTYPE),
            "The library result holds fern/pipe, which is no regular file or "
            "directory.",
        ),
        (
            ("../escape.mdx", b"x"),
            "The library result holds the unsafe path ../escape.mdx.",
        ),
        (
            ("fern/../../escape.mdx", b"x"),
            "The library result holds the unsafe path fern/../../escape.mdx.",
        ),
        (
            ("/tmp/abs.mdx", b"x"),
            "The library result holds the unsafe path /tmp/abs.mdx.",
        ),
        (
            (".git/hooks/post-checkout", b"x"),
            "The library result holds the unsafe path .git/hooks/post-checkout.",
        ),
        (
            ("fern/node_modules/pkg/index.js", b"x"),
            "The library result holds the unsafe path fern/node_modules/pkg/index.js.",
        ),
    ],
)
def test_unsafe_library_members_write_nothing(tmp_path, tree, entry, error):
    """Check every member before writing, so one unsafe member leaves the tree as is."""
    data = tar_gz(("fern/library/first.mdx", b"first\n"), entry)
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.unpack(data, str(tree))
    assert str(failure.value) == error
    assert not (tree / "fern/library").exists()
    assert not (tmp_path / "escape.mdx").exists()


def test_library_member_cannot_write_through_an_outside_link(tmp_path, tree):
    """Refuse a member whose path resolves outside the root through an existing link."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (tree / "fern/generated").symlink_to(outside)
    data = tar_gz(("fern/generated/api.mdx", b"x"))
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.unpack(data, str(tree))
    assert str(failure.value) == (
        "The library result path fern/generated/api.mdx resolves outside directory."
    )
    assert list(outside.iterdir()) == []


def test_library_member_cannot_write_through_a_link_into_git(tmp_path, tree):
    """Refuse a member whose path resolves into .git through an existing link."""
    (tree / "fern/meta").symlink_to("../.git")
    data = tar_gz(("fern/meta/hooks/post-checkout", b"#!/bin/sh\n"))
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.unpack(data, str(tree))
    assert str(failure.value) == (
        "The library result path fern/meta/hooks/post-checkout resolves into .git or "
        "node_modules."
    )
    assert not (tree / ".git/hooks").exists()


def test_unpacks_directories_and_links_inside_the_root(tmp_path, tree):
    """Create directory entries and write through a link that stays inside the root."""
    (tree / "fern/current").symlink_to("pages")
    data = tar_gz(
        special("./", tarfile.DIRTYPE),
        special("fern/empty", tarfile.DIRTYPE),
        ("fern/current/new.mdx", b"new\n"),
    )
    assert CLIENT.unpack(data, str(tree)) == 1
    assert (tree / "fern/empty").is_dir()
    assert (tree / "fern/pages/new.mdx").read_text() == "new\n"


@pytest.mark.parametrize("data", [b"not a tar", b"\x1f\x8b\x08\x00broken"])
def test_unreadable_library_result_fails(tmp_path, tree, data):
    """Name only the failure type of an unreadable result."""
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.unpack(data, str(tree))
    assert re.fullmatch(
        r"Could not unpack the library result \(\w+\)\.", str(failure.value)
    )


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"COMMAND": "deploy"}, "command must be preview, publish or library."),
        ({"COMMAND": None}, "command must be preview, publish or library."),
        ({"PR_NUMBER": "0"}, "pr-number must be a positive integer."),
        ({"PR_NUMBER": "42 "}, "pr-number must be a positive integer."),
        ({"PR_NUMBER": "-1"}, "pr-number must be a positive integer."),
        ({"SHA": "A" * 40}, "sha must be a full 40-character lowercase commit SHA."),
        ({"SHA": "abc123"}, "sha must be a full 40-character lowercase commit SHA."),
        ({"ECHO_LOG": "yes"}, "echo-log must be true or false."),
        ({"ECHO_LOG": ""}, "echo-log must be true or false."),
        ({"LOG_FILE": ""}, "log-file must name one file."),
        ({"LOG_FILE": "a\nb"}, "log-file must name one file."),
        ({"DIRECTORY": ""}, "directory must name the staged tree root."),
        (
            {"DIRECTORY": "/nonexistent/fern"},
            "directory must name an existing directory.",
        ),
        ({"OIDC_EXCHANGE_URL": ""}, "url is empty. Pass the OIDC_EXCHANGE_URL secret."),
        (
            {"OIDC_EXCHANGE_URL": "http://127.0.0.1/stage"},
            "url must be an https base URL without credentials, query or fragment.",
        ),
        (
            {"OIDC_EXCHANGE_URL": "https://127.0.0.1/stage?x=1"},
            "url must be an https base URL without credentials, query or fragment.",
        ),
        (
            {"GITHUB_OUTPUT": None},
            "GITHUB_OUTPUT is not set; run this action inside a GitHub Actions job.",
        ),
        ({"ACTIONS_ID_TOKEN_REQUEST_TOKEN": None}, CLIENT.MISSING_OIDC),
    ],
)
def test_invalid_inputs_stop_before_any_request(stub, tmp_path, tree, overrides, error):
    """Refuse a malformed input before any request, without echoing the URL."""
    env = environment(stub, tmp_path, tree, **overrides)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout.endswith(f"::error::{error}\n")
    assert "127.0.0.1" not in result.stdout
    assert stub.requests == []


def test_empty_tree_is_refused(stub, tmp_path):
    """Refuse a staged root with nothing but skipped directories in it."""
    root = tmp_path / "empty"
    (root / ".git").mkdir(parents=True)
    (root / ".git/HEAD").write_text("ref: refs/heads/main\n")
    env = environment(stub, tmp_path, root)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == "::error::directory holds no file to send.\n"
    assert stub.requests == []


def test_composite_action_passes_every_input_as_data():
    """Hand each input to the client through its own variable and expose its outputs."""
    spec = yaml.load(ACTION.read_text(), Loader=yaml.BaseLoader)
    assert {name: value.get("default") for name, value in spec["inputs"].items()} == {
        "url": None,
        "command": None,
        "directory": None,
        "pr-number": "",
        "sha": "",
        "log-file": "${{ runner.temp }}/fern-output.log",
        "echo-log": "true",
    }
    assert [
        name for name, value in spec["inputs"].items() if value["required"] == "true"
    ] == [
        "url",
        "command",
        "directory",
    ]
    (step,) = spec["runs"]["steps"]
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "COMMAND": "${{ inputs.command }}",
        "DIRECTORY": "${{ inputs.directory }}",
        "PR_NUMBER": "${{ inputs.pr-number }}",
        "SHA": "${{ inputs.sha }}",
        "LOG_FILE": "${{ inputs.log-file }}",
        "ECHO_LOG": "${{ inputs.echo-log }}",
    }
    assert step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/fern_docs.py"'
    assert {name: output["value"] for name, output in spec["outputs"].items()} == {
        "url": "${{ steps.fern.outputs.url }}",
        "log-file": "${{ steps.fern.outputs.log-file }}",
        "exit-code": "${{ steps.fern.outputs.exit-code }}",
    }
