# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the release writer action against local OIDC and release writer stubs.

One TLS server stands in for both endpoints. The client trusts its throwaway
certificate through ``SSL_CERT_FILE``, so every request runs over verified HTTPS.
"""

import http.server
import importlib.util
import json
import os
import re
import ssl
import subprocess
import sys
import threading
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github/actions/release-writer/release_writer.py"
REPOSITORY = "NVIDIA-NeMo/Gym"
REQUEST_TOKEN = "runner-oidc-request-token"
REQUEST_ID = "4f1c2a9e0b7d4e8f9a1b2c3d4e5f6a7b"
DISPATCH = "a" * 40
CUTOFF = "b" * 40
OIDC_PATH = "/oidc/idtoken"
RELEASE_PATH = "/stage/github/release"
DROP = "drop"
PULL_URL = f"https://github.com/{REPOSITORY}/pull/4242"
CREATED_LINE = "Created pull request #4242 (NVIDIA-NeMo:ci/bump-0.9.0rc0.dev0 => main)"
CONFLICT = (
    f"Could not create refs/heads/r0.7.0 at {CUTOFF}. If the branch exists, its tip "
    "must match the verified cutoff."
)
PROXY_VARIABLES = (
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
)


def id_token(number):
    """Return a distinct JWT-shaped OIDC token."""
    return f"eyJhbGciOiJSUzI1NiJ9.eyJuIjo{number}fQ.c2lnbmF0dXJl{number}"


def load_client():
    """Import the action script as a module for in-process retry tests."""
    spec = importlib.util.spec_from_file_location("release_writer_client", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CLIENT = load_client()


@dataclass(frozen=True)
class Recorded:
    """One request as the stub received it."""

    method: str
    path: str
    query: dict
    headers: Message
    body: bytes


class StubHandler(http.server.BaseHTTPRequestHandler):
    """Answer each route from its scripted replies and record every request."""

    protocol_version = "HTTP/1.1"

    def answer(self):
        """Record the request, then send the next scripted reply or drop the connection."""
        length = self.headers.get("Content-Length")
        body = self.rfile.read(int(length)) if length else b""
        target = urlsplit(self.path)
        self.server.requests.append(
            Recorded(
                self.command, target.path, parse_qs(target.query), self.headers, body
            )
        )
        replies = self.server.routes.get(target.path) or [(404, {"error": "not_found"})]
        reply = replies.pop(0)
        if reply == DROP:
            self.close_connection = True
            return
        status, payload, *extra = reply
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        for name, value in (extra[0] if extra else {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = answer

    def log_message(self, format, *args):
        """Keep the test output quiet."""


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """Create a throwaway certificate for 127.0.0.1."""
    directory = tmp_path_factory.mktemp("tls")
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,digitalSignature,keyCertSign",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


@pytest.fixture(scope="module")
def server(certificate):
    """Serve the OIDC and release writer stubs over TLS on a free loopback port."""
    cert, key = certificate
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    httpd.routes, httpd.requests, httpd.certificate = {}, [], str(cert)
    httpd.base = f"https://127.0.0.1:{httpd.server_address[1]}"
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def stub(server):
    """Reset the scripted replies and the request log for one test."""
    server.routes.clear()
    server.requests.clear()
    return server


@pytest.fixture
def in_process(stub, monkeypatch):
    """Trust the stub certificate and bypass proxies for in-process client calls."""
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SSL_CERT_FILE", stub.certificate)
    return stub


def answer(**fields):
    """Build the writer's 200 reply for a live freeze, overriding selected fields."""
    body = {
        "state": "succeeded",
        "request_id": REQUEST_ID,
        "run_id": 123,
        "run_attempt": 1,
        "resumed": False,
        "plan": {
            "dispatch_sha": DISPATCH,
            "cutoff": CUTOFF,
            "release_branch": "r0.8.0",
            "base_sha": DISPATCH,
            "next_version": "0.9.0rc0.dev0",
            "bump_branch": "ci/bump-0.9.0rc0.dev0",
        },
        "release_branch_result": "created",
        "bump": {
            "commit": "c" * 40,
            "branch_result": "created",
            "pull_request": {"number": 4242, "url": PULL_URL, "operation": "created"},
        },
    }
    body.update(fields)
    return (200, body)


