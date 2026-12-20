# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the OIDC request action against local OIDC and request-route stubs.

One TLS server stands in for the runner's OIDC endpoint and both request routes. The client
trusts its throwaway certificate through ``SSL_CERT_FILE``, so every request runs over verified
HTTPS.
"""

import http.server
import importlib.util
import json
import os
import ssl
import subprocess
import sys
import threading
import urllib.error
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/oidc-request"
SCRIPT = ACTION / "oidc_request.py"
REQUEST_TOKEN = "runner-oidc-request-token"
ID_TOKENS = tuple(
    f"eyJhbGciOiJSUzI1NiJ9.eyJhdHRlbXB0Ijo{n}fQ.c2lnbmF0dXJl{n}"  # pragma: allowlist secret
    for n in range(4)
)
REQUEST_ID = "4f1c2a9e0b7d4e8f9a1b2c3d4e5f6a7b"
OIDC_PATH = "/oidc/idtoken"
SSO_PATH = "/stage/github/sso-member"
LOGINS = ["alice", "Bob", "svcnvidia-nemo-ci"]
MEMBERS = {"alice": True, "Bob": False, "svcnvidia-nemo-ci": True}
MEMBERS_OUTPUT = 'members={"alice":true,"Bob":false,"svcnvidia-nemo-ci":true}\n'
NVSKILLS_PATH = "/stage/github/nvskills-ci"
DROP = "drop"
WATCHED_SKIP = (
    "## NVSkills CI request\n\nSkipped: no changes under `skills/`, `team-skills/`, "
    "`rules/team-rules/`, or `plugins/`."
)
PROXY_VARIABLES = (
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
)


def load_client():
    """Import the action script as a module for in-process retry tests."""
    spec = importlib.util.spec_from_file_location("oidc_request_client", SCRIPT)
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
    """Serve the OIDC and route stubs over TLS on a free loopback port."""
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


def oidc_replies(count=4):
    """Issue a distinct OIDC token for each request, so each attempt's token is visible."""
    return [(200, {"count": 1, "value": token}) for token in ID_TOKENS[:count]]


def script(stub, path, replies, oidc=None):
    """Queue replies for the OIDC endpoint and one route."""
    stub.routes[OIDC_PATH] = oidc or oidc_replies()
    stub.routes[path] = replies


def member(value=True, **fields):
    """Build the membership route's 200 reply."""
    return (200, {"is_member": value, "request_id": REQUEST_ID, **fields})


def members(answers=MEMBERS, **fields):
    """Build the membership route's 200 reply to the logins form."""
    return (200, {"members": answers, "request_id": REQUEST_ID, **fields})


def answer(state, summary=""):
    """Build the NVSkills route's 200 reply."""
    return (200, {"state": state, "summary": summary, "request_id": REQUEST_ID})


def environment(stub, tmp_path, **overrides):
    """Build the step environment a GitHub runner would provide; ``None`` removes a variable."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SSL_CERT_FILE": stub.certificate,
        "ACTIONS_ID_TOKEN_REQUEST_URL": f"{stub.base}{OIDC_PATH}?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": REQUEST_TOKEN,
        "OIDC_EXCHANGE_URL": f"{stub.base}/stage",
        "LOGINS": json.dumps(LOGINS),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    env.update(overrides)
    return {name: value for name, value in env.items() if value is not None}


def run(env, command):
    """Run the action script the way the composite step does."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), command],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def read(path):
    """Return a file's text, or ``None`` when the script never wrote it."""
    path = Path(path)
    return path.read_text() if path.exists() else None


def calls(stub, path):
    """Return the recorded requests to one route."""
    return [request for request in stub.requests if request.path == path]


def sent_tokens(stub, path):
    """Return the OIDC token each request to a route carried."""
    return [json.loads(request.body)["id_token"] for request in calls(stub, path)]


def assert_nothing_leaks(output, env):
    """Allow each OIDC token only in its own mask line, and never print the URL or host."""
    for line in output.splitlines():
        for token in ID_TOKENS:
            if token in line:
                assert line == f"::add-mask::{token}"
    for value in (
        REQUEST_TOKEN,
        env.get("OIDC_EXCHANGE_URL") or "\0",
        "127.0.0.1",
        "/stage",
    ):
        assert value not in output


def test_membership_sends_only_the_token_to_the_route(stub, tmp_path):
    """Request the fixed audience, post exactly the OIDC token and publish is_member."""
    script(stub, SSO_PATH, [member(True)])
    env = environment(stub, tmp_path)
    result = run(env, "sso-member")
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert read(env["GITHUB_OUTPUT"]) == "is_member=true\n"
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        f"NVIDIA SSO membership: is_member=true (request_id={REQUEST_ID}).\n"
    )
    (oidc,) = calls(stub, OIDC_PATH)
    assert oidc.query["audience"] == ["nvidia-nemo-oidc-exchange"]
    assert oidc.headers["Authorization"] == f"Bearer {REQUEST_TOKEN}"
    (posted,) = calls(stub, SSO_PATH)
    assert posted.method == "POST"
    assert json.loads(posted.body) == {"id_token": ID_TOKENS[0]}
    assert posted.headers["Content-Type"] == "application/json"
    assert posted.headers["Content-Length"] == str(len(posted.body))
    assert posted.headers.get("Transfer-Encoding") is None
    assert_nothing_leaks(result.stdout, env)


