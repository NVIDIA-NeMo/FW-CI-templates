# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0
"""Exercise the OIDC exchange action against local OIDC, exchange and GitHub stubs.

One TLS server stands in for all three endpoints. The client trusts its throwaway
certificate through ``SSL_CERT_FILE``, so every exchange runs over verified HTTPS.
"""

import http.server
import importlib.util
import json
import os
import ssl
import subprocess
import sys
import threading
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/oidc-exchange"
SCRIPT = ACTION / "oidc_exchange.py"
REPOSITORY = "NVIDIA-NeMo/Gym"
REQUEST_TOKEN = "runner-oidc-request-token"
ID_TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJyZXBvIjoiTlZJRElBLU5lTW8vR3ltIn0.c2lnbmF0dXJl"  # pragma: allowlist secret
TOKEN = "ghs_" + "Exch4ngeT0k" * 3
EXPIRES = "2026-12-02T13:00:00Z"
REQUEST_ID = "4f1c2a9e0b7d4e8f9a1b2c3d4e5f6a7b"
OIDC_PATH = "/oidc/idtoken"
EXCHANGE_PATH = "/stage/github/token"
REVOKE_PATH = "/api/installation/token"
DROP = "drop"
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
    spec = importlib.util.spec_from_file_location("oidc_exchange_client", SCRIPT)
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

    do_GET = do_POST = do_DELETE = answer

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
    """Serve the OIDC, exchange and revoke stubs over TLS on a free loopback port."""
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


def grant(**fields):
    """Build the exchange service's 200 reply, overriding selected fields."""
    body = {
        "token": TOKEN,
        "expires_at": EXPIRES,
        "repository": REPOSITORY,
        "permissions": {"members": "read", "metadata": "read"},
        "request_id": REQUEST_ID,
    }
    body.update(fields)
    return (200, body)


def script(stub, exchange, oidc=None, revoke=None):
    """Queue replies for the three endpoints."""
    stub.routes[OIDC_PATH] = oidc or [(200, {"count": 1, "value": ID_TOKEN})]
    stub.routes[EXCHANGE_PATH] = exchange
    stub.routes[REVOKE_PATH] = revoke or [(204, b"")]


def environment(stub, tmp_path, **overrides):
    """Build the step environment a GitHub runner would provide; ``None`` removes a variable."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SSL_CERT_FILE": stub.certificate,
        "ACTIONS_ID_TOKEN_REQUEST_URL": f"{stub.base}{OIDC_PATH}?api-version=2.0",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": REQUEST_TOKEN,
        "OIDC_EXCHANGE_URL": f"{stub.base}/stage",
        "REQUESTED_PERMISSIONS": '{"members":"read"}',
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_API_URL": f"{stub.base}/api",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
    }
    env.update(overrides)
    return {name: value for name, value in env.items() if value is not None}


def run(env, command="mint", stdout=subprocess.PIPE):
    """Run the action script the way the composite step does."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), command],
        env=env,
        stdout=stdout,
        stderr=subprocess.PIPE,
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


def assert_nothing_leaks(result, env):
    """Allow each token only in its own mask line, and never print the URL or host."""
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    for secret in (TOKEN, ID_TOKEN):
        assert [line for line in lines if secret in line] in (
            [],
            [f"::add-mask::{secret}"],
        )
    for value in (
        REQUEST_TOKEN,
        env.get("OIDC_EXCHANGE_URL") or "\0",
        "127.0.0.1",
        "/stage",
    ):
        assert value not in result.stdout