def planned():
    """Build the writer's 200 reply for a dry run."""
    _, body = answer(state="planned")
    for name in ("release_branch_result", "bump"):
        del body[name]
    return (200, body)


def script(stub, release, oidc_count=None):
    """Queue replies, with a distinct OIDC token for each expected release request."""
    count = len(release) if oidc_count is None else oidc_count
    stub.routes[OIDC_PATH] = [
        (200, {"count": 1, "value": id_token(n)}) for n in range(count)
    ]
    stub.routes[RELEASE_PATH] = release


def environment(stub, tmp_path, **overrides):
    """Build the step environment a GitHub runner would provide; ``None`` removes a variable."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SSL_CERT_FILE": stub.certificate,
        "ACTIONS_ID_TOKEN_REQUEST_URL": f"{stub.base}{OIDC_PATH}?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": REQUEST_TOKEN,
        "OIDC_EXCHANGE_URL": f"{stub.base}/stage",
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "RELEASE_TYPE": "minor",
        "FREEZE_COMMIT": "main",
        "DRY_RUN": "false",
        "LIBRARY_NAME": "NeMo-Gym",
        "PYTHON_PACKAGE": "nemo_gym",
        "HAS_SRC_DIR": "false",
        "FREEZE_SOURCE_BRANCH": "main",
        "PACKAGING": "setuptools",
        "RELEASE_BRANCH_PREFIX": "",
        "NEXT_PRE_RELEASE": "rc0",
        "NEXT_DEV": "dev0",
    }
    env.update(overrides)
    return {name: value for name, value in env.items() if value is not None}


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


def outputs(env):
    """Read the step outputs the script appended."""
    path = Path(env["GITHUB_OUTPUT"])
    if not path.exists():
        return {}
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def calls(stub, path):
    """Return the recorded requests to one route."""
    return [request for request in stub.requests if request.path == path]


def unmasked(stdout):
    """Return the log lines other than mask registrations."""
    return [line for line in stdout.splitlines() if not line.startswith("::add-mask::")]


def assert_nothing_leaks(stdout, env):
    """Allow each OIDC token only in its own mask line, and never print the URL or host."""
    for line in stdout.splitlines():
        if "eyJ" in line:
            assert line.startswith("::add-mask::eyJ"), line
    for value in (REQUEST_TOKEN, env["OIDC_EXCHANGE_URL"], "127.0.0.1", "/stage"):
        assert value not in stdout


def live_outputs(**overrides):
    """Return the step outputs of a live freeze that created the bump PR."""
    values = {
        "release-branch": "r0.8.0",
        "cutoff": CUTOFF,
        "version": "0.9.0rc0.dev0",
        "pull-request-number": "4242",
        "pull-request-url": PULL_URL,
        "pull-request-operation": "created",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("overrides", "settings"),
    [
        ({}, {}),
        (
            {"HAS_SRC_DIR": "true", "RELEASE_BRANCH_PREFIX": "core_", "NEXT_DEV": ""},
            {"has_src_dir": True, "release_branch_prefix": "core_", "next_dev": ""},
        ),
    ],
)
def test_live_freeze_prints_todays_lines(stub, tmp_path, overrides, settings):
    """Send the fixed audience and typed body, then print and publish the freeze."""
    script(stub, [answer()])
    env = environment(stub, tmp_path, **overrides)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"::add-mask::{id_token(0)}",
        f"The release writer completed the freeze (request_id={REQUEST_ID}).",
        "version=r0.8.0",
        CREATED_LINE,
    ]
    assert outputs(env) == live_outputs()
    (oidc,) = calls(stub, OIDC_PATH)
    assert oidc.query == {
        "api-version": ["2.0"],
        "audience": ["nvidia-nemo-release-writer"],
    }
    assert oidc.headers["Authorization"] == f"Bearer {REQUEST_TOKEN}"
    (release,) = calls(stub, RELEASE_PATH)
    assert release.method == "POST"
    assert release.headers["Content-Type"] == "application/json"
    assert release.headers.get_all("Content-Length") == [str(len(release.body))]
    assert release.headers["Transfer-Encoding"] is None
    assert json.loads(release.body) == {
        "id_token": id_token(0),
        "operation": "code_freeze",
        "inputs": {"release_type": "minor", "freeze_commit": "main", "dry_run": False},
        "settings": {
            "library_name": "NeMo-Gym",
            "python_package": "nemo_gym",
            "has_src_dir": False,
            "freeze_source_branch": "main",
            "packaging": "setuptools",
            "release_branch_prefix": "",
            "next_pre_release": "rc0",
            "next_dev": "dev0",
            **settings,
        },
    }
    assert_nothing_leaks(result.stdout, env)


def test_refreeze_at_the_cutoff_updates_the_pull_request(stub, tmp_path):
    """Print the already-points line and the action's update line for a resumed freeze."""
    pull = {"number": 4242, "url": PULL_URL, "operation": "updated"}
    reply = answer(
        resumed=True,
        release_branch_result="exists_at_cutoff",
        bump={"commit": "c" * 40, "branch_result": "updated", "pull_request": pull},
    )
    script(stub, [reply])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"The release writer completed the freeze (request_id={REQUEST_ID}). "
        "It resumed this run's earlier request.",
        "version=r0.8.0",
        "The release branch already points to the verified cutoff.",
        CREATED_LINE.replace("Created", "Updated"),
    ]
    assert outputs(env) == live_outputs(**{"pull-request-operation": "updated"})