def test_non_member_is_published_as_false(stub, tmp_path):
    """Map the JSON false to today's string output."""
    script(stub, SSO_PATH, [member(False)])
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=f"{stub.base}/stage/")
    result = run(env, "sso-member")
    assert result.returncode == 0, result.stdout
    assert read(env["GITHUB_OUTPUT"]) == "is_member=false\n"
    assert len(calls(stub, SSO_PATH)) == 1


@pytest.mark.parametrize("value", ["true", 1, None, "missing"])
def test_membership_without_a_boolean_fails(stub, tmp_path, value):
    """Publish nothing unless the route answers a JSON boolean."""
    reply = member(value) if value != "missing" else (200, {"request_id": REQUEST_ID})
    script(stub, SSO_PATH, [reply])
    env = environment(stub, tmp_path)
    result = run(env, "sso-member")
    assert result.returncode == 1
    assert read(env["GITHUB_OUTPUT"]) is None
    assert result.stdout.endswith(
        "::error::The OIDC exchange service answered no is_member boolean "
        f"(request_id={REQUEST_ID}).\n"
    )


@pytest.mark.parametrize(
    ("status", "body", "printed"),
    [
        (
            400,
            {"error": "invalid_request", "request_id": REQUEST_ID},
            f"HTTP 400 error=invalid_request request_id={REQUEST_ID}",
        ),
        (
            401,
            {"error": "invalid_token", "request_id": REQUEST_ID},
            f"HTTP 401 error=invalid_token request_id={REQUEST_ID}",
        ),
        (
            403,
            {
                "error": "access_denied",
                "reason": "ref_not_allowed",
                "request_id": REQUEST_ID,
            },
            f"HTTP 403 error=access_denied reason=ref_not_allowed request_id={REQUEST_ID}",
        ),
        (
            405,
            {"error": "method_not_allowed", "request_id": REQUEST_ID},
            f"HTTP 405 error=method_not_allowed request_id={REQUEST_ID}",
        ),
        (
            413,
            {"error": "invalid_request", "request_id": REQUEST_ID},
            f"HTTP 413 error=invalid_request request_id={REQUEST_ID}",
        ),
        (500, b"<html>internal</html>", "HTTP 500"),
    ],
)
@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("sso-member", SSO_PATH),
        ("sso-logins", SSO_PATH),
        ("nvskills-ci", NVSKILLS_PATH),
    ],
)
def test_refusals_fail_once_with_their_codes(
    stub, tmp_path, command, path, status, body, printed
):
    """Fail at once on a status that is never retried and print only its plain codes."""
    script(stub, path, [(status, body)])
    env = environment(stub, tmp_path)
    result = run(env, command)
    assert result.returncode == 1
    assert len(calls(stub, path)) == 1
    suffix = (
        " The request may have been carried out, so it is not sent again."
        if command == "nvskills-ci" and status >= 500
        else ""
    )
    assert result.stdout.endswith(
        f"::error::The OIDC exchange service refused the request: {printed}.{suffix}\n"
    )
    assert read(env["GITHUB_OUTPUT"]) is None
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("body", "printed"),
    [
        (
            {"error": "https://127.0.0.1/stage", "request_id": "a.b"},
            "error=<invalid> request_id=<invalid>",
        ),
        ({"error": "x\n::set-output name=is_member::true"}, "error=<invalid>"),
        (
            {"error": "access_denied", "reason": "50%"},
            "error=access_denied reason=<invalid>",
        ),
        ({"error": ["access_denied"]}, "error=<invalid>"),
    ],
)
def test_error_passthrough_prints_only_plain_codes(stub, tmp_path, body, printed):
    """Replace host-shaped, multi-line or non-string codes so the ::error:: line stays safe."""
    script(stub, SSO_PATH, [(403, body)])
    env = environment(stub, tmp_path)
    result = run(env, "sso-member")
    assert result.returncode == 1
    assert result.stdout.endswith(
        f"::error::The OIDC exchange service refused the request: HTTP 403 {printed}.\n"
    )
    assert result.stdout.count("\n::") == 1
    assert_nothing_leaks(result.stdout, env)


def test_error_lines_are_escaped():
    """Escape percent signs and line breaks like the Actions toolkit does."""
    assert CLIENT.escape("50%\r\n::x") == "50%25%0D%0A::x"


@pytest.mark.parametrize("status", [502, 503, 504])
def test_membership_retries_with_a_fresh_token(in_process, tmp_path, capsys, status):
    """Post the idempotent lookup again after a gateway error, each time with a new token."""
    unavailable = (status, {"error": "unavailable", "request_id": REQUEST_ID})
    script(in_process, SSO_PATH, [unavailable, unavailable, member(True)])
    env = environment(in_process, tmp_path)
    waits = []
    assert CLIENT.sso_member(env, sleep=waits.append) == 0
    assert waits == [2, 4]
    assert sent_tokens(in_process, SSO_PATH) == list(ID_TOKENS[:3])
    assert len(calls(in_process, OIDC_PATH)) == 3
    assert read(env["GITHUB_OUTPUT"]) == "is_member=true\n"
    out = capsys.readouterr().out
    assert out.count("::warning::OIDC exchange service attempt") == 2
    assert (
        f"attempt 1/3 failed: HTTP {status} error=unavailable request_id={REQUEST_ID}."
        in out
    )
    assert_nothing_leaks(out, env)