def test_issues_masks_and_publishes_the_token(stub, tmp_path):
    """Send the fixed audience and exact body, then publish the verified token."""
    script(stub, [grant()])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert outputs(env) == {
        "token": TOKEN,
        "expires-at": EXPIRES,
        "request-id": REQUEST_ID,
    }
    (oidc,) = calls(stub, OIDC_PATH)
    assert oidc.method == "GET"
    assert oidc.query == {
        "api-version": ["2.0"],
        "audience": ["nvidia-nemo-oidc-exchange"],
    }
    assert oidc.headers["Authorization"] == f"Bearer {REQUEST_TOKEN}"
    (exchange,) = calls(stub, EXCHANGE_PATH)
    assert exchange.method == "POST"
    assert json.loads(exchange.body) == {
        "id_token": ID_TOKEN,
        "permissions": {"members": "read"},
    }
    assert exchange.headers["Content-Type"] == "application/json"
    assert exchange.headers.get_all("Content-Length") == [str(len(exchange.body))]
    assert exchange.headers["Transfer-Encoding"] is None
    assert calls(stub, REVOKE_PATH) == []
    assert (
        f'Issued an App token for {REPOSITORY} with permissions {{"members": "read", '
        f'"metadata": "read"}}, expiring {EXPIRES} (request_id={REQUEST_ID}).'
    ) in result.stdout
    assert_nothing_leaks(result, env)


def test_mask_line_precedes_the_output_write(stub, tmp_path):
    """Interleave stdout and GITHUB_OUTPUT in one file to observe the write order."""
    script(stub, [grant()])
    combined = tmp_path / "combined"
    env = environment(stub, tmp_path, GITHUB_OUTPUT=str(combined))
    with combined.open("a") as stdout:
        result = run(env, stdout=stdout)
    assert result.returncode == 0
    lines = combined.read_text().splitlines()
    assert lines.index(f"::add-mask::{ID_TOKEN}") < lines.index(f"::add-mask::{TOKEN}")
    assert lines.index(f"::add-mask::{TOKEN}") < lines.index(f"token={TOKEN}")


def test_exchange_url_trailing_slash_keeps_the_token_path(stub, tmp_path):
    """Append exactly one /github/token to the stage path."""
    script(stub, [grant()])
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=f"{stub.base}/stage/")
    assert run(env).returncode == 0
    assert len(calls(stub, EXCHANGE_PATH)) == 1