def test_dry_run_prints_the_release_branch_only(stub, tmp_path):
    """A dry run prints the computed branch and leaves the PR outputs empty."""
    script(stub, [planned()])
    env = environment(stub, tmp_path, DRY_RUN="true")
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout) == [
        f"The release writer planned the freeze (request_id={REQUEST_ID}).",
        "version=r0.8.0",
    ]
    assert outputs(env) == live_outputs(
        **{
            "pull-request-number": "",
            "pull-request-url": "",
            "pull-request-operation": "",
        }
    )
    assert json.loads(calls(stub, RELEASE_PATH)[0].body)["inputs"]["dry_run"] is True


def test_bump_without_pull_request_prints_no_pull_request_line(stub, tmp_path):
    """Print no PR line when the bump needed no PR, as the action did without a diff."""
    bump = {"commit": "c" * 40, "branch_result": "not_updated", "pull_request": None}
    script(stub, [answer(bump=bump)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert unmasked(result.stdout)[-1] == "version=r0.8.0"
    assert outputs(env)["pull-request-number"] == ""


@pytest.mark.parametrize(
    ("dry_run", "state"),
    [("true", "succeeded"), ("false", "planned"), ("false", "in_progress")],
)
def test_state_must_match_the_request(stub, tmp_path, dry_run, state):
    """Refuse a live result for a dry run and a plan for a live freeze."""
    script(stub, [answer(state=state)])
    env = environment(stub, tmp_path, DRY_RUN=dry_run)
    result = run(env)
    assert result.returncode == 1
    expected = "planned" if dry_run == "true" else "succeeded"
    assert unmasked(result.stdout) == [
        f"::error::The release writer answered state={state}, not {expected} "
        f"(request_id={REQUEST_ID})."
    ]
    assert outputs(env) == {}


def plan_with(**fields):
    """Return the default plan with selected fields replaced."""
    return {**answer()[1]["plan"], **fields}


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"plan": plan_with(release_branch="r0.8.0\n::warning::x")}, "release_branch"),
        ({"plan": plan_with(release_branch="-r0.8.0")}, "release_branch"),
        ({"plan": plan_with(release_branch="r0..8")}, "release_branch"),
        ({"plan": plan_with(cutoff="b" * 39)}, "cutoff"),
        ({"plan": plan_with(next_version="")}, "next_version"),
        ({"plan": plan_with(next_version="0.9.0\r")}, "next_version"),
        ({"plan": plan_with(bump_branch="ci/bump 0.9.0")}, "bump_branch"),
        ({"plan": None}, "plan"),
        ({"release_branch_result": "moved"}, "release_branch_result"),
        ({"bump": None}, "version bump"),
        ({"bump": {"pull_request": "4242"}}, "pull request"),
        (
            {"bump": {"pull_request": {"number": 0, "url": PULL_URL}}},
            "pull request number",
        ),
        (
            {"bump": {"pull_request": {"number": True, "url": PULL_URL}}},
            "pull request number",
        ),
        (
            {
                "bump": {
                    "pull_request": {
                        "number": 4242,
                        "url": "https://github.com/NVIDIA-NeMo/RL/pull/4242",
                        "operation": "created",
                    }
                }
            },
            "pull request URL",
        ),
        (
            {
                "bump": {
                    "pull_request": {
                        "number": 4242,
                        "url": PULL_URL,
                        "operation": "merged",
                    }
                }
            },
            "pull request operation",
        ),
    ],
)
def test_invalid_answer_fails_without_outputs(stub, tmp_path, fields, problem):
    """Fail on any answer field that is malformed or could inject a log line."""
    script(stub, [answer(**fields)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    (error,) = unmasked(result.stdout)
    assert error.startswith("::error::The release writer returned ")
    assert problem in error
    assert "::warning::x" not in result.stdout
    assert outputs(env) == {}


@pytest.mark.parametrize("raw", [b"not json", b"[]", b"\xff"])
def test_unreadable_answer_fails(stub, tmp_path, raw):
    """Fail without a traceback on a 200 that is not a JSON object."""
    script(stub, [(200, raw)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert unmasked(result.stdout) == [
        "::error::The release writer answered state=<invalid>, not succeeded "
        "(request_id=<invalid>)."
    ]


def test_retries_with_a_fresh_token_until_answered(in_process, tmp_path, capsys):
    """Re-post on 202, 502, 503, 504 and a dropped connection, each with a new token."""
    replies = [
        (202, {"state": "in_progress", "request_id": "r1"}),
        (502, {"error": "upstream_error", "reason": "unknown", "request_id": "r2"}),
        (503, {"error": "unavailable", "request_id": "r3"}),
        (504, {"message": "Endpoint request timed out"}),
        DROP,
        answer(),
    ]
    script(in_process, replies)
    env = environment(in_process, tmp_path)
    delays = []
    CLIENT.freeze(env, sleep=delays.append, clock=lambda: sum(delays))
    assert delays == [2, 4, 8, 16, 30]
    posts = calls(in_process, RELEASE_PATH)
    assert [json.loads(post.body)["id_token"] for post in posts] == [
        id_token(n) for n in range(6)
    ]
    stdout = capsys.readouterr().out
    lines = unmasked(stdout)
    assert re.fullmatch(
        r"::warning::Release writer attempt 5 failed: \w+; retrying in 30 s\.",
        lines.pop(4),
    )
    assert lines == [
        "The release writer is still working on this freeze "
        "(HTTP 202 request_id=r1); asking again in 2 s.",
        "::warning::Release writer attempt 2 failed: HTTP 502 error=upstream_error "
        "reason=unknown request_id=r2; retrying in 4 s.",
        "::warning::Release writer attempt 3 failed: HTTP 503 error=unavailable "
        "request_id=r3; retrying in 8 s.",
        "::warning::Release writer attempt 4 failed: HTTP 504; retrying in 16 s.",
        f"The release writer completed the freeze (request_id={REQUEST_ID}).",
        "version=r0.8.0",
        CREATED_LINE,
    ]
    assert outputs(env) == live_outputs()
    assert_nothing_leaks(stdout, env)


def test_gives_up_after_about_ten_minutes(in_process, tmp_path):
    """Stop before the next wait would pass ten minutes and point at a re-run."""
    busy = (503, {"error": "unavailable", "request_id": REQUEST_ID})
    script(in_process, [busy] * 40)
    env = environment(in_process, tmp_path)
    delays = []
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.freeze(env, sleep=delays.append, clock=lambda: sum(delays))
    assert str(failure.value) == (
        "The release writer did not finish within 10 minutes (last attempt: HTTP 503 "
        f"error=unavailable request_id={REQUEST_ID}). Re-run the job to resume the "
        "same freeze."
    )
    assert sum(delays) < 600 <= sum(delays) + 30
    assert len(calls(in_process, RELEASE_PATH)) == len(delays) + 1
    assert outputs(env) == {}


@pytest.mark.parametrize(
    ("status", "body", "codes", "printed"),
    [
        (
            400,
            {"error": "invalid_request", "request_id": REQUEST_ID},
            "error=invalid_request",
            None,
        ),
        (
            401,
            {"error": "invalid_token", "request_id": REQUEST_ID},
            "error=invalid_token",
            None,
        ),
        (
            403,
            {
                "error": "access_denied",
                "reason": "ref_not_allowed",
                "request_id": REQUEST_ID,
                "message": "Start the code freeze from the configured source branch.",
            },
            "error=access_denied reason=ref_not_allowed",
            "Start the code freeze from the configured source branch.",
        ),
        (
            409,
            {
                "error": "refused",
                "reason": "release_branch_conflict",
                "existing": "e" * 40,
                "request_id": REQUEST_ID,
                "message": CONFLICT,
            },
            "error=refused reason=release_branch_conflict",
            CONFLICT,
        ),
        (
            409,
            {
                "error": "refused",
                "reason": "tip_moved",
                "tip": "f" * 40,
                "request_id": REQUEST_ID,
                "message": f"The source branch moved to {'f' * 40}. Dispatch again.",
            },
            "error=refused reason=tip_moved",
            f"The source branch moved to {'f' * 40}. Dispatch again.",
        ),
    ],
)
def test_refusals_fail_at_once_with_the_writers_message(
    stub, tmp_path, status, body, codes, printed
):
    """Print the writer's message verbatim after one attempt, or its codes without one."""
    script(stub, [(status, body), answer()])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert len(calls(stub, RELEASE_PATH)) == 1
    shas = "".join(
        f" {name}={body[name]}" for name in ("existing", "tip") if name in body
    )
    described = f"The release writer refused the request: HTTP {status} {codes} request_id={REQUEST_ID}{shas}."
    expected = (
        [described, f"::error::{printed}"] if printed else [f"::error::{described}"]
    )
    assert unmasked(result.stdout) == expected
    assert outputs(env) == {}
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    "reply",
    [
        (404, {"error": "not_found"}),
        (413, {"error": "invalid_request"}),
        (429, {"message": "Too Many Requests"}),
        (500, b"<html>boom</html>"),
        (307, b"", {"Location": "/elsewhere/github/release"}),
    ],
)
def test_other_final_statuses_fail_at_once(stub, tmp_path, reply):
    """Retry only the contract's statuses and never follow a redirect."""
    script(stub, [reply, answer()])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert [request.path for request in stub.requests] == [OIDC_PATH, RELEASE_PATH]
    assert unmasked(result.stdout)[-1].startswith(
        f"::error::The release writer refused the request: HTTP {reply[0]}"
    )
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("message", "printed"),
    [
        ("first line\n::warning::second", None),
        ("See https://127.0.0.1/stage for details.", None),
        ("x" * 1025, None),
        (42, None),
        ("", None),
        ("The cutoff is 100% on main.", "The cutoff is 100%25 on main."),
    ],
)
def test_unsafe_messages_fall_back_to_codes(stub, tmp_path, message, printed):
    """Print a message only as one escaped line that never names the writer host."""
    body = {"error": "refused", "reason": "cutoff_unresolved", "request_id": REQUEST_ID}
    script(stub, [(409, {**body, "message": message})])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    codes = f"HTTP 409 error=refused reason=cutoff_unresolved request_id={REQUEST_ID}"
    expected = (
        f"::error::{printed}"
        if printed
        else (f"::error::The release writer refused the request: {codes}.")
    )
    assert unmasked(result.stdout)[-1] == expected
    assert "::warning::second" not in result.stdout
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    "url_template",
    [
        "http://127.0.0.1:{port}/stage",
        "//127.0.0.1:{port}/stage",
        "https://user:secret@127.0.0.1:{port}/stage",  # pragma: allowlist secret
        "https://127.0.0.1:{port}/stage?stage=prod",
        "https://127.0.0.1:{port}/stage#prod",
        "https://127.0.0.1:99999/stage",
    ],
)
def test_url_must_be_plain_https(stub, tmp_path, url_template):
    """Refuse other schemes, credentials, queries and fragments without echoing the URL."""
    url = url_template.format(port=stub.server_address[1])
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=url)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::url must be an https base URL without credentials, query or "
        "fragment.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize("url", ["", "  ", None])