def test_membership_retries_stop_after_three_attempts(in_process, tmp_path, capsys):
    """Give up after three gateway errors and report the last one."""
    unavailable = (503, {"error": "unavailable", "request_id": REQUEST_ID})
    script(in_process, SSO_PATH, [unavailable] * 3)
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError, match="HTTP 503 error=unavailable"):
        CLIENT.sso_member(env, sleep=lambda _: None)
    assert len(calls(in_process, SSO_PATH)) == 3
    assert read(env["GITHUB_OUTPUT"]) is None


def test_membership_retries_a_broken_response(in_process, tmp_path, capsys):
    """Post the lookup again when the connection closes without an answer."""
    script(in_process, SSO_PATH, [DROP, member(False)])
    env = environment(in_process, tmp_path)
    assert CLIENT.sso_member(env, sleep=lambda _: None) == 0
    assert sent_tokens(in_process, SSO_PATH) == list(ID_TOKENS[:2])
    assert read(env["GITHUB_OUTPUT"]) == "is_member=false\n"


def test_persistent_transport_failure_names_only_the_error_type(in_process, tmp_path):
    """Report a service that never answers by error type, without its host."""
    script(in_process, SSO_PATH, [DROP] * 3)
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError) as raised:
        CLIENT.sso_member(env, sleep=lambda _: None)
    assert str(raised.value) == (
        "Could not reach the OIDC exchange service after 3 attempts (RemoteDisconnected)."
    )


def test_untrusted_certificate_is_refused(in_process, tmp_path, monkeypatch):
    """Never post the token to a server whose certificate does not verify."""
    script(in_process, SSO_PATH, [member(True)] * 3)
    env = environment(in_process, tmp_path)
    monkeypatch.setattr(CLIENT, "oidc_token", lambda environ, sleep: ID_TOKENS[0])
    monkeypatch.setenv("SSL_CERT_FILE", os.devnull)
    with pytest.raises(
        CLIENT.ActionError, match=r"after 3 attempts \(SSLCertVerificationError\)"
    ):
        CLIENT.sso_member(env, sleep=lambda _: None)
    assert calls(in_process, SSO_PATH) == []


def test_logins_lookup_sends_the_logins_and_publishes_members(stub, tmp_path):
    """Post the OIDC token with the logins and publish one boolean per login, naming none."""
    script(stub, SSO_PATH, [members()])
    env = environment(stub, tmp_path)
    result = run(env, "sso-logins")
    assert result.returncode == 0, result.stdout
    assert result.stderr == ""
    assert read(env["GITHUB_OUTPUT"]) == MEMBERS_OUTPUT
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        f"NVIDIA SSO membership: answered for 3 logins (request_id={REQUEST_ID}).\n"
    )
    (oidc,) = calls(stub, OIDC_PATH)
    assert oidc.query["audience"] == ["nvidia-nemo-oidc-exchange"]
    assert oidc.headers["Authorization"] == f"Bearer {REQUEST_TOKEN}"
    (posted,) = calls(stub, SSO_PATH)
    assert posted.method == "POST"
    assert json.loads(posted.body) == {"id_token": ID_TOKENS[0], "logins": LOGINS}
    assert posted.headers["Content-Type"] == "application/json"
    assert posted.headers["Content-Length"] == str(len(posted.body))
    assert posted.headers.get("Transfer-Encoding") is None
    assert not any(login in result.stdout for login in LOGINS)
    assert_nothing_leaks(result.stdout, env)


def test_logins_are_sent_once_and_answers_kept_in_request_order(stub, tmp_path):
    """Send each login once and publish the answers in the order the logins were given."""
    script(stub, SSO_PATH, [members(dict(reversed(MEMBERS.items())))])
    env = environment(stub, tmp_path, LOGINS=json.dumps([*LOGINS, "alice"]))
    result = run(env, "sso-logins")
    assert result.returncode == 0, result.stdout
    (posted,) = calls(stub, SSO_PATH)
    assert json.loads(posted.body)["logins"] == LOGINS
    assert read(env["GITHUB_OUTPUT"]) == MEMBERS_OUTPUT


@pytest.mark.parametrize(
    "logins",
    [
        None,
        "",
        "not json",
        "{}",
        "[]",
        '"alice"',
        "[1]",
        '[""]',
        '[["alice"]]',
        '["alice", null]',
        '["a\\nb"]',
        '["a\\tb"]',
    ],
)
def test_logins_must_be_a_json_array_of_logins(stub, tmp_path, logins):
    """Post nothing unless the input names at least one login, each a printable string."""
    env = environment(stub, tmp_path, LOGINS=logins)
    result = run(env, "sso-logins")
    assert result.returncode == 1
    assert result.stdout == (
        "::error::logins must be a non-empty JSON array of GitHub logins.\n"
    )
    assert stub.requests == []
    assert read(env["GITHUB_OUTPUT"]) is None