@pytest.mark.parametrize(
    ("status", "error", "reason"),
    [
        (400, "invalid_request", None),
        (401, "invalid_token", None),
        (403, "access_denied", "ref_not_allowed"),
        (413, "invalid_request", None),
    ],
)
def test_refusals_are_not_retried(stub, tmp_path, status, error, reason):
    """Print only status, error, reason and request ID after a single attempt."""
    body = {"error": error, "request_id": REQUEST_ID}
    if reason:
        body["reason"] = reason
    script(stub, [(status, body), grant()])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert len(calls(stub, EXCHANGE_PATH)) == 1
    fields = f"error={error}" + (f" reason={reason}" if reason else "")
    assert result.stdout.splitlines() == [
        f"::add-mask::{ID_TOKEN}",
        "::error::The OIDC exchange service refused the request: "
        f"HTTP {status} {fields} request_id={REQUEST_ID}.",
    ]
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    ("body", "printed"),
    [
        (
            {"error": "access_denied", "reason": "exchange.example.invalid"},
            "error=access_denied reason=<invalid>",
        ),
        (
            {
                "error": "access_denied",
                "request_id": "https://exchange.example.invalid/x",
            },
            "error=access_denied request_id=<invalid>",
        ),
        (
            {"error": "exchange.example.invalid:443", "reason": "ref_not_allowed"},
            "error=<invalid> reason=ref_not_allowed",
        ),
        (
            {
                "error": "access_denied",
                "reason": "permissions_not_allowed",
                "request_id": "9f0e8d7c6b5a4f3e8d2c1b0a99887766",
            },
            "error=access_denied reason=permissions_not_allowed "
            "request_id=9f0e8d7c6b5a4f3e8d2c1b0a99887766",
        ),
    ],
)
def test_refusal_fields_never_print_host_shaped_values(stub, tmp_path, body, printed):
    """Print exchange error codes and hex request IDs, and hide anything with a dot, colon or slash."""
    script(stub, [(403, body)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout.splitlines()[-1] == (
        f"::error::The OIDC exchange service refused the request: HTTP 403 {printed}."
    )
    assert "exchange.example" not in result.stdout
    assert_nothing_leaks(result, env)


def test_unavailable_exchange_is_retried_then_succeeds(in_process, tmp_path, capsys):
    """Retry 502 and 503 with backoff and keep the first token that arrives."""
    script(
        in_process,
        [
            (502, {"error": "upstream_error", "request_id": "a1"}),
            (503, {"error": "unavailable", "request_id": "a2"}),
            grant(),
        ],
    )
    env = environment(in_process, tmp_path)
    delays = []
    CLIENT.mint(env, sleep=delays.append)
    assert delays == [1, 2]
    assert len(calls(in_process, EXCHANGE_PATH)) == 3
    assert outputs(env)["token"] == TOKEN
    warnings = [
        line for line in capsys.readouterr().out.splitlines() if "::warning::" in line
    ]
    assert warnings == [
        "::warning::OIDC exchange service attempt 1/3 failed: HTTP 502.",
        "::warning::OIDC exchange service attempt 2/3 failed: HTTP 503.",
    ]


def test_retries_stop_after_three_attempts(in_process, tmp_path):
    """Report the last refusal once every attempt was unavailable."""
    busy = (503, {"error": "unavailable", "request_id": REQUEST_ID})
    script(in_process, [busy, busy, busy, grant()])
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError, match="HTTP 503 error=unavailable"):
        CLIENT.mint(env, sleep=lambda _: None)
    assert len(calls(in_process, EXCHANGE_PATH)) == 3
    assert outputs(env) == {}


def test_transport_failures_are_retried(in_process, tmp_path):
    """Retry a dropped connection and succeed on the next attempt."""
    script(in_process, [DROP, grant()])
    env = environment(in_process, tmp_path)
    CLIENT.mint(env, sleep=lambda _: None)
    assert len(calls(in_process, EXCHANGE_PATH)) == 2
    assert outputs(env)["token"] == TOKEN


def test_persistent_transport_failure_names_only_the_error_type(in_process, tmp_path):
    """Give up after three dropped connections without describing the endpoint."""
    script(in_process, [DROP, DROP, DROP])
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.mint(env, sleep=lambda _: None)
    message = str(failure.value)
    assert message.startswith(
        "Could not reach the OIDC exchange service after 3 attempts ("
    )
    assert "127.0.0.1" not in message and "/stage" not in message
    assert len(calls(in_process, EXCHANGE_PATH)) == 3


def test_untrusted_certificate_is_refused(in_process, tmp_path, monkeypatch):
    """Verify TLS and name only the failure type, never the host."""
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
    script(in_process, [grant()])
    env = environment(in_process, tmp_path)
    with pytest.raises(CLIENT.ActionError) as failure:
        CLIENT.mint(env, sleep=lambda _: None)
    assert str(failure.value) == (
        "Could not reach the GitHub OIDC token service after 3 attempts "
        "(SSLCertVerificationError)."
    )
    assert calls(in_process, EXCHANGE_PATH) == []


@pytest.mark.parametrize(
    "returned",
    [
        "NVIDIA-NeMo/RL",
        "nvidia-nemo/gym",
        None,
        "exchange.example.invalid",
        "https://exchange.example.invalid/NVIDIA-NeMo/Gym",
    ],
)
def test_repository_mismatch_revokes_and_fails(stub, tmp_path, returned):
    """Revoke a token for any other repository and never echo the returned value."""
    script(stub, [grant(repository=returned)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    (revoke,) = calls(stub, REVOKE_PATH)
    assert revoke.method == "DELETE"
    assert revoke.headers["Authorization"] == f"Bearer {TOKEN}"
    assert revoke.headers["X-GitHub-Api-Version"] == "2022-11-28"
    assert result.stdout.splitlines()[-1] == (
        f"::error::Repository mismatch: the token is not for {REPOSITORY}. "
        f"The token was revoked (request_id={REQUEST_ID})."
    )
    assert "exchange.example" not in result.stdout
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    "granted",
    [
        {"members": "write", "metadata": "read"},
        {"members": "read", "metadata": "read", "pull_requests": "write"},
        {"members": "read", "metadata": "write"},
        {"members": "read", "contents": "read"},
        {"metadata": "read"},
        {},
        "members:read",
    ],
)
def test_permission_mismatch_revokes_and_fails(stub, tmp_path, granted):
    """Refuse a broader, narrower or different grant, including any other metadata level."""
    script(stub, [grant(permissions=granted)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert len(calls(stub, REVOKE_PATH)) == 1
    assert (
        'not the requested {"members": "read"}. The token was revoked' in result.stdout
    )
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    ("requested", "granted"),
    [
        ('{"members":"read"}', {"members": "read", "metadata": "read"}),
        ('{"members":"read"}', {"members": "read"}),
        (
            '{"metadata":"read","members":"read"}',
            {"members": "read", "metadata": "read"},
        ),
        ('{"pull_requests":"write"}', {"pull_requests": "write", "metadata": "read"}),
    ],
)
def test_metadata_read_is_the_only_tolerated_addition(
    stub, tmp_path, requested, granted
):
    """Accept the requested set, with or without the metadata read GitHub adds."""
    script(stub, [grant(permissions=granted)])
    env = environment(stub, tmp_path, REQUESTED_PERMISSIONS=requested)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert json.loads(calls(stub, EXCHANGE_PATH)[0].body)["permissions"] == json.loads(
        requested
    )
    assert calls(stub, REVOKE_PATH) == []


@pytest.mark.parametrize("revoke", [(401, {"message": "Bad credentials"}), DROP])
def test_failed_revoke_of_a_mismatched_token_still_fails(stub, tmp_path, revoke):
    """Warn about the unconfirmed revoke and keep the step red."""
    script(stub, [grant(repository="NVIDIA-NeMo/RL")], revoke=[revoke])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert "::warning::Could not revoke the App token (" in result.stdout
    assert "The token could not be revoked" in result.stdout
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    ("fields", "problem", "shown_request_id"),
    [
        (
            {"expires_at": "2026-12-02T13:00:00Z\n::warning::x"},
            "expires_at",
            REQUEST_ID,
        ),
        (
            {"expires_at": "https://exchange.example.invalid/x"},
            "expires_at",
            REQUEST_ID,
        ),
        ({"expires_at": "2026-13-02T13:00:00Z"}, "expires_at", REQUEST_ID),
        ({"expires_at": "2026-12-02T13:00:00+00:00"}, "expires_at", REQUEST_ID),
        ({"expires_at": 1764680400}, "expires_at", REQUEST_ID),
        ({"request_id": None}, "request_id", "<invalid>"),
        ({"request_id": "exchange.example.invalid"}, "request_id", "<invalid>"),
        ({"request_id": "req:exchange.example.invalid/1"}, "request_id", "<invalid>"),
    ],
)
def test_invalid_response_fields_revoke_the_token(
    stub, tmp_path, fields, problem, shown_request_id
):
    """Revoke and fail on a malformed expiry or request ID, and never print the value."""
    script(stub, [grant(**fields)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert len(calls(stub, REVOKE_PATH)) == 1
    assert result.stdout.splitlines()[-1] == (
        f"::error::The exchange response has no valid {problem}. The token was revoked "
        f"(request_id={shown_request_id})."
    )
    assert "::warning::x" not in result.stdout
    assert "exchange.example" not in result.stdout
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    ("expires_at", "request_id"),
    [
        ("2026-12-02T13:00:00Z", REQUEST_ID),
        ("2026-12-31T23:59:59.123456Z", "4f1c2a9e-0b7d-4e8f-9a1b-2c3d4e5f6a7b"),
        ("2028-02-29T00:00:00Z", "req_01J9Z"),
    ],
)
def test_valid_response_fields_are_published(stub, tmp_path, expires_at, request_id):
    """Accept GitHub's UTC expiry and hex, UUID or code-shaped request IDs."""
    script(stub, [grant(expires_at=expires_at, request_id=request_id)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 0, result.stdout
    assert outputs(env) == {
        "token": TOKEN,
        "expires-at": expires_at,
        "request-id": request_id,
    }
    assert f"expiring {expires_at} (request_id={request_id})." in result.stdout
    assert calls(stub, REVOKE_PATH) == []


@pytest.mark.parametrize(
    "repository", ["", "exchange.example.invalid", "NVIDIA-NeMo/Gym/extra", "-x/y"]
)
def test_runner_repository_must_be_a_slug(stub, tmp_path, repository):
    """Refuse a malformed GITHUB_REPOSITORY before any request."""
    env = environment(stub, tmp_path, GITHUB_REPOSITORY=repository)
    result = run(env)
    assert result.returncode == 1
    assert stub.requests == []
    assert "exchange.example" not in result.stdout


@pytest.mark.parametrize("token", ["", None, "ghs_abc\n::add-mask::x", "ghs abc"])
def test_malformed_token_is_neither_masked_nor_published(stub, tmp_path, token):
    """Refuse a token that cannot be masked as one line."""
    script(stub, [grant(token=token)])
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert "returned no usable token" in result.stdout
    assert [line for line in result.stdout.splitlines() if "ghs_abc" in line] == []
    assert calls(stub, REVOKE_PATH) == []
    assert outputs(env) == {}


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


@pytest.mark.parametrize(
    "url_template",
    [
        "http://127.0.0.1:{port}/stage",
        "ftp://127.0.0.1:{port}/stage",
        "//127.0.0.1:{port}/stage",
        "https://user:secret@127.0.0.1:{port}/stage",  # pragma: allowlist secret
        "https://127.0.0.1:{port}/stage?stage=prod",
        "https://127.0.0.1:{port}/stage#prod",
        "https://127.0.0.1:99999/stage",
        "https:///stage",
    ],
)
def test_exchange_url_must_be_plain_https(stub, tmp_path, url_template):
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
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize("url", ["", "  \n", None])
def test_empty_exchange_url_names_the_secret(stub, tmp_path, url):
    """Point at the secret the caller forgot to pass."""
    env = environment(stub, tmp_path, OIDC_EXCHANGE_URL=url)
    result = run(env)
    assert result.returncode == 1
    assert result.stdout == (
        "::error::url is empty. Pass the OIDC_EXCHANGE_URL secret.\n"
    )
    assert stub.requests == []


@pytest.mark.parametrize(
    "permissions",
    [
        "",
        "members",
        "[]",
        "{}",
        '{"members":"admin"}',
        '{"members":["read"]}',
        '{"Members":"read"}',
        '{"members":"read","members":"write"}',
    ],
)
def test_permissions_input_must_be_a_permission_object(stub, tmp_path, permissions):
    """Refuse malformed permission requests before contacting GitHub."""
    env = environment(stub, tmp_path, REQUESTED_PERMISSIONS=permissions)
    result = run(env)
    assert result.returncode == 1
    assert "::error::permissions must be a non-empty JSON object" in result.stdout
    assert stub.requests == []


@pytest.mark.parametrize("route", [OIDC_PATH, EXCHANGE_PATH])
def test_redirects_are_not_followed(stub, tmp_path, route):
    """Never forward an OIDC token or bearer to another location."""
    redirect = (302, b"", {"Location": f"{stub.base}/elsewhere"})
    script(stub, [grant()])
    stub.routes[route] = [redirect]
    env = environment(stub, tmp_path)
    result = run(env)
    assert result.returncode == 1
    assert "HTTP 302" in result.stdout
    assert calls(stub, "/elsewhere") == []
    assert outputs(env) == {}
    assert_nothing_leaks(result, env)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        ((204, b""), "Revoked the App token."),
        (
            (401, {"message": "Bad credentials"}),
            "::warning::Could not revoke the App token (HTTP 401); "
            "it expires within an hour.",
        ),
    ],
)
def test_revoke_command_only_warns(stub, tmp_path, reply, message):
    """Delete the installation token and never fail the cleanup step."""
    stub.routes[REVOKE_PATH] = [reply]
    env = environment(stub, tmp_path, APP_TOKEN=TOKEN)
    result = run(env, "revoke")
    assert result.returncode == 0
    assert result.stdout == message + "\n"
    (revoke,) = stub.requests
    assert (revoke.method, revoke.path) == ("DELETE", REVOKE_PATH)
    assert revoke.headers["Authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in result.stdout + result.stderr


@pytest.mark.parametrize(("token", "requests"), [("", 0), ("ghs_a\nb", 0)])
def test_revoke_skips_missing_or_malformed_tokens(stub, tmp_path, token, requests):
    """Leave nothing to revoke without a well-formed token."""
    env = environment(stub, tmp_path, APP_TOKEN=token)
    result = run(env, "revoke")
    assert result.returncode == 0
    assert len(stub.requests) == requests


def test_unexpected_errors_print_only_their_type(monkeypatch, capsys):
    """Hide exception text, which could quote the exchange URL."""

    def explode(environ):
        """Fail the way a library error that names a host would."""
        raise RuntimeError("https://exchange.example.invalid/stage")

    monkeypatch.setitem(CLIENT.COMMANDS, "mint", explode)
    assert CLIENT.main(["mint"], {}) == 1
    assert capsys.readouterr().out == (
        "::error::Unexpected RuntimeError in the OIDC exchange action.\n"
    )


def test_action_manifests_fix_the_audience_and_pass_inputs_as_data():
    """Expose only the exchange URL and permissions, and run the stdlib client isolated."""
    action = yaml.load((ACTION / "action.yml").read_text(), Loader=yaml.BaseLoader)
    assert CLIENT.AUDIENCE == "nvidia-nemo-oidc-exchange"
    assert {name: spec["required"] for name, spec in action["inputs"].items()} == {
        "url": "true",
        "permissions": "true",
    }
    assert {name: spec["value"] for name, spec in action["outputs"].items()} == {
        "token": "${{ steps.exchange.outputs.token }}",
        "expires-at": "${{ steps.exchange.outputs.expires-at }}",
        "request-id": "${{ steps.exchange.outputs.request-id }}",
    }
    assert action["runs"]["using"] == "composite"
    (step,) = action["runs"]["steps"]
    assert step["env"] == {
        "OIDC_EXCHANGE_URL": "${{ inputs.url }}",
        "REQUESTED_PERMISSIONS": "${{ inputs.permissions }}",
    }
    assert step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/oidc_exchange.py" mint'
    revoke = yaml.load(
        (ACTION / "revoke/action.yml").read_text(), Loader=yaml.BaseLoader
    )
    assert set(revoke["inputs"]) == {"token"}
    (step,) = revoke["runs"]["steps"]
    assert step["env"] == {"APP_TOKEN": "${{ inputs.token }}"}
    assert step["run"] == 'python3 -I "$GITHUB_ACTION_PATH/../oidc_exchange.py" revoke'


WORKFLOW = ROOT / ".github/workflows/_validate_codeowners_membership.yml"
README_SECTION = "## OIDC exchange tokens"
FORBIDDEN_TERMS = tuple(
    "".join(parts)
    for parts in (
        ("ci", "-events"),
        ("ci", "_events"),
        ("ci", "events"),
        ("nv", "park"),
        ("git", "lab"),
        ("nemo", "-ci"),
        ("execute", "-api"),
        ("amazon", "aws"),
    )
)


def readme_section():
    """Return the README section that documents this action and its workflow caller."""
    text = (ROOT / "README.md").read_text()
    start = text.index(README_SECTION)
    end = text.find("\n## ", start + len(README_SECTION))
    return text[start : end if end != -1 else None]


def public_texts():
    """Yield each public surface this change owns, with its path as part of the text."""
    for path in sorted(ACTION.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            name = str(path.relative_to(ROOT))
            yield name, f"{name}\n{path.read_text()}"
    yield str(WORKFLOW.relative_to(ROOT)), WORKFLOW.read_text()
    yield "README.md", readme_section()


def test_public_surfaces_name_no_internal_systems():
    """Keep internal system and host names out of the public action, workflow and docs.

    The terms are assembled from fragments so this file does not carry them itself.
    """
    surfaces = dict(public_texts())
    assert len(surfaces) == 6
    hits = [
        (name, term)
        for name, text in surfaces.items()
        for term in FORBIDDEN_TERMS
        if term in text.lower()
    ]
    assert hits == []