def test_empty_url_names_the_secret(stub, tmp_path, url):
    """Point at the secret the caller forgot to pass."""
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=url)
    result = run(env)
    assert result.returncode == 1
    assert (
        result.stdout == "::error::url is empty. Pass the OIDC_EXCHANGE_URL secret.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize(
    ("variable", "value"), [("DRY_RUN", "yes"), ("DRY_RUN", ""), ("HAS_SRC_DIR", "1")]
)
def test_boolean_inputs_must_be_true_or_false(stub, tmp_path, variable, value):
    """Refuse an ambiguous boolean before any request."""
    env = environment(stub, tmp_path, **{variable: value})
    result = run(env)
    assert result.returncode == 1
    name = variable.lower().replace("_", "-")
    assert result.stdout == f"::error::{name} must be true or false.\n"
    assert stub.requests == []


@pytest.mark.parametrize(
    "missing", ["ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
)
def test_missing_id_token_permission_is_explained(stub, tmp_path, missing):
    """Name the missing id-token permission before any request."""
    env = environment(stub, tmp_path, **{missing: None})
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::This job cannot request an OIDC token. Grant `id-token: write` to "
        "the job and, for a reusable workflow, to the calling job.\n"
    )
    assert stub.requests == []


def test_missing_oidc_token_stops_before_the_writer(stub, tmp_path):
    """Fail on a refused OIDC request without posting to the writer."""
    stub.routes[OIDC_PATH] = [(500, {"message": "boom"})]
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == "::error::GitHub did not issue an OIDC token (HTTP 500).\n"
    assert calls(stub, RELEASE_PATH) == []


def test_untrusted_certificate_is_refused(in_process, tmp_path, monkeypatch):
    """Verify TLS and name only the failure type, never the host."""
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
    script(in_process, [answer()])
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.freeze(env, sleep=lambda _: None)
    assert str(failure.value) == (
        "GitHub did not issue an OIDC token (SSLCertVerificationError)."
    )
    assert calls(in_process, RELEASE_PATH) == []


@pytest.mark.parametrize("repository", ["", "NVIDIA-NeMo/Gym/extra", "-x/y"])
def test_runner_repository_must_be_a_slug(stub, tmp_path, repository):
    """Refuse a malformed GITHUB_REPOSITORY before any request."""
    env = environment(stub, tmp_path, GITHUB_REPOSITORY=repository)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout.startswith("::error::GITHUB_REPOSITORY ")
    assert stub.requests == []