@pytest.mark.parametrize(
    "answers",
    [
        "missing",
        None,
        [["alice", True], ["Bob", False], ["svcnvidia-nemo-ci", True]],
        {"alice": True, "Bob": False},
        {**MEMBERS, "mallory": True},
        {"alice": True, "bob": False, "svcnvidia-nemo-ci": True},
        {**MEMBERS, "Bob": "false"},
        {**MEMBERS, "Bob": 0},
        {**MEMBERS, "Bob": None},
    ],
)
def test_logins_answer_needs_one_boolean_per_login(stub, tmp_path, answers):
    """Publish nothing unless the answer holds exactly the requested logins, each a boolean."""
    reply = (
        (200, {"is_member": True, "request_id": REQUEST_ID})
        if answers == "missing"
        else members(answers)
    )
    script(stub, SSO_PATH, [reply])
    env = environment(stub, tmp_path)
    result = run(env, "sso-logins")
    assert result.returncode == 1
    assert read(env["GITHUB_OUTPUT"]) is None
    assert result.stdout.endswith(
        "::error::The OIDC exchange service answered no membership boolean for each "
        f"login (request_id={REQUEST_ID}).\n"
    )
    assert not any(login in result.stdout for login in LOGINS)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"members":{"alice":true,"Bob":false,"svcnvidia-nemo-ci":true,"Bob":true}}',
        b'{"members":{"alice":true,"Bob":true,"svcnvidia-nemo-ci":true},'
        b'"members":{"alice":true,"Bob":false,"svcnvidia-nemo-ci":true}}',
        b"[true, false, true]",
        b"<html>ok</html>",
    ],
)
def test_ambiguous_logins_answer_fails(stub, tmp_path, raw):
    """Refuse a repeated key, which plain JSON decoding would resolve to its last value."""
    script(stub, SSO_PATH, [(200, raw)])
    env = environment(stub, tmp_path)
    result = run(env, "sso-logins")
    assert result.returncode == 1
    assert read(env["GITHUB_OUTPUT"]) is None
    assert result.stdout.endswith(
        "::error::The OIDC exchange service answered no membership boolean for each "
        "login (request_id=<invalid>).\n"
    )


@pytest.mark.parametrize("status", [502, 503, 504])
def test_logins_lookup_retries_with_a_fresh_token(in_process, tmp_path, capsys, status):
    """Post the idempotent lookup again after a gateway error, each time with a new token."""
    unavailable = (status, {"error": "unavailable", "request_id": REQUEST_ID})
    script(in_process, SSO_PATH, [unavailable, unavailable, members()])
    env = environment(in_process, tmp_path)
    waits = []
    assert CLIENT.sso_logins(env, sleep=waits.append) == 0
    assert waits == [2, 4]
    assert sent_tokens(in_process, SSO_PATH) == list(ID_TOKENS[:3])
    posted = [json.loads(request.body) for request in calls(in_process, SSO_PATH)]
    assert [body["logins"] for body in posted] == [LOGINS] * 3
    assert read(env["GITHUB_OUTPUT"]) == MEMBERS_OUTPUT
    out = capsys.readouterr().out
    assert out.count("::warning::OIDC exchange service attempt") == 2
    assert_nothing_leaks(out, env)


@pytest.mark.parametrize(
    ("replies", "message"),
    [
        (
            [(503, {"error": "unavailable", "request_id": REQUEST_ID})] * 3,
            "The OIDC exchange service refused the request: HTTP 503 error=unavailable "
            f"request_id={REQUEST_ID}.",
        ),
        (
            [DROP] * 3,
            "Could not reach the OIDC exchange service after 3 attempts "
            "(RemoteDisconnected).",
        ),
    ],
)
def test_logins_lookup_fails_after_three_attempts(
    in_process, tmp_path, capsys, replies, message
):
    """Fail the step, and publish nothing, when the service never answers."""
    script(in_process, SSO_PATH, replies)
    env = environment(in_process, tmp_path)
    assert CLIENT.main(["sso-logins"], env) == 1
    assert len(calls(in_process, SSO_PATH)) == 3
    assert read(env["GITHUB_OUTPUT"]) is None
    assert capsys.readouterr().out.endswith(f"::error::{message}\n")


@pytest.mark.parametrize(
    ("issue_number", "comment_id", "fields"),
    [
        ("812", "3456789012", {"issue_number": 812, "comment_id": 3456789012}),
        ("", "", {}),
        (None, None, {}),
        ("0", "-1", {}),
        ("812abc", "1e3", {}),
        ("812", "", {"issue_number": 812}),
    ],
)
def test_nvskills_sends_comment_ids_as_integers(
    stub, tmp_path, issue_number, comment_id, fields
):
    """Send a comment run's IDs as JSON integers and leave out what a push run lacks."""
    script(stub, NVSKILLS_PATH, [answer("dispatched")])
    env = environment(stub, tmp_path, ISSUE_NUMBER=issue_number, COMMENT_ID=comment_id)
    result = run(env, "nvskills-ci")
    assert result.returncode == 0, result.stdout
    (posted,) = calls(stub, NVSKILLS_PATH)
    assert json.loads(posted.body) == {"id_token": ID_TOKENS[0], **fields}
    assert posted.headers["Content-Length"] == str(len(posted.body))


def test_dispatch_prints_no_summary(stub, tmp_path):
    """Leave the step summary untouched when the request was dispatched."""
    script(stub, NVSKILLS_PATH, [answer("dispatched")])
    env = environment(stub, tmp_path, ISSUE_NUMBER="812", COMMENT_ID="3456789012")
    result = run(env, "nvskills-ci")
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        f"NVSkills CI request dispatched (request_id={REQUEST_ID}).\n"
    )
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert_nothing_leaks(result.stdout, env)


@pytest.mark.parametrize(
    ("state", "summary", "exit_code"),
    [
        ("refused", "Pull request number could not be resolved.", 1),
        ("refused", "Requester must have maintain or admin permission", 1),
        (
            "refused",
            "Comment 3456789012 is not a /nvskills-ci request by octocat on pull request #812.",
            1,
        ),
        (
            "skipped",
            "No open pull request is associated with the signature commit; skipping dispatch.",
            0,
        ),
        (
            "skipped",
            "Push is not the configured NVSkills signature commit; skipping dispatch.",
            0,
        ),
        (
            "skipped",
            "Push actor octocat is not the configured NVSkills signing actor; skipping dispatch.",
            0,
        ),
        ("skipped", WATCHED_SKIP, 0),
    ],
)
def test_nvskills_replays_todays_messages_and_exit_codes(
    stub, tmp_path, state, summary, exit_code
):
    """Print the verbatim summary, write it to the step summary and fail only on refused."""
    script(stub, NVSKILLS_PATH, [answer(state, summary)])
    env = environment(stub, tmp_path)
    result = run(env, "nvskills-ci")
    assert result.returncode == exit_code
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        f"{summary}\n"
        f"NVSkills CI request {state} (request_id={REQUEST_ID}).\n"
    )
    assert read(env["GITHUB_STEP_SUMMARY"]) == summary + "\n"
    assert "::error::" not in result.stdout


def test_step_summary_is_appended(stub, tmp_path):
    """Keep what earlier steps wrote to the step summary."""
    script(stub, NVSKILLS_PATH, [answer("skipped", WATCHED_SKIP)])
    env = environment(stub, tmp_path)
    Path(env["GITHUB_STEP_SUMMARY"]).write_text("earlier\n")
    assert run(env, "nvskills-ci").returncode == 0
    assert read(env["GITHUB_STEP_SUMMARY"]) == "earlier\n" + WATCHED_SKIP + "\n"


@pytest.mark.parametrize(
    "summary",
    [
        "::add-mask::x",
        "fine\n  ::set-output name=a::b",
        "##[error]injected",
        "carriage\rreturn",
        "tab\tseparated",
        "names 127.0.0.1 here",
        "x" * 1025,
        "\n".join(["line"] * 9),
    ],
)
@pytest.mark.parametrize(("state", "exit_code"), [("refused", 1), ("skipped", 0)])
def test_unsafe_summary_is_withheld_and_keeps_the_exit_code(
    stub, tmp_path, summary, state, exit_code
):
    """Never print a workflow command, a control character or the host from the service."""
    script(stub, NVSKILLS_PATH, [answer(state, summary)])
    env = environment(stub, tmp_path)
    result = run(env, "nvskills-ci")
    assert result.returncode == exit_code
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        "::warning::The OIDC exchange service answered a summary that is not safe to print "
        f"(request_id={REQUEST_ID}).\n"
        f"NVSkills CI request {state} (request_id={REQUEST_ID}).\n"
    )
    assert read(env["GITHUB_STEP_SUMMARY"]) is None


@pytest.mark.parametrize(
    "body",
    [
        {"state": "queued", "summary": "", "request_id": REQUEST_ID},
        {"state": "dispatched", "request_id": REQUEST_ID},
        {"state": "skipped", "summary": None, "request_id": REQUEST_ID},
        {"request_id": REQUEST_ID},
    ],
)
def test_invalid_nvskills_answer_fails(stub, tmp_path, body):
    """Fail on a 200 that names no known state or carries no summary string."""
    script(stub, NVSKILLS_PATH, [(200, body)])
    env = environment(stub, tmp_path)
    result = run(env, "nvskills-ci")
    assert result.returncode == 1
    assert result.stdout.endswith(
        "::error::The OIDC exchange service answered no valid NVSkills CI state "
        f"(request_id={REQUEST_ID}).\n"
    )


@pytest.mark.parametrize("status", [502, 503, 504])
def test_nvskills_is_not_retried_after_a_gateway_error(stub, tmp_path, status):
    """Never post a request again that may already have dispatched NVSkills CI."""
    script(
        stub,
        NVSKILLS_PATH,
        [(status, {"error": "upstream_error", "request_id": REQUEST_ID})] * 3,
    )
    env = environment(stub, tmp_path)
    result = run(env, "nvskills-ci")
    assert result.returncode == 1
    assert len(calls(stub, NVSKILLS_PATH)) == 1
    assert "::warning::" not in result.stdout
    assert result.stdout.endswith(
        f"::error::The OIDC exchange service refused the request: HTTP {status} "
        f"error=upstream_error request_id={REQUEST_ID}. The request may have been carried "
        "out, so it is not sent again.\n"
    )


def test_nvskills_is_not_retried_after_a_broken_response(stub, tmp_path):
    """Treat a connection that closed after the request was sent as an unknown outcome."""
    script(stub, NVSKILLS_PATH, [DROP, answer("dispatched")])
    env = environment(stub, tmp_path)
    result = run(env, "nvskills-ci")
    assert result.returncode == 1
    assert len(calls(stub, NVSKILLS_PATH)) == 1
    assert result.stdout.endswith(
        "::error::The OIDC exchange service did not answer (RemoteDisconnected). The request "
        "may have been carried out, so it is not sent again.\n"
    )
    assert_nothing_leaks(result.stdout, env)


NOT_SENT_AGAIN = "The request may have been carried out, so it is not sent again."


def test_nvskills_send_failure_after_delivery_is_not_retried(
    in_process, tmp_path, monkeypatch, capsys
):
    """Fail after one delivery when the socket write fails once the service has the request."""
    script(in_process, NVSKILLS_PATH, [answer("dispatched")] * 3)
    env = environment(in_process, tmp_path)
    real_send = CLIENT.send

    def deliver_then_fail(request):
        """Deliver a route request, then fail the way a late socket write failure does."""
        reply = real_send(request)
        if request.full_url.endswith("/nvskills-ci"):
            raise urllib.error.URLError(BrokenPipeError())
        return reply

    monkeypatch.setattr(CLIENT, "send", deliver_then_fail)
    assert CLIENT.main(["nvskills-ci"], env) == 1
    assert len(calls(in_process, NVSKILLS_PATH)) == 1
    assert len(calls(in_process, OIDC_PATH)) == 1
    out = capsys.readouterr().out
    assert out == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        "::error::The OIDC exchange service did not answer (BrokenPipeError). "
        f"{NOT_SENT_AGAIN}\n"
    )
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert_nothing_leaks(out, env)


def test_nvskills_connect_failure_is_one_attempt(stub, tmp_path):
    """Make one attempt and fail when the service cannot be reached."""
    stub.routes[OIDC_PATH] = oidc_replies()
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL="https://127.0.0.1:1/stage")
    result = run(env, "nvskills-ci")
    assert result.returncode == 1
    assert len(calls(stub, OIDC_PATH)) == 1
    assert result.stdout == (
        f"::add-mask::{ID_TOKENS[0]}\n"
        "::error::The OIDC exchange service did not answer (ConnectionRefusedError). "
        f"{NOT_SENT_AGAIN}\n"
    )
    assert read(env["GITHUB_STEP_SUMMARY"]) is None
    assert_nothing_leaks(result.stdout, env)


def test_membership_retries_a_connect_failure(in_process, tmp_path):
    """Keep the idempotent lookup's three attempts when the service cannot be reached."""
    in_process.routes[OIDC_PATH] = oidc_replies()
    env = environment(
        in_process, tmp_path, OIDC_EXCHANGE_URL="https://127.0.0.1:1/stage"
    )
    waits = []
    with pytest.raises(CLIENT.ActionError) as raised:
        CLIENT.sso_member(env, sleep=waits.append)
    assert str(raised.value) == (
        "Could not reach the OIDC exchange service after 3 attempts (ConnectionRefusedError)."
    )
    assert waits == [2, 4]
    assert len(calls(in_process, OIDC_PATH)) == 3


@pytest.mark.parametrize(
    ("command", "route"),
    [
        ("sso-member", SSO_PATH),
        ("sso-logins", SSO_PATH),
        ("nvskills-ci", NVSKILLS_PATH),
    ],
)
def test_redirects_are_not_followed(stub, tmp_path, command, route):
    """Never send the OIDC token on to a Location header."""
    script(stub, route, [(302, b"", {"Location": f"{stub.base}/elsewhere"})])
    env = environment(stub, tmp_path)
    result = run(env, command)
    assert result.returncode == 1
    assert "HTTP 302" in result.stdout
    assert calls(stub, "/elsewhere") == []


@pytest.mark.parametrize(
    "missing", ["ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
)
@pytest.mark.parametrize("command", ["sso-member", "sso-logins", "nvskills-ci"])
def test_missing_id_token_permission_is_explained(stub, tmp_path, missing, command):
    """Name the missing id-token permission instead of failing obscurely."""
    env = environment(stub, tmp_path, **{missing: None})
    result = run(env, command)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::This job cannot request an OIDC token. Grant `id-token: write` to the job "
        "and, for a reusable workflow, to the calling job.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize(
    "oidc", [[(500, {})], [(200, {"value": "not a jwt"})], [(503, {})] * 3]
)
def test_missing_oidc_token_fails_before_posting(stub, tmp_path, oidc):
    """Post nothing when GitHub issues no well-formed OIDC token."""
    script(stub, SSO_PATH, [member(True)], oidc=oidc)
    env = environment(stub, tmp_path)
    result = run(env, "sso-member")
    assert result.returncode == 1
    assert "::error::GitHub did not issue an OIDC token (HTTP " in result.stdout
    assert calls(stub, SSO_PATH) == []


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/stage",
        "https://user:pass@127.0.0.1/stage",  # pragma: allowlist secret
        "https://127.0.0.1/stage?x=1",
        "https://127.0.0.1/stage#frag",
        "https://127.0.0.1:0/stage",
        "https://[::1/stage",
        "file:///etc/passwd",
    ],
)
def test_service_url_must_be_plain_https(stub, tmp_path, url):
    """Refuse a URL that is not plain https, without echoing it."""
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=url)
    result = run(env, "sso-member")
    assert result.returncode == 1
    assert result.stdout == (
        "::error::url must be an https base URL without credentials, query or fragment.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize("url", ["", "   ", None])
def test_empty_service_url_names_the_secret(stub, tmp_path, url):
    """Name the secret to pass when the URL is empty."""
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=url)
    result = run(env, "nvskills-ci")
    assert result.returncode == 1
    assert (
        result.stdout == "::error::url is empty. Pass the OIDC_EXCHANGE_URL secret.\n"
    )


def test_unknown_command_prints_usage(capsys):
    """Refuse a command the client does not know."""
    assert CLIENT.main(["mint"], {}) == 1
    assert capsys.readouterr().out == (
        "::error::Usage: oidc_request.py sso-member|sso-logins|nvskills-ci\n"
    )


def test_unexpected_errors_print_only_their_type(monkeypatch, capsys):
    """Never print a traceback that could quote the URL."""

    def explode(environ):
        """Fail the way an unforeseen bug would."""
        raise RuntimeError("https://internal.example/secret")

    monkeypatch.setitem(CLIENT.COMMANDS, "sso-member", explode)
    assert CLIENT.main(["sso-member"], {}) == 1
    assert capsys.readouterr().out == (
        "::error::Unexpected RuntimeError in the OIDC request action.\n"
    )


NVSKILLS_WORKFLOW = ROOT / ".github/workflows/_nvskills_request.yml"
PREFLIGHT_WORKFLOW = ROOT / ".github/workflows/_cicd_preflight.yml"
SIGNATURE_PUSH_IF = (
    "(github.event_name == 'push' &&\n"
    "  github.actor == (vars.NVSKILLS_SIGNATURE_PUSH_ACTOR || 'nv-skills-ci[bot]') &&\n"
    "  startsWith(github.event.head_commit.message, vars.NVSKILLS_SIGNATURE_COMMIT_TITLE "
    "|| 'Attach NVSkills validation signatures'))\n"
)
FORBIDDEN_TERMS = tuple(
    "".join(parts)
    for parts in (
        ("ci", "-events"),
        ("ci", "_events"),
        ("ci", "events"),
        ("nv", "park"),
        ("git", "lab"),
        ("nemo", "-ci"),
        ("token", "-broker"),
        ("amazon", "aws"),
    )
)


def manifest(path):
    """Load a workflow or action manifest with every scalar kept as a string."""
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def test_action_manifests_pass_inputs_as_data():
    """Run the isolated stdlib client with each input in its own variable."""
    sso = manifest(ACTION / "sso-member/action.yml")
    assert {name: spec.get("required") for name, spec in sso["inputs"].items()} == {
        "url": "true"
    }
    assert (
        sso["outputs"]["is_member"]["value"] == "${{ steps.lookup.outputs.is_member }}"
    )
    (step,) = sso["runs"]["steps"]
    assert step["env"] == {"OIDC_EXCHANGE_URL": "${{ inputs.url }}"}
    assert (
        step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/../oidc_request.py" sso-member'
    )
    logins = manifest(ACTION / "sso-logins/action.yml")
    assert {name: spec.get("required") for name, spec in logins["inputs"].items()} == {
        "url": "true",
        "logins": "true",
    }
    assert (
        logins["outputs"]["members"]["value"] == "${{ steps.lookup.outputs.members }}"
    )
    (step,) = logins["runs"]["steps"]
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "LOGINS": "${{ inputs.logins }}",
    }
    assert (
        step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/../oidc_request.py" sso-logins'
    )
    nvskills = manifest(ACTION / "nvskills-ci/action.yml")
    assert {
        name: spec.get("required") for name, spec in nvskills["inputs"].items()
    } == {
        "url": "true",
        "issue-number": "false",
        "comment-id": "false",
    }
    assert "outputs" not in nvskills
    (step,) = nvskills["runs"]["steps"]
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "ISSUE_NUMBER": "${{ inputs.issue-number }}",
        "COMMENT_ID": "${{ inputs.comment-id }}",
    }
    assert (
        step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/../oidc_request.py" nvskills-ci'
    )
    assert CLIENT.AUDIENCE == "nvidia-nemo-oidc-exchange"


def test_nvskills_workflow_runs_on_dispatch_or_signature_push():
    """Run on a dispatch or today's signature push, with an OIDC grant only."""
    workflow = manifest(NVSKILLS_WORKFLOW)
    contract = workflow["on"]["workflow_call"]
    assert set(contract) == {"inputs", "secrets"}
    assert {
        name: (spec["type"], spec["required"], spec["default"])
        for name, spec in contract["inputs"].items()
    } == {
        "pr-number": ("string", "false", ""),
        "comment-id": ("string", "false", ""),
    }
    assert {name: spec["required"] for name, spec in contract["secrets"].items()} == {
        "OIDC_EXCHANGE_URL": "true"
    }
    assert workflow["permissions"] == {}
    ((name, job),) = workflow["jobs"].items()
    assert name == "request"
    assert (
        job["if"] == "github.event_name == 'workflow_dispatch' || " + SIGNATURE_PUSH_IF
    )
    assert job["runs-on"] == "ubuntu-latest"
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    assert job["concurrency"] == {
        "group": "nvskills-ci-request-${{ github.repository }}-"
        "${{ inputs.pr-number || github.sha }}",
        "cancel-in-progress": "true",
    }
    validate, request = job["steps"]
    assert validate["if"] == "github.event_name == 'workflow_dispatch'"
    assert validate["env"] == {
        "PR_NUMBER": "${{ inputs.pr-number }}",
        "COMMENT_ID": "${{ inputs.comment-id }}",
    }
    assert "if" not in request
    assert request["uses"] == "$/.github/actions/oidc-request/nvskills-ci"
    assert request["with"] == {
        "url": "${{ secrets.OIDC_EXCHANGE_URL }}",
        "issue-number": "${{ inputs.pr-number }}",
        "comment-id": "${{ inputs.comment-id }}",
    }


def validate_dispatch(pr_number, comment_id):
    """Run the workflow's dispatch validation step with the given inputs."""
    (step,) = [
        step
        for step in manifest(NVSKILLS_WORKFLOW)["jobs"]["request"]["steps"]
        if step["name"] == "Validate the dispatched request"
    ]
    assert step["shell"] == "bash"
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        env={
            "PATH": os.environ["PATH"],
            "PR_NUMBER": pr_number,
            "COMMENT_ID": comment_id,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def test_dispatch_validation_accepts_numeric_ids():
    """Pass a dispatch whose pull request number and comment ID the client sends."""
    result = validate_dispatch("812", "3456789012")
    assert result.returncode == 0
    assert result.stdout == ""


BAD_PR_NUMBER = (
    "::error::Input pr-number must be a positive integer pull request number.\n"
)
BAD_COMMENT_ID = "::error::Input comment-id must be a positive integer comment ID.\n"


@pytest.mark.parametrize(
    ("pr_number", "comment_id", "message"),
    [
        ("", "3456789012", BAD_PR_NUMBER),
        ("0", "3456789012", BAD_PR_NUMBER),
        ("812abc", "3456789012", BAD_PR_NUMBER),
        ("812\n3", "3456789012", BAD_PR_NUMBER),
        (" 812", "3456789012", BAD_PR_NUMBER),
        ("1" * 19, "3456789012", BAD_PR_NUMBER),
        ("abc", "", BAD_PR_NUMBER),
        ("812", "", BAD_COMMENT_ID),
        ("812", "-1", BAD_COMMENT_ID),
        ("812", "1e3", BAD_COMMENT_ID),
        ("812", "$(id)", BAD_COMMENT_ID),
    ],
)
def test_dispatch_validation_fails_on_a_non_numeric_id(pr_number, comment_id, message):
    """Fail a dispatch with an ID the client would drop, naming the input and not its value."""
    result = validate_dispatch(pr_number, comment_id)
    assert result.returncode == 1
    assert result.stdout == message


def test_preflight_asks_the_service_and_keeps_is_member():
    """Drop the roster credential and feed the same is_member into runner selection."""
    text = PREFLIGHT_WORKFLOW.read_text()
    assert "NVIDIA_MANAGEMENT_ORG_PAT" not in text
    workflow = manifest(PREFLIGHT_WORKFLOW)
    contract = workflow["on"]["workflow_call"]
    assert {name: spec["required"] for name, spec in contract["secrets"].items()} == {
        "OIDC_EXCHANGE_URL": "false"
    }
    assert "sso_users_filename" in contract["inputs"]
    assert (
        contract["outputs"]["is_member"]["value"]
        == "${{ jobs.pre-flight.outputs.is_member }}"
    )
    job = workflow["jobs"]["pre-flight"]
    assert "permissions" not in job
    assert (
        job["outputs"]["is_member"]
        == "${{ steps.check-sso.outputs.is_member || 'false' }}"
    )
    steps = {step.get("id"): step for step in job["steps"]}
    check = steps["check-sso"]
    assert check["uses"] == "./ci-templates/.github/actions/oidc-request/sso-member"
    assert check["if"] == "${{ inputs.default_runner_prefix != '' }}"
    assert check["with"] == {"url": "${{ secrets.OIDC_EXCHANGE_URL }}"}
    select = steps["select_runner"]
    assert select["env"]["IS_MEMBER"] == "${{ steps.check-sso.outputs.is_member }}"
    assert select["if"] == check["if"]
    assert (ROOT / ".github/actions/check-nvidia-sso/action.yml").is_file()


def readme_sections():
    """Return the README sections that document these workflows."""
    text = (ROOT / "README.md").read_text()
    for heading in ("## Pre-flight SSO membership", "## NVSkills CI requests"):
        start = text.index(heading)
        end = text.find("\n## ", start + len(heading))
        yield heading, text[start : end if end != -1 else None]


def public_texts():
    """Yield each public surface this action owns, with its path as part of the text."""
    for path in sorted(ACTION.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            name = str(path.relative_to(ROOT))
            yield name, f"{name}\n{path.read_text()}"
    for path in (NVSKILLS_WORKFLOW, PREFLIGHT_WORKFLOW):
        yield str(path.relative_to(ROOT)), path.read_text()
    yield from readme_sections()


def test_public_surfaces_name_no_internal_systems():
    """Keep internal system and host names out of the public action, workflows and docs.

    The terms are assembled from fragments so this file does not carry them itself.
    """
    surfaces = dict(public_texts())
    assert len(surfaces) == 9
    hits = [
        (name, term)
        for name, text in surfaces.items()
        for term in FORBIDDEN_TERMS
        if term in text.lower()
    ]
    assert hits == []
